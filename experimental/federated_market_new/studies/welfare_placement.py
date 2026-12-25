"""Compare fixed-report placements with paired platform preferences and native queues."""

from collections import Counter, defaultdict
from dataclasses import replace
from math import ceil, exp, inf, isclose, log
from pathlib import Path
from statistics import fmean
from tempfile import TemporaryDirectory

from ..bids import Decision
from ..job_type_priors.distributions import platform_value_ranges, sample_platform_value
from ..market import CLEARING_SECONDS, run
from ..matching import greedy_bid_matching, match_stage, pivot_charge
from ..queues.native import Site
from .forecast_utility_matching import ForecastMatching, quote
from .platform_bid_ranges import first_price_pass
from .reporting import write_table
from .shared_range_cohort import COHORT, OUTPUT
from .shared_range_comparison import choose_forecast, core_hours, load_shared_jobs
from .three_curve_dispatch import load_profiles


RESULTS = OUTPUT / "welfare"
POPULATIONS = ("common", "modest", "independent")
RULES = ("arrival_time", "bid", "own_utility", "welfare_fifo", "welfare_greedy",
         "welfare_optional_greedy", "welfare_exact", "welfare_exact_public")
EXACT = {"welfare_exact", "welfare_exact_public"}
OPTIONAL = {"welfare_optional_greedy"} | EXACT


def population(kind):
    profiles = load_profiles(COHORT / "capacity.csv")
    jobs, _, prefs = load_shared_jobs(COHORT, COHORT / "jobs.csv", profiles)
    if kind == "independent":
        return jobs, prefs, profiles
    if kind not in {"common", "modest"}:
        raise ValueError(kind)
    floors = {k: p.execution_tariff.per_core_hour for k, p in profiles.items()}
    lo, hi = next(iter(platform_value_ranges(floors, shared=True).values()))
    width = log(hi / lo)
    for i, job in enumerate(jobs):
        pref = prefs[job.job_id]
        common = sample_platform_value(job.job_id, "common", (lo, hi), seed=0)
        rates = dict.fromkeys(pref.rates, common)
        if kind == "modest":
            for site, old in pref.rates.items():
                # Symmetric log jitter, reflected at both bounds, retains the
                # same log-uniform site marginal without point masses at floors.
                shift = (2 * log(old / lo) / width - 1) * log(1.25)
                position = abs(log(common / lo) + shift)
                rates[site] = lo * exp(min(position, 2 * width - position))
        prefs[job.job_id] = replace(pref, rates=rates)
        jobs[i] = replace(job, bid={k: v for k, v in rates.items() if v >= floors[k]})
    return jobs, prefs, profiles


def clearing_ticks(jobs):
    """First 32 FIFO arrivals per tick, before screening bids or opting out."""
    times, counts = {}, Counter()
    tick = 0
    for j in jobs:
        tick = max(tick, ceil(j.submit_s / CLEARING_SECONDS) * CLEARING_SECONDS)
        if counts[tick] == 32:
            tick += CLEARING_SECONDS
        times[j.job_id] = tick
        counts[tick] += 1
    return times


def truthful_reports(jobs, prefs, rule):
    """Public feasibility admits every compatible edge; the pivot bill covers cost."""
    if rule == "welfare_exact_public":
        return [replace(j, bid=prefs[j.job_id].rates) for j in jobs]
    return jobs


def classify_window(scores):
    """Flag shared best sites and positive fallback options at the window opening."""
    choices = defaultdict(list)
    for row in scores:
        sites = sorted((k for k, s in enumerate(row) if s is not None),
                       key=row.__getitem__, reverse=True)
        if sites:
            choices[sites[0]].append(any(row[k] > 0 for k in sites[1:]))
    conflicts = [fallbacks for fallbacks in choices.values() if len(fallbacks) > 1]
    if any(any(group) and not all(group) for group in conflicts):
        return "shared_best_mixed_fallback"
    if conflicts:
        return "shared_best_other"
    return "distinct_best" if len(scores) > 1 else "at_most_one"


class WelfarePass:
    def __init__(self, prefs, rule, audit=False, price_target=None):
        self.prefs = prefs
        self.rule = rule
        self.audit = audit
        self.price_target = price_target
        self.window_types = {}

    def choose(self, batch, sites, now):
        if not batch:
            return []
        scores, costs = [], []
        for j in batch:
            row, cost_row = [], []
            for s in sites:
                p = s.profile
                rate = j.price(p.name)
                if rate is None:
                    row.append(None)
                    cost_row.append(None)
                    continue
                offer = quote(j, s, now, self.prefs[j.job_id])
                cost = offer.bill(p.execution_tariff.per_core_hour)
                row.append(rate * offer.discounted_reference_hours - cost)
                cost_row.append(cost)
            scores.append(row)
            costs.append(cost_row)
        if self.audit and now not in self.window_types:
            self.window_types[now] = classify_window(scores)
        if self.rule in OPTIONAL:
            scores = [[s if s is not None and s > 0 else None for s in row] for row in scores]
        if self.rule in EXACT:
            matrix = [[-inf if s is None else s for s in row] + [0.] * len(batch)
                      for row in scores]
            winners = match_stage(matrix, len(sites), guaranteed=False)
        else:
            winners = greedy_bid_matching(scores)
        decisions = []
        for i, k in winners:
            j, p = batch[i], sites[k].profile
            if self.rule in EXACT:
                cost = costs[i][k]
                # Only the target bill matters in a unilateral replay. No bill
                # feeds back into queue state or later allocations.
                bill = (pivot_charge(matrix, winners, i, len(sites), False, cost)
                        if self.price_target in (None, j.job_id) else cost)
                if bill < cost - 1e-8 or bill > scores[i][k] + cost + 1e-8:
                    raise ValueError("pivot bill outside frozen cost and gross value bounds")
            else:
                bill = j.price(p.name) * core_hours(j, p)
            decisions.append(Decision(j.job_id, p.name, bill))
        return decisions


def simulate(jobs, prefs, profiles, ticks, rule, *, audit=False, price_target=None):
    dispatch = "window-matching"
    windows = {}
    if rule == "arrival_time":
        dispatch, choose = "arrival", choose_forecast
    elif rule == "bid":
        choose = lambda batch, sites, now: first_price_pass(batch, sites)
    elif rule == "own_utility":
        choose = ForecastMatching(prefs, "utility", best_only=False, audit=False).choose
    else:
        if rule not in RULES:
            raise ValueError(rule)
        mechanism = WelfarePass(prefs, rule, audit, price_target)
        choose, windows = mechanism.choose, mechanism.window_types
        if rule == "welfare_fifo":
            dispatch = "window-sequential"
    # A zero outside option in every exact pass. Remaining optional jobs leave
    # when their window closes. Expiration is independent of the reports.
    expiry = {key: t + 1 for key, t in ticks.items()} if rule in OPTIONAL else None
    end = max(ticks.values()) + CLEARING_SECONDS
    outcomes = run(jobs, [Site(p) for p in profiles.values()], until_s=end,
                   choose=choose, dispatch=dispatch, expires_at=expiry,
                   reject_permanently=lambda j: not j.bid)
    return outcomes, windows


def billing_rules(rule):
    if rule == "welfare_exact_public":
        return ("posted", "stage_vcg")
    if rule == "welfare_exact":
        return ("own_bid", "stage_vcg")
    if rule == "arrival_time":
        return ("posted", "own_bid")
    return ("own_bid",)


def payment(billing, job, outcome, profiles):
    if outcome.platform is None:
        return 0.
    p = profiles[outcome.platform]
    if billing == "own_bid":
        return job.price(p.name) * core_hours(job, p)
    if billing == "posted":
        return p.cost(job)
    if billing == "stage_vcg":
        return outcome.charge
    raise ValueError(billing)


def summarize(rows):
    groups = defaultdict(list)
    for row in rows:
        groups[row["population"], row["rule"], row["billing"]].append(row)
    result = []
    for (kind, rule, billing), group in groups.items():
        placed = [r for r in group if r["platform"]]
        result.append(dict(population=kind, rule=rule, billing=billing, arrivals=len(group),
                           eligible=sum(r["eligible_sites"] > 0 for r in group),
                           completed=len(placed), mean_turnaround_min=fmean(r["turn_min"] for r in placed),
                           **{f"mean_{field}": fmean(r[field] for r in group)
                              for field in ("gross", "cost", "welfare", "bill", "utility")}))
    return result


def main():
    rows, rates = [], []
    for kind in POPULATIONS:
        screened, prefs, profiles = population(kind)
        ticks = clearing_ticks(screened)
        start = len(rows)
        for job in screened:
            rates.append(dict(population=kind, job_id=job.job_id, eligible_sites=len(job.bid),
                              **{k: prefs[job.job_id].rates.get(k) for k in profiles}))
        for rule in RULES:
            jobs = truthful_reports(screened, prefs, rule)
            outcomes, windows = simulate(jobs, prefs, profiles, ticks, rule,
                                         audit=(rule == "welfare_greedy"))
            if rule == "welfare_greedy":
                opening = windows
            for job, out in zip(jobs, outcomes, strict=True):
                k, key = out.platform, job.job_id
                if key != out.job_id or (k and k not in job.bid):
                    raise ValueError("invalid placement or replay order")
                if rule not in OPTIONAL and bool(k) != bool(job.bid):
                    raise ValueError("a mandatory placement was lost")
                if k and rule != "arrival_time" and out.admitted_s != ticks[key]:
                    raise ValueError("job escaped its own window")
                turn = out.finish_s - job.submit_s if k else None
                gross = prefs[key].gross(k, turn) if k else 0.
                cost = profiles[k].cost(job) if k else 0.
                for billing in billing_rules(rule):
                    bill = payment(billing, job, out, profiles)
                    if k and billing == ("stage_vcg" if rule in EXACT else
                                         "posted" if rule == "arrival_time" else "own_bid"):
                        if not isclose(out.charge, bill, abs_tol=1e-8):
                            raise ValueError("inconsistent native settlement")
                    rows.append(dict(population=kind, rule=rule, billing=billing, job_id=key,
                                     eligible_sites=len(job.bid), tick=ticks[key], platform=k,
                                     finish_s=out.finish_s, turn_min=turn / 60 if k else None,
                                     gross=gross, cost=cost, welfare=gross-cost, bill=bill,
                                     utility=gross-bill))
        for row in rows[start:]:
            row["window_type"] = opening.get(row["tick"], "at_most_one")
    RESULTS.mkdir(parents=True, exist_ok=True)
    with TemporaryDirectory(dir=RESULTS) as tmp:
        for name, data in (("true_rates.csv", rates), ("placements.csv", rows),
                           ("summary.csv", summarize(rows))):
            write_table(Path(tmp) / name, data)
        for name in ("true_rates.csv", "placements.csv", "summary.csv"):
            (Path(tmp) / name).replace(RESULTS / name)


if __name__ == "__main__":
    main()
