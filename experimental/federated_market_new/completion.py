"""Placement with a common instantaneous-completion value and user-specific patience."""

from functools import cache
from math import exp, inf, isfinite, log, prod
from random import Random

from .assignment import EXACT_LIMIT, best_assignment
from .bids import Decision, job_value
from .matching import match_stage, pivot_charge
from .platforms import execution_seconds

# Equal probabilities. Decay is measured per hour.
HALF_LIFE_MINUTES = (3, 10, 120, inf)
DECAY_RATES = tuple(log(2) * 60 / minutes for minutes in HALF_LIFE_MINUTES)


def draw_patience(users, seed):
    """A draw keyed by user is stable across jobs, input order and policy replays."""
    users = set(users)
    if "" in users:
        raise ValueError("completion utility requires a user ID on every job")
    return {
        user: Random(f"completion-patience/{seed}/{user}").choice(DECAY_RATES)
        for user in sorted(users)
    }


class CompletionAuction:
    """Score predicted completion times and place jobs jointly or one per site per pass."""

    def __init__(self, base_value, user_decay, *, individual=True, record_pivots=False):
        if any(not isfinite(a) or a < 0 for a in base_value.values()):
            raise ValueError("base_value must be finite and nonnegative")
        if any(not isfinite(rate) or rate < 0 for rate in user_decay.values()):
            raise ValueError("user decay rates must be finite and nonnegative")
        self.base_value = base_value
        self.user_decay = user_decay
        self.individual = individual
        self.record_pivots = record_pivots
        self.premiums = {}
        self.approximate_clearings = 0

    def true_value(self, job, elapsed_s):
        return self.base_value[job.job_id] * exp(
            -self.user_decay[job.user] * elapsed_s / 3600
        )

    def reported_value(self, job, elapsed_s):
        if self.individual:
            return self.true_value(job, elapsed_s)
        retention = sum(exp(-rate * elapsed_s / 3600) for rate in DECAY_RATES)
        return self.base_value[job.job_id] * (retention / len(DECAY_RATES))

    def accepts(self, job, profile):
        return profile.fits(job)

    def value_on_site(self, job, profile, elapsed_s):
        return self.reported_value(job, elapsed_s)

    def _net_forecasts(self, jobs, site, now, *, include_tariff=True):
        profile = site.profile
        result = []
        for job, start in zip(jobs, site.quote_starts(now, jobs), strict=True):
            elapsed = start + execution_seconds(job, profile) - job.submit_s
            value = self.value_on_site(job, profile, elapsed)
            cost = profile.cost(job) if include_tariff else 0.0
            result.append(value - cost)
        return result

    def match(
        self,
        batch,
        sites,
        now,
        *,
        guaranteed=False,
        stage_vcg=False,
        include_tariff=True,
    ):
        """Return one matching as placements, or as billed Decisions under stage VCG."""
        scores = []
        for job in batch:
            row = [
                (
                    self._net_forecasts(
                        [job], site, now, include_tariff=include_tariff
                    )[0]
                    if self.accepts(job, site.profile)
                    else -inf
                )
                for site in sites
            ]
            if guaranteed and all(weight == -inf for weight in row):
                raise ValueError(f"{job.job_id}: no compatible site")
            scores.append(row + [0.0] * len(batch))
        winners = match_stage(scores, len(sites), guaranteed)
        if not stage_vcg:
            return {batch[i].job_id: sites[k] for i, k in winners}

        decisions = []
        for i, k in winners:
            profile = sites[k].profile
            public_cost = profile.cost(batch[i]) if include_tariff else 0.0
            charge = pivot_charge(
                scores, winners, i, len(sites), guaranteed, public_cost
            )
            decisions.append(Decision(batch[i].job_id, profile.name, charge))
        return decisions

    def joint(self, batch, sites, now, *, guaranteed=False):
        """Maximize the group's forecast surplus, optionally requiring full placement."""
        defer = len(sites)
        choices = [
            [k for k, site in enumerate(sites) if self.accepts(job, site.profile)]
            for job in batch
        ]
        for job, options in zip(batch, choices, strict=True):
            if not guaranteed:
                options.append(defer)
            elif not options:
                raise ValueError(f"{job.job_id}: no compatible site")

        @cache
        def nets(k, indices):
            return self._net_forecasts([batch[i] for i in indices], sites[k], now)

        def members(assignment, k):
            return tuple(
                i for i, destination in enumerate(assignment) if destination == k
            )

        def score(assignment):
            value = 0.0
            for k in range(len(sites)):
                indices = members(assignment, k)
                if indices:
                    value += sum(nets(k, indices))
            return value

        exact = prod(map(len, choices)) <= EXACT_LIMIT
        initial = None
        if guaranteed and not exact:
            # Every job begins on its best compatible site when forecast alone.
            initial = [
                max(options, key=lambda k: nets(k, (i,))[0])
                for i, options in enumerate(choices)
            ]
        assignment = best_assignment(choices, score, defer, initial=initial)
        self.approximate_clearings += int(not exact)
        if self.record_pivots and exact:
            # Reprice the same truthful assignment. Freeze the batch, remove i,
            # and let every other job change destinations and receive a new forecast.
            total = score(assignment)
            for k in range(len(sites)):
                indices = members(assignment, k)
                if indices:
                    for i, net in zip(indices, nets(k, indices), strict=True):
                        absent = choices[:i] + [[defer]] + choices[i + 1 :]
                        without = best_assignment(absent, score, defer)
                        self.premiums[batch[i].job_id] = score(without) - (total - net)
        return {job.job_id: sites[k] for job, k in zip(batch, assignment) if k != defer}


class RateCompletionAuction(CompletionAuction):
    """Use reported per-machine rates on eligible machines named by the bidder."""

    def __init__(self, user_decay, *, record_pivots=False):
        super().__init__({}, user_decay, record_pivots=record_pivots)

    def accepts(self, job, profile):
        return profile.fits(job) and job.price(profile.name) is not None

    def value_on_site(self, job, profile, elapsed_s):
        return job_value(job, profile) * exp(
            -self.user_decay[job.user] * elapsed_s / 3600
        )
