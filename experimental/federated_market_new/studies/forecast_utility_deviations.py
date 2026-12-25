"""Paired unilateral bid changes for raw-bid and forecast-utility matching."""

import argparse
import csv
from concurrent.futures import ProcessPoolExecutor
from dataclasses import replace
from functools import partial
from math import ceil, isclose
from pathlib import Path
from random import Random
from tempfile import TemporaryDirectory

from ..market import CLEARING_SECONDS, run
from ..platforms import execution_seconds
from ..queues.native import Site
from ..replay.posted_rate_population import POPULATION
from .forecast_utility_matching import ForecastMatching
from .platform_bid_ranges import RESULTS
from .reporting import write_table
from .shared_range_comparison import load_shared_jobs
from .three_curve_dispatch import load_profiles


def evaluate_targets(keys, *, best_only=True, population=POPULATION,
                     bids_path=RESULTS / "shared_range.csv",
                     baseline_path=RESULTS.parent / "forecast_utility_matching.csv"):
    profiles = load_profiles(population / "capacity.csv")
    jobs, _, prefs = load_shared_jobs(population, bids_path, profiles)
    with baseline_path.open(newline="") as stream:
        baseline = {r["job_id"]: r for r in csv.DictReader(stream)
                    if r["objective"] == "utility" and r["best_site_only"] == str(best_only)}
    indices = {job.job_id: i for i, job in enumerate(jobs)}
    cutoff = (ceil(max(j.submit_s for j in jobs) / CLEARING_SECONDS)
              + ceil(len(jobs) / 32)) * CLEARING_SECONDS
    rows = []
    for key in keys:
        i, row, pref = indices[key], baseline[key], prefs[key]
        job = jobs[i]
        truth = float(row["utility"])
        best = max(0.0, truth)
        best_report = "withdraw" if truth < 0 else "truthful"
        finish = int(row["finish_s"]) if best_report == "truthful" and row["finish_s"] else None
        best_payment = float(row["payment"]) if best_report == "truthful" else 0.0
        replays = 0
        # Earliest possible completion, even if the local and federation waits vanish.
        ceilings = {k: pref.gross(k, execution_seconds(job, profiles[k])) - profiles[k].cost(job)
                    for k in pref.rates}
        for name in sorted(ceilings, key=ceilings.get, reverse=True):
            if ceilings[name] <= best:
                continue
            p = profiles[name]
            payment = p.cost(job)
            if name == row["platform"] and row["floor_preserves_schedule"] == "True":
                end = int(row["finish_s"])
            else:
                report = replace(job, bid={name: p.execution_tariff.per_core_hour})
                jobs[i] = report
                try:
                    mechanism = ForecastMatching(prefs, "utility", best_only=best_only, audit=False)
                    replay = run(jobs, [Site(p) for p in profiles.values()], until_s=cutoff,
                                 dispatch="window-matching", choose=mechanism.choose,
                                 reject_permanently=lambda j: not j.bid)
                finally:
                    jobs[i] = job
                changed = replay[i]
                if (changed.job_id != key or changed.platform != name
                        or not isclose(changed.charge, payment)):
                    raise RuntimeError(f"{key}: counterfactual admission or bill differs")
                end = changed.finish_s
                replays += 1
            utility = pref.gross(name, end - job.submit_s) - payment
            if utility > best:
                best, best_report, finish, best_payment = utility, name, end, payment
        if best - truth + 1e-8 < float(row["regret_lower_bound"]):
            raise RuntimeError(f"{key}: tested gain falls below the certified deviation")
        rows.append(dict(job_id=key, truthful_utility=truth, best_report=best_report,
                         best_finish_s=finish, best_payment=best_payment, best_utility=best,
                         utility_matching_menu_regret=best - truth, full_stream_replays=replays))
    return rows


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--all-sites", action="store_true",
                        help="rank all eligible job–platform pairs in each greedy pass")
    args = parser.parse_args()
    with (RESULTS.parent / "shared_range_comparison.csv").open(newline="") as stream:
        raw = {r["job_id"]: float(r["menu_regret_credits"]) for r in csv.DictReader(stream)}
    keys = Random(0).sample(sorted(raw), min(64, len(raw)))
    workers = 4
    evaluate = partial(evaluate_targets, best_only=not args.all_sites)
    with ProcessPoolExecutor(max_workers=workers) as pool:
        groups = pool.map(evaluate, [keys[i::workers] for i in range(workers)])
        rows = sorted((row for group in groups for row in group), key=lambda r: r["job_id"])
    for row in rows:
        row["raw_bid_menu_regret"] = raw[row["job_id"]]
    filename = (
        "forecast_utility_all_sites_deviations.csv" if args.all_sites
        else "forecast_utility_deviations.csv"
    )
    path = RESULTS.parent / filename
    with TemporaryDirectory(dir=path.parent) as temp:
        staged = Path(temp) / path.name
        write_table(staged, rows)
        staged.replace(path)
    print("Checked", len(rows), "jobs with", sum(r["full_stream_replays"] for r in rows),
          "full counterfactual replays", flush=True)


if __name__ == "__main__":
    main()
