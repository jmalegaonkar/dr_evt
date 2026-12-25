"""Exact VCG over destinations and entry orders for one public group of jobs.

A plan sends each job in the group to a compatible site, or declines it when
placement is optional. Jobs sharing a site enter its native queue at the same
timestamp in the plan's order. Each plan is scored with the sites' own queue
forecasts. The mechanism maximizes reported net value exactly over every plan,
so for a fixed queue snapshot and forecast it is VCG over a report-independent
range. See docs/2026-12-23_full_model_vcg.md.
"""

from collections import Counter
from dataclasses import dataclass
from itertools import permutations, product
from math import prod

from .bids import Decision
from .platforms import execution_seconds

ORDERS = ("fifo", "free")
# Destination vectors per group; five sites and five jobs give 7,776 optional plans.
PLAN_LIMIT = 50_000
# Externalities smaller than this are rounding, not an anomaly of the scheduler.
TOLERANCE = 1e-9


@dataclass(frozen=True)
class Clearing:
    """One group's winners, entry order, forecasts and bills."""

    decisions: list  # Decision records by site in site order, each site in entry order
    welfare: float
    externality: dict  # job_id -> pivot before any floor (bill = cost + pivot)
    finish: dict  # job_id -> forecast finish (s) in the chosen plan
    floored: tuple  # job ids whose bill was raised to the cost
    delay: dict  # platform -> node-hours of delay priced (already queued, later)


class GroupVcg:
    """Exact welfare over (destination, entry order) and Clarke pivot bills.

    The valuation comes from `auction`, which supplies accepts(job, profile)
    and value_on_site(job, profile, elapsed_s); a site's posted cost is the
    public cost. With `delay_price` > 0, a plan also pays that many credits per
    node-hour by which it changes the start of a job already waiting at a site,
    relative to declining the whole group. The sites must then offer
    quote_with_pending. `later` adds an estimate of the node-hours of delay
    caused to jobs that have not arrived (see delay_price.LaterArrivals), at the
    same price. `clamp_delay` treats a plan that speeds queued jobs up on balance
    as causing no delay. A job cleared alone then faces prices at or above cost
    that do not depend on its report. With `floor`, a winner whose pivot is
    negative pays the cost instead, which counts it in `stats["floored"]`.
    """

    def __init__(
        self,
        auction,
        *,
        orders="free",
        guaranteed=True,
        delay_price=0.0,
        later=None,
        clamp_delay=False,
        floor=True,
    ):
        if orders not in ORDERS:
            raise ValueError(f"orders must be one of {ORDERS}")
        if delay_price < 0:
            raise ValueError("delay_price must be nonnegative")
        if later is not None and not delay_price:
            raise ValueError("pricing later arrivals needs a positive delay_price")
        self.auction = auction
        self.orders = orders
        self.guaranteed = guaranteed
        self.delay_price = float(delay_price)
        self.later = later
        self.clamp_delay = clamp_delay
        self.floor = floor
        self.stats = Counter()

    def __call__(self, batch, sites, now):
        """Serve as a market `choose` callable and return billed decisions."""
        return self.clear(batch, sites, now).decisions

    def clear(self, batch, sites, now):
        defer = len(sites)
        choices = []
        for job in batch:
            options = [
                k
                for k, site in enumerate(sites)
                if self.auction.accepts(job, site.profile)
            ]
            if self.guaranteed and not options:
                raise ValueError(f"{job.job_id}: no compatible site")
            choices.append(options if self.guaranteed else options + [defer])
        if prod(map(len, choices)) > PLAN_LIMIT:
            raise ValueError("group too large for exact enumeration")

        baseline = {}
        tables = [{} for _ in sites]

        def forecast(k, order):
            site = sites[k]
            profile = site.profile
            jobs = [batch[i] for i in order]
            if self.delay_price:
                starts, pending = site.quote_with_pending(now, jobs)
            else:
                starts, pending = site.quote_starts(now, jobs), []
            self.stats["forecasts"] += 1
            nets = []
            for job, start in zip(jobs, starts, strict=True):
                elapsed = start + execution_seconds(job, profile) - job.submit_s
                value = self.auction.value_on_site(job, profile, elapsed)
                nets.append(value - profile.cost(job))
            finishes = [
                start + execution_seconds(job, profile)
                for job, start in zip(jobs, starts, strict=True)
            ]
            queued = 0.0
            if self.delay_price and pending:
                if k not in baseline:
                    baseline[k] = dict(
                        (job.job_id, start)
                        for job, start in site.quote_with_pending(now, [])[1]
                    )
                    self.stats["forecasts"] += 1
                queued = sum(
                    job.num_nodes * (start - baseline[k][job.job_id]) / 3600
                    for job, start in pending
                )
                if self.clamp_delay:
                    queued = max(queued, 0.0)
            later = 0.0
            if self.later is not None:
                later = self.later.node_hours(site, jobs, starts, pending, now)
            return nets, finishes, (queued, later)

        def site_value(k, members):
            """Best entry order for these members at site k, cached by member set."""
            if members not in tables[k]:
                orders = [members] if self.orders == "fifo" else permutations(members)
                best = None
                for order in orders:
                    nets, finishes, delay = forecast(k, order)
                    value = sum(nets)
                    if any(delay):
                        value -= self.delay_price * sum(delay)
                    # The first order with the largest value wins ties, FIFO first.
                    if best is None or value > best[0]:
                        best = (value, order, nets, finishes, delay)
                tables[k][members] = best
            return tables[k][members]

        def members_at(assignment, k):
            return tuple(i for i, d in enumerate(assignment) if d == k)

        def score(assignment):
            # Same accumulation as completion.joint, so FIFO results agree exactly.
            total = 0.0
            for k in range(defer):
                members = members_at(assignment, k)
                if members:
                    total += site_value(k, members)[0]
            return total

        def best(options):
            self.stats["plans"] += prod(map(len, options))
            return max(product(*options), key=score)

        assignment = best(choices)
        total = score(assignment)
        decisions, externality, finish, floored, delays = [], {}, {}, [], {}
        for k in range(defer):
            members = members_at(assignment, k)
            if not members:
                continue
            _, order, nets, finishes, delay = site_value(k, members)
            profile = sites[k].profile
            delays[profile.name] = delay
            for position, i in enumerate(order):
                job = batch[i]
                absent = choices[:i] + [[defer]] + choices[i + 1 :]
                without = score(best(absent))
                pivot = without - (total - nets[position])
                externality[job.job_id] = pivot
                finish[job.job_id] = finishes[position]
                bill = profile.cost(job) + pivot
                if pivot < -TOLERANCE:
                    self.stats["negative_externality"] += 1
                    if self.floor:
                        bill = profile.cost(job)
                        floored.append(job.job_id)
                        self.stats["floored"] += 1
                decisions.append(Decision(job.job_id, profile.name, bill))
        self.stats["groups"] += 1
        self.stats["winners"] += len(decisions)
        self.stats["reordered"] += sum(
            list(site_value(k, members_at(assignment, k))[1])
            != sorted(members_at(assignment, k))
            for k in range(defer)
            if members_at(assignment, k)
        )
        return Clearing(decisions, total, externality, finish, tuple(floored), delays)
