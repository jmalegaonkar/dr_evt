"""Compare three FIFO dispatch rules on a saved five-platform population."""

import argparse
from collections import defaultdict
from concurrent.futures import ProcessPoolExecutor, as_completed
from dataclasses import replace
from functools import partial
from pathlib import Path
from statistics import fmean

from ..platforms import LC_CORE_HOUR_TARIFFS, federation
from ..replay.five_platforms import PAIRINGS, SHARE, WARMUP_S, load_slice
from ..replay.population import population_label, read_population
from ..replay.recorded import TRACE_DIR
from .five_platform_information import simulate
from .forecast_objective import choose_arrival
from .mixed_bid_patience import placement_values
from .reporting import p95, write_table

POLICIES = ("earliest_finish", "public_preferences", "individual_preferences")
DEFAULT_POPULATION = (
    Path(__file__).resolve().parents[1] / "populations" / "dispatcher_seed0.csv"
)


def dispatcher(policy, types):
    if policy == "earliest_finish":
        return partial(choose_arrival, forecast="native", objective="turnaround")

    def public_value(job, elapsed):
        return placement_values(elapsed, types[job.job_id].demand.reference_node_hours)

    def individual_value(job, elapsed):
        typ = types[job.job_id]
        return typ.baseline_value * typ.curve.retention(elapsed, typ.patience_s)

    value = {
        "public_preferences": public_value,
        "individual_preferences": individual_value,
    }[policy]
    return partial(
        choose_arrival, forecast="native", objective="surplus", completion_value=value
    )


def replay(trace_dir, population_file, pairing, policy):
    profiles = federation(".", share=SHARE, execution_tariffs=LC_CORE_HOUR_TARIFFS)
    work = load_slice(trace_dir, pairing, "none", profiles=profiles)
    types = read_population(population_file, pairing, work.bidders)
    # All jobs have the same admission marker. The dispatchers read only
    # hardware eligibility, queue forecasts, and their specified value input.
    jobs = [
        replace(j, requires={"gpu" if types[j.job_id].requires_gpu else "cpu"}, bid=0.0)
        for j in work.bidders
    ]
    outcomes, local = simulate(
        replace(work, bidders=jobs),
        dispatcher(policy, types),
        sequential=True,
        profiles=profiles,
    )
    key = dict(pairing=pairing, policy=policy)
    rows = []
    for job, row in zip(jobs, outcomes, strict=True):
        typ = types[job.job_id]
        elapsed = row.finish_s - job.submit_s
        gross = typ.completion_value(
            elapsed, has_gpu="gpu" in profiles[row.platform].hardware
        )
        rate = typ.baseline_value / typ.demand.reference_node_hours
        rows.append(
            dict(
                **key,
                job_id=job.job_id,
                phase="warmup" if job.submit_s < WARMUP_S else "measured",
                population=population_label(typ.patience_s, rate),
                source=job.source,
                platform=row.platform,
                submit_s=job.submit_s,
                admit_s=row.admitted_s,
                start_s=row.start_s,
                finish_s=row.finish_s,
                turn_min=elapsed / 60,
                before_cutoff=int(elapsed < typ.patience_s),
                gross=gross,
                bill=row.charge,
                net=gross - row.charge,
            )
        )
    return rows, [dict(**key, site=k, **v) for k, v in local.items()]


def summarize(placements):
    groups = defaultdict(list)
    for r in placements:
        if r["phase"] == "measured":
            for stream in (r["pairing"], "pooled"):
                for cohort in (r["population"], "all"):
                    groups[stream, r["policy"], cohort].append(r)
    results = []
    for (stream, policy, cohort), rows in sorted(groups.items()):
        turns = [r["turn_min"] for r in rows]
        results.append(
            dict(
                pairing=stream,
                policy=policy,
                population=cohort,
                jobs=len(rows),
                mean_wait_min=fmean((r["start_s"] - r["submit_s"]) / 60 for r in rows),
                mean_run_min=fmean((r["finish_s"] - r["start_s"]) / 60 for r in rows),
                mean_turn_min=fmean(turns),
                p95_turn_min=p95(turns),
                before_cutoff=sum(r["before_cutoff"] for r in rows),
                mean_gross=fmean(r["gross"] for r in rows),
                mean_bill=fmean(r["bill"] for r in rows),
                mean_net=fmean(r["net"] for r in rows),
                moved_from_source=sum(r["platform"] != r["source"] for r in rows),
            )
        )
    return results


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--traces", type=Path, default=TRACE_DIR)
    parser.add_argument("--population", type=Path, default=DEFAULT_POPULATION)
    parser.add_argument("--out", type=Path, required=True)
    parser.add_argument("--workers", type=int, default=6)
    args = parser.parse_args()
    if args.workers < 1:
        parser.error("workers must be positive")
    placements, local = [], []
    with ProcessPoolExecutor(args.workers) as pool:
        tasks = {
            pool.submit(replay, args.traces, args.population, pairing, policy): (
                pairing,
                policy,
            )
            for pairing in PAIRINGS
            for policy in POLICIES
        }
        for task in as_completed(tasks):
            rows, waits = task.result()
            placements.extend(rows)
            local.extend(waits)
            print(*tasks[task], "finished", flush=True)
    placements.sort(key=lambda r: (r["pairing"], r["policy"], r["submit_s"]))
    local.sort(key=lambda r: (r["pairing"], r["policy"], r["site"]))
    args.out.mkdir(parents=True, exist_ok=True)
    write_table(args.out / "placements.csv", placements)
    write_table(args.out / "summary.csv", summarize(placements))
    write_table(args.out / "local_wait.csv", local)


if __name__ == "__main__":
    main()
