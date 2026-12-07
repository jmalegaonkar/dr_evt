"""Report queue timing, charges and rerouting for the two full-service VCG objectives."""

import argparse
from concurrent.futures import ProcessPoolExecutor, as_completed
from math import fsum
from pathlib import Path
from statistics import fmean, median

from ..completion import CompletionAuction, draw_patience
from ..replay.guaranteed import replay_guaranteed
from ..replay.recorded import DAY, TRACE_DIR, load_workload
from .reporting import p95, write_table


def summarize(cost, label, runs, population, cohort, base):
    turn, local, federation_wait, native_wait, execution = [], [], [], [], []
    bills, values = [], []
    switched = 0
    for seed, schedule in runs:
        truth = CompletionAuction(base, draw_patience((j.user for j in cohort), seed))
        local.extend(schedule.local_wait)
        for job, r, reference in zip(
            cohort, schedule.rows, population.rows, strict=True
        ):
            if r.job_id != job.job_id or reference.job_id != job.job_id:
                raise RuntimeError("paired cohorts differ")
            elapsed = r.finish_s - r.submit_s
            turn.append(elapsed)
            federation_wait.append(r.admitted_s - r.submit_s)
            native_wait.append(r.start_s - r.admitted_s)
            execution.append(r.finish_s - r.start_s)
            bills.append(r.charge)
            values.append(truth.true_value(job, elapsed))
            switched += r.platform != reference.platform
    if sum(turn) != sum(federation_wait) + sum(native_wait) + sum(execution):
        raise RuntimeError("turnaround components differ from elapsed time")
    surplus = [v - p for v, p in zip(values, bills, strict=True)]
    return dict(
        stage_cost=cost,
        seed=label,
        completed=len(turn),
        mean_turn_s=fmean(turn),
        median_turn_s=median(turn),
        p95_turn_s=p95(turn),
        mean_federation_wait_s=fmean(federation_wait),
        mean_native_wait_s=fmean(native_wait),
        mean_execution_s=fmean(execution),
        local_jobs=len(local),
        mean_local_wait_s=fmean(local) if local else None,
        p95_local_wait_s=p95(local) if local else None,
        switched_vs_population=switched,
        vcg_revenue=fsum(bills),
        vcg_user_surplus=fsum(surplus),
        negative_surplus=sum(u < -1e-9 for u in surplus),
    )


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--trace-dir", type=Path, default=TRACE_DIR)
    parser.add_argument("--seeds", type=int, default=8)
    parser.add_argument("--workers", type=int, default=4)
    parser.add_argument("--out", type=Path, required=True)
    args = parser.parse_args()
    if min(args.seeds, args.workers) < 1:
        parser.error("seeds and workers must be positive")
    jobs, base, background = load_workload(args.trace_dir)
    cohort = [j for j in jobs if j.submit_s >= DAY]
    if not cohort:
        parser.error("the measurement period contains no enrolled jobs")
    schedules = {}
    with ProcessPoolExecutor(args.workers) as pool:
        tasks = {
            pool.submit(
                replay_guaranteed,
                jobs,
                base,
                background,
                "window-matching",
                seed,
                0.5,
                stage_vcg=seed is not None,
                include_tariff=cost == "tariff",
            ): (cost, seed)
            for seed in [None, *range(args.seeds)]
            for cost in ("zero", "tariff")
        }
        for task in as_completed(tasks):
            key = tasks[task]
            schedule = task.result()
            schedules[key] = schedule
            mean_minutes = fmean(r.finish_s - r.submit_s for r in schedule.rows) / 60
            print(*key, f"mean turnaround {mean_minutes:.1f} min", flush=True)
    result = []
    for cost in ("zero", "tariff"):
        population = schedules[cost, None]
        runs = [(seed, schedules[cost, seed]) for seed in range(args.seeds)]
        for seed, schedule in runs:
            result.append(
                summarize(cost, seed, [(seed, schedule)], population, cohort, base)
            )
        result.append(summarize(cost, "pooled", runs, population, cohort, base))
    args.out.parent.mkdir(parents=True, exist_ok=True)
    write_table(args.out, result)


if __name__ == "__main__":
    main()
