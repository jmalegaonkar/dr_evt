"""Cross two queue forecasts with two placement objectives for immediate arrivals."""

import argparse
from collections import Counter, defaultdict
from concurrent.futures import ProcessPoolExecutor, as_completed
from functools import partial
from math import isfinite
from pathlib import Path

from ..completion import CompletionAuction, draw_patience
from ..platforms import execution_seconds, federation
from ..replay.guaranteed import replay_guaranteed
from ..replay.recorded import DAY, TRACE_DIR, TRACE_STEMS, load_workload
from .guaranteed_study import metrics, paired
from .performance_dispatch import dispatcher_wait
from .reporting import write_table

FORECASTS = ("dispatcher", "native")
OBJECTIVES = ("turnaround", "surplus")


def choose_arrival(
    batch, sites, now, *, forecast, objective, auction=None, completion_value=None
):
    """Use the same feasible sites and tiebreak within each objective."""
    (job,) = batch
    if objective == "surplus" and completion_value is None:
        if auction is None:
            raise ValueError("surplus routing requires a completion value")
        completion_value = auction.reported_value
    if objective == "retention" and completion_value is None:
        raise ValueError("retention routing requires a completion curve")
    best, best_key = None, None
    for site in sites:
        profile = site.profile
        if not profile.fits(job):
            continue
        duration = execution_seconds(job, profile)
        if forecast == "native":
            wait = site.quote_starts(now, [job])[0] - now
        elif forecast == "dispatcher":
            wait = dispatcher_wait(job, site, duration)
        else:
            raise ValueError(f"unknown forecast {forecast!r}")
        if not isfinite(wait):
            continue
        elapsed = now - job.submit_s + wait + duration
        if objective == "turnaround":
            key = (elapsed, wait)
        elif objective == "cheapest":
            key = (profile.cost(job), elapsed, wait)
        elif objective == "retention":
            key = (-completion_value(job, elapsed), profile.cost(job), elapsed, wait)
        elif objective == "surplus":
            key = (profile.cost(job) - completion_value(job, elapsed),)
        else:
            raise ValueError(f"unknown objective {objective!r}")
        if best_key is None or key < best_key:
            best, best_key = site, key
    if best is None:
        raise ValueError(f"{job.job_id}: no compatible finite wait forecast")
    return {job.job_id: best}


def run_policy(jobs, base, background, forecast, objective, seed):
    auction = None
    if objective == "surplus":
        auction = CompletionAuction(base, draw_patience((j.user for j in jobs), seed))
    rule = partial(
        choose_arrival, forecast=forecast, objective=objective, auction=auction
    )
    return replay_guaranteed(
        jobs, base, background, "arrival", seed, 0.5, arrival_rule=rule
    )


def summarize(jobs, base, background, schedules, local_alone, seeds, out):
    measured = [j for j in jobs if j.submit_s >= DAY]
    profiles = federation(".", names=TRACE_STEMS, share=0.5)
    local_runtime = sum(
        execution_seconds(j, profiles[site])
        for site, stream in background.items()
        for j in stream
        if j.submit_s >= DAY
    )
    pooled_obs, pooled_wait, totals = (
        defaultdict(list),
        defaultdict(list),
        defaultdict(Counter),
    )
    paired_totals = defaultdict(Counter)
    runs = []

    def add_metrics(seed, cell, outcomes, waits, count, draws):
        data = metrics(outcomes, waits, local_alone * draws, count["calls"], 0)
        n, n_local = data["completed"], data["local_jobs"]
        bill = data["tariff_total"] / n
        runs.append(
            dict(
                seed=seed,
                forecast=cell[0],
                objective=cell[1],
                **data,
                mean_bill=bill,
                mean_gross=data["mean_net"] + bill,
                switched_from_source=count["switched"],
                mean_system_turn_s=(
                    data["mean_turn_s"] * n + sum(waits) + draws * local_runtime
                )
                / (n + n_local),
            )
        )

    contrasts = [
        (("native", objective), ("dispatcher", objective)) for objective in OBJECTIVES
    ] + [((forecast, "surplus"), (forecast, "turnaround")) for forecast in FORECASTS]
    for seed in range(seeds):
        types = draw_patience((j.user for j in measured), seed)
        truth = CompletionAuction(base, types)
        observations = {}
        for forecast in FORECASTS:
            for objective in OBJECTIVES:
                cell = (forecast, objective)
                schedule = schedules[
                    forecast, objective, seed if objective == "surplus" else None
                ]
                outcomes = [
                    (r, truth.true_value(j, r.finish_s - j.submit_s) - r.charge)
                    for j, r in zip(measured, schedule.rows, strict=True)
                ]
                observations[cell] = outcomes
                count = Counter(
                    calls=schedule.calls,
                    switched=sum(
                        j.source != r.platform
                        for j, r in zip(measured, schedule.rows, strict=True)
                    ),
                )
                add_metrics(seed, cell, outcomes, schedule.local_wait, count, 1)
                pooled_obs[cell].extend(outcomes)
                pooled_wait[cell].extend(schedule.local_wait)
                totals[cell].update(count)
        for arm, baseline in contrasts:
            for group, count in paired(
                measured, observations[arm], observations[baseline], types
            ).items():
                paired_totals[arm, baseline, group].update(count)
    for cell, outcomes in pooled_obs.items():
        add_metrics("pooled", cell, outcomes, pooled_wait[cell], totals[cell], seeds)
    out.mkdir(parents=True, exist_ok=True)
    write_table(out / "runs.csv", runs)
    write_table(
        out / "paired.csv",
        [
            dict(
                forecast=arm[0],
                objective=arm[1],
                baseline_forecast=baseline[0],
                baseline_objective=baseline[1],
                half_life_min=group,
                **count,
            )
            for (arm, baseline, group), count in paired_totals.items()
        ],
    )


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--trace-dir", type=Path, default=TRACE_DIR)
    parser.add_argument("--workers", type=int, default=2)
    parser.add_argument("--seeds", type=int, default=8)
    parser.add_argument("--out", type=Path, required=True)
    args = parser.parse_args()
    if min(args.seeds, args.workers) < 1:
        parser.error("seeds and workers must be positive")
    jobs, base, background = load_workload(args.trace_dir)
    local_alone = replay_guaranteed(
        jobs, base, background, "local-only", None, 0.5
    ).local_wait
    tasks = [
        (f, o, seed)
        for f in FORECASTS
        for o in OBJECTIVES
        for seed in (range(args.seeds) if o == "surplus" else [None])
    ]
    with ProcessPoolExecutor(args.workers) as pool:
        futures = {
            pool.submit(run_policy, jobs, base, background, *t): t for t in tasks
        }
        schedules = {}
        for future in as_completed(futures):
            key = futures[future]
            schedules[key] = future.result()
            print(f"{len(schedules)}/{len(tasks)} finished {key}", flush=True)
    summarize(jobs, base, background, schedules, local_alone, args.seeds, args.out)


if __name__ == "__main__":
    main()
