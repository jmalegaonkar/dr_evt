"""Bidder regret for arrival-time forecast dispatch with reported site eligibility."""

import csv
from concurrent.futures import ProcessPoolExecutor
from dataclasses import replace
from math import ceil, isclose
from pathlib import Path
from tempfile import TemporaryDirectory

from ..market import CLEARING_SECONDS, run
from ..platforms import execution_seconds
from ..queues.native import Site
from ..replay.posted_rate_population import POPULATION
from .platform_bid_ranges import RESULTS
from .reporting import write_table
from .shared_range_comparison import choose_forecast, load_shared_jobs
from .three_curve_dispatch import load_profiles


def evaluate_targets(keys, *, population=POPULATION, bids_path=RESULTS / "shared_range.csv",
                     baseline_path=RESULTS.parent / "shared_range_comparison.csv"):
    profiles = load_profiles(population / "capacity.csv")
    jobs, _, preferences = load_shared_jobs(population, bids_path, profiles)
    indices = {job.job_id: i for i, job in enumerate(jobs)}
    with baseline_path.open(newline="") as stream:
        baseline = {r["job_id"]: r for r in csv.DictReader(stream) if r["job_id"] in keys}
    cutoff = (ceil(max(j.submit_s for j in jobs) / CLEARING_SECONDS)
              + ceil(len(jobs) / 32)) * CLEARING_SECONDS

    results = []
    for key in keys:
        i = indices[key]
        job, pref, saved = jobs[i], preferences[key], baseline[key]
        original_site = saved["forecast_arrival_platform"]
        posted_utility = float(saved["forecast_arrival_utility_posted"])
        own_bid_utility = float(saved["forecast_arrival_utility_own_bid"])
        # Withdrawal earns zero. A floor-only report at the truthful destination
        # keeps its native queue trajectory and attains its posted-price payoff.
        best = max(0.0, posted_utility)
        best_site, finish, bill = None, None, 0.0
        if original_site and posted_utility >= 0:
            best_site = original_site
            finish = int(saved["forecast_arrival_finish_s"])
            bill = float(saved["forecast_arrival_posted_bill"])

        ceilings = {
            k: pref.gross(k, execution_seconds(job, profiles[k])) - profiles[k].cost(job)
            for k in pref.rates
        }
        replays = 0
        for k in sorted(ceilings, key=ceilings.get, reverse=True):
            if k == original_site or ceilings[k] <= best:
                continue
            profile = profiles[k]
            report = replace(job, bid={k: profile.execution_tariff.per_core_hour})
            jobs[i] = report
            try:
                outcomes = run(
                    jobs, [Site(p) for p in profiles.values()], until_s=cutoff,
                    dispatch="arrival", choose=choose_forecast,
                    reject_permanently=lambda candidate: not candidate.bid,
                )
            finally:
                jobs[i] = job
            replays += 1
            placed = outcomes[i]
            if (placed.job_id != key or placed.platform != k or placed.admitted_s != job.submit_s
                    or not isclose(placed.charge, profile.cost(job))):
                raise RuntimeError(f"{key}: unexpected single-site dispatch or bill on {k}")
            utility = pref.gross(k, placed.finish_s - job.submit_s) - placed.charge
            if utility > best:
                best_site, finish, bill, best = k, placed.finish_s, placed.charge, utility

        if own_bid_utility > posted_utility + 1e-8:
            raise RuntimeError(f"{key}: truthful own-bid charge below posted price")
        results.append(dict(
            job_id=key, truthful_site=original_site, truthful_posted_utility=posted_utility,
            truthful_own_bid_utility=own_bid_utility, best_site_at_floor=best_site,
            best_finish_s=finish, best_payment=bill, best_utility=best,
            regret_posted=best - posted_utility, regret_own_bid=best - own_bid_utility,
            full_stream_replays=replays,
        ))
    return results


def main():
    with (RESULTS.parent / "forecast_utility_all_sites_deviations.csv").open(newline="") as stream:
        keys = [r["job_id"] for r in csv.DictReader(stream)]
    if len(keys) != len(set(keys)) or not keys:
        raise ValueError("expected a nonempty sample of distinct job IDs")
    workers = min(4, len(keys))
    with ProcessPoolExecutor(max_workers=workers) as pool:
        groups = pool.map(evaluate_targets, [keys[i::workers] for i in range(workers)])
        rows = sorted((r for group in groups for r in group), key=lambda r: r["job_id"])
    target = RESULTS.parent / "forecast_dispatcher_regret.csv"
    with TemporaryDirectory(dir=target.parent) as temp:
        staged = Path(temp) / target.name
        write_table(staged, rows)
        staged.replace(target)
    print("Evaluated", len(rows), "jobs with", sum(r["full_stream_replays"] for r in rows),
          "full counterfactual replays", flush=True)


if __name__ == "__main__":
    main()
