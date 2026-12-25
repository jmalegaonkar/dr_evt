"""Greedy repeated queue matching by forecast utility, with paired time controls."""

from dataclasses import dataclass
from math import ceil, isclose, isfinite
from pathlib import Path
from statistics import fmean, median
from tempfile import TemporaryDirectory

from ..bids import Decision
from ..job_type_priors import ReferenceValueRate
from ..market import CLEARING_SECONDS, run
from ..matching import greedy_bid_matching
from ..platforms import execution_seconds
from ..queues.native import Site
from ..replay.posted_rate_population import POPULATION
from .performance_dispatch import dispatcher_wait
from .platform_bid_ranges import RESULTS
from .reporting import write_table
from .shared_range_comparison import load_shared_jobs
from .three_curve_dispatch import load_profiles


@dataclass(frozen=True)
class Quote:
    turnaround_s: float
    discounted_reference_hours: float
    cores: int
    runtime_s: int

    def bill(self, rate):
        return rate * self.cores * self.runtime_s / 3600

    def score(self, rate, objective):
        if objective == "utility":
            return rate * self.discounted_reference_hours - self.bill(rate)
        if objective == "time":
            return -self.turnaround_s
        raise ValueError(f"unknown objective {objective!r}")


def quote(job, site, now, pref):
    p = site.profile
    runtime = execution_seconds(job, p)
    elapsed = now - job.submit_s + dispatcher_wait(job, site, runtime) + runtime
    hours = 0.0
    if isfinite(elapsed):
        hours = ReferenceValueRate(1, pref.reference_cores).completion_value(
            pref.reference, turnaround_s=elapsed, patience_s=pref.patience_s
        )
    return Quote(elapsed, hours, job.num_nodes * p.execution_tariff.cores_per_node, runtime)


def best_site_only(row):
    eligible = [k for k, value in enumerate(row) if value is not None]
    if not eligible:
        return row
    best = max(eligible, key=row.__getitem__)
    return [value if k == best else None for k, value in enumerate(row)]


class ForecastMatching:
    def __init__(self, preferences, objective, best_only, *, audit=True):
        self.preferences = preferences
        self.objective = objective
        self.best_only = best_only
        self.audit = audit
        self.decisions = {}
        self.pass_history = []

    def choose(self, batch, sites, now):
        quotes, scores = [], []
        for job in batch:
            offers = [
                quote(job, site, now, self.preferences[job.job_id])
                if job.price(site.profile.name) is not None else None
                for site in sites
            ]
            row = [
                offer.score(job.price(site.profile.name), self.objective) if offer else None
                for site, offer in zip(sites, offers, strict=True)
            ]
            quotes.append(offers)
            scores.append(best_site_only(row) if self.best_only else row)
        winners = greedy_bid_matching(scores)
        decisions = []
        for i, k in winners:
            job, p, offer = batch[i], sites[k].profile, quotes[i][k]
            bill = offer.bill(job.price(p.name))
            decisions.append(Decision(job.job_id, p.name, bill))
            if self.audit:
                if job.job_id in self.decisions:
                    raise RuntimeError("duplicate matching admission")
                self.decisions[job.job_id] = (k, offer, now)
        if self.audit:
            self.pass_history.append(([j.job_id for j in batch], quotes, scores, set(winners)))
        return decisions

    def unchanged_floor_reports(self, sites):
        """Certify identical decisions in every pass until a unilateral floor bidder wins."""
        preserved = set(self.decisions)
        for job_ids, quotes, scores, original in self.pass_history:
            for i, key in enumerate(job_ids):
                if key not in preserved:
                    continue
                k, _, _ = self.decisions[key]
                row = [None] * len(sites)
                p = sites[k].profile
                row[k] = quotes[i][k].score(p.execution_tariff.per_core_hour, self.objective)
                changed = greedy_bid_matching(scores[:i] + [row] + scores[i+1:])
                if set(changed) != original:
                    preserved.remove(key)
        return preserved


def replay(jobs, prefs, profiles, objective, best_only):
    mechanism = ForecastMatching(prefs, objective, best_only)
    sites = [Site(p) for p in profiles.values()]
    cutoff = (ceil(max(j.submit_s for j in jobs) / CLEARING_SECONDS)
              + ceil(len(jobs) / 32)) * CLEARING_SECONDS
    results = run(jobs, sites, until_s=cutoff, dispatch="window-matching",
                  choose=mechanism.choose, reject_permanently=lambda j: not j.bid)
    preserved = mechanism.unchanged_floor_reports(sites)
    rows = []
    for job, r in zip(jobs, results, strict=True):
        if r.job_id != job.job_id or bool(job.bid) != (r.platform is not None):
            raise RuntimeError("forecast matching changed cohort membership or job order")
        utility = gross = bill = cost = saving = 0.0
        predicted_utility = elapsed = local_wait = runtime = None
        if r.platform is not None:
            k, offer, tick = mechanism.decisions[r.job_id]
            runtime = r.finish_s - r.start_s
            if sites[k].profile.name != r.platform or runtime != offer.runtime_s or tick != r.admitted_s:
                raise RuntimeError("native outcome disagrees with placement or duration")
            elapsed = (r.finish_s - r.submit_s) / 60
            local_wait = (r.start_s - r.admitted_s) / 60
            gross = prefs[job.job_id].gross(r.platform, r.finish_s - r.submit_s)
            bill = r.charge
            cost = sites[k].profile.cost(job)
            if not isclose(bill, offer.bill(job.price(r.platform))):
                raise RuntimeError("forecast matching did not settle at the submitted rate")
            utility = gross - bill
            predicted_utility = offer.score(job.price(r.platform), "utility")
            if job.job_id in preserved:
                saving = bill - cost
        rows.append(dict(
            job_id=job.job_id, objective=objective, best_site_only=best_only,
            platform=r.platform, admitted_s=r.admitted_s, start_s=r.start_s, finish_s=r.finish_s,
            turnaround_min=elapsed, local_wait_min=local_wait, runtime_s=runtime,
            forecast_utility=predicted_utility, gross_value=gross, payment=bill,
            platform_cost=cost, utility=utility, floor_preserves_schedule=job.job_id in preserved,
            same_schedule_saving=saving, regret_lower_bound=max(0.0, -utility, saving),
        ))
    return rows


def main():
    profiles = load_profiles(POPULATION / "capacity.csv")
    jobs, _, prefs = load_shared_jobs(POPULATION, RESULTS / "shared_range.csv", profiles)
    rows = []
    for objective in ("time", "utility"):
        for best_only in (False, True):
            group = replay(jobs, prefs, profiles, objective, best_only)
            placed = [r for r in group if r["platform"]]
            print(objective, "best only", best_only, "completed", len(placed),
                  "mean turnaround hours", fmean(r["turnaround_min"] for r in placed) / 60,
                  "mean/median utility", fmean(r["utility"] for r in placed),
                  median(r["utility"] for r in placed), flush=True)
            rows.extend(group)
    path = RESULTS.parent / "forecast_utility_matching.csv"
    with TemporaryDirectory(dir=path.parent) as temp:
        staged = Path(temp) / path.name
        write_table(staged, rows)
        staged.replace(path)


if __name__ == "__main__":
    main()
