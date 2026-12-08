"""Compare three clearing rules using contention measured on a common queue history."""

import argparse
import csv
from collections import Counter, defaultdict
from concurrent.futures import ProcessPoolExecutor, as_completed
from dataclasses import replace
from itertools import combinations
from math import isclose
from pathlib import Path
from statistics import mean
from time import monotonic

from ..completion import CompletionAuction, draw_patience
from ..market import CLEARING_SECONDS
from ..platforms import execution_seconds
from ..replay.guaranteed import replay_guaranteed
from ..replay.recorded import DAY, TRACE_DIR, load_workload
from .reporting import p95, write_table

RULES = ("window-joint", "window-sequential", "window-matching")
BINS = (
    "singleton",
    "distinct_preferences",
    "collision_without_delay",
    "pair_delay",
    "group_only_delay",
)
BLOCK_SECONDS = {"recorded": 0, "bursty": 120}
MEASURE_END = 4 * DAY


def coalesce_arrivals(jobs, block_s):
    """Preserve stable order and work, moving enrolled jobs to each block's last second."""
    if block_s == 0:
        return list(jobs)
    if block_s < 1 or DAY % block_s:
        raise ValueError("arrival blocks must be positive and divide the day")
    return [
        replace(job, submit_s=(job.submit_s // block_s + 1) * block_s - 1)
        for job in jobs
    ]


def classify_window(batch, sites, now, auction):
    """Test collisions at each job's best standalone destination on this frozen state."""
    if len(batch) == 1:
        return "singleton"
    preferred = defaultdict(list)
    for job in batch:
        offers = []
        for k, site in enumerate(sites):
            if site.profile.fits(job):
                start = site.quote_starts(now, [job])[0]
                elapsed = start + execution_seconds(job, site.profile) - job.submit_s
                net = auction.true_value(job, elapsed) - site.profile.cost(job)
                offers.append((net, k, start))
        _, k, start = max(offers, key=lambda offer: offer[0])
        preferred[k].append((job, start))

    collision = False
    for k, group in preferred.items():
        for left, right in combinations(group, 2):
            collision = True
            for first, second in ((left, right), (right, left)):
                pair = [first[0], second[0]]
                starts = sites[k].quote_starts(now, pair)
                if starts[0] > first[1] or starts[1] > second[1]:
                    return "pair_delay"
    for k, group in preferred.items():
        if len(group) > 2:
            starts = sites[k].quote_starts(now, [job for job, _ in group])
            if any(
                start > solo for start, (_, solo) in zip(starts, group, strict=True)
            ):
                return "group_only_delay"
    return "collision_without_delay" if collision else "distinct_preferences"


def check_prior_run(reference, row, schedule):
    """Verify that adding the measurement hook preserves the earlier recorded replay."""
    counts = Counter(r.platform for r in schedule.rows)
    observed = {
        "completed": row["jobs"],
        "mean_net": row["surplus"],
        "mean_turn_s": row["turnaround_s"],
        "tariff_total": row["tariff"] * row["jobs"],
        "local_jobs": len(schedule.local_wait),
        "mean_local_wait_s": mean(schedule.local_wait),
        "p95_local_wait_s": p95(schedule.local_wait),
        "calls": schedule.calls,
        "heuristic_calls": schedule.approx,
        **counts,
    }
    if any(
        not isclose(float(reference[key]), value, rel_tol=1e-10, abs_tol=1e-9)
        for key, value in observed.items()
    ):
        raise ValueError(
            "recorded replay differs from earlier guaranteed-service results"
        )


def outcome_rows(measured, schedule, labels, truth, key):
    if len(labels) != len(measured):
        raise RuntimeError("unlabelled measured jobs")
    obs = defaultdict(list)
    for job, result in zip(measured, schedule.rows, strict=True):
        tick, bucket = labels[job.job_id]
        if job.job_id != result.job_id or tick != result.admitted_s:
            raise RuntimeError("clearing tick or cohort differs between arms")
        turnaround = result.finish_s - job.submit_s
        net = truth.true_value(job, turnaround) - result.charge
        item = (net, turnaround, result.charge)
        obs[bucket].append(item)
        obs["all"].append(item)
    by_bin = {}
    for bucket in (*BINS, "all"):
        entries = obs[bucket]
        by_bin[bucket] = dict(
            **key,
            bin=bucket,
            jobs=len(entries),
            surplus=mean(v[0] for v in entries) if entries else "",
            turnaround_s=mean(v[1] for v in entries) if entries else "",
            tariff=mean(v[2] for v in entries) if entries else "",
        )
    diagnostics = dict(
        **key,
        local_jobs=len(schedule.local_wait),
        local_wait_s=mean(schedule.local_wait),
        local_p95_wait_s=p95(schedule.local_wait),
        p95_turnaround_s=p95([item[1] for item in obs["all"]]),
        calls=schedule.calls,
        heuristic_calls=schedule.approx,
    )
    return by_bin, diagnostics


def window_counts(window_bins, labels, scenario, seed):
    counts = Counter(
        bucket for tick, bucket in window_bins.items() if DAY <= tick < MEASURE_END
    )
    jobs_per_bin = Counter(bucket for _, bucket in labels.values())
    after_period = Counter(
        bucket for tick, bucket in labels.values() if tick >= MEASURE_END
    )
    measured_ticks = (MEASURE_END - DAY) // CLEARING_SECONDS
    counts["empty"] = measured_ticks - counts.total()
    return [
        dict(
            scenario=scenario,
            seed=seed,
            bin=bucket,
            measured_ticks=counts[bucket],
            cohort_jobs=jobs_per_bin[bucket],
            cohort_jobs_admitted_after_period=after_period[bucket],
        )
        for bucket in ("empty", *BINS)
    ]


def run_case(jobs, base, background, scenario, seed, prior):
    started = monotonic()
    shifted = coalesce_arrivals(jobs, BLOCK_SECONDS[scenario])
    measured = [j for j in shifted if j.submit_s >= DAY]
    shift = [
        b.submit_s - a.submit_s
        for a, b in zip(jobs, shifted, strict=True)
        if a.submit_s >= DAY
    ]
    truth = CompletionAuction(base, draw_patience((j.user for j in jobs), seed))
    window_bins = {}
    labels = {}

    def observe(batch, sites, now):
        if now < DAY:
            return
        bucket = classify_window(batch, sites, now, truth)
        if now in window_bins:
            raise RuntimeError("duplicate joint window on reference history")
        window_bins[now] = bucket
        for job in batch:
            if job.submit_s >= DAY:
                labels[job.job_id] = (now, bucket)

    groups, global_rows = [], []
    for rule in RULES:
        schedule = replay_guaranteed(
            shifted,
            base,
            background,
            rule,
            seed,
            0.5,
            observe=observe if rule == "window-joint" else None,
        )
        key = dict(scenario=scenario, seed=seed, rule=rule)
        by_bin, diagnostics = outcome_rows(measured, schedule, labels, truth, key)
        if scenario == "recorded" and (seed, rule) in prior:
            check_prior_run(prior[seed, rule], by_bin["all"], schedule)
        groups.extend(by_bin.values())
        global_rows.append(diagnostics)
        print(
            f"{scenario} seed {seed} {rule}: {monotonic() - started:.1f}s elapsed",
            flush=True,
        )

    windows = window_counts(window_bins, labels, scenario, seed)
    return (
        groups,
        global_rows,
        windows,
        dict(
            scenario=scenario,
            jobs=len(measured),
            local_jobs=global_rows[0]["local_jobs"],
            mean_shift_s=mean(shift),
            max_shift_s=max(shift),
        ),
    )


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--trace-dir", type=Path, default=TRACE_DIR)
    parser.add_argument("--out", type=Path, required=True)
    parser.add_argument("--seeds", type=int, default=8)
    parser.add_argument("--workers", type=int, choices=(1, 2), default=2)
    args = parser.parse_args()
    if args.seeds < 1:
        parser.error("seeds must be positive")
    jobs, base, background = load_workload(args.trace_dir)
    baseline = Path(__file__).resolve().parents[1] / "results/guaranteed/runs.csv"
    with baseline.open(newline="") as stream:
        prior = {
            (int(row["seed"]), row["dispatch"]): row
            for row in csv.DictReader(stream)
            if row["seed"] != "pooled" and row["patience"] == "individual"
        }
    args.out.mkdir(parents=True, exist_ok=True)
    groups, global_rows, windows, workload = [], [], [], {}
    with ProcessPoolExecutor(args.workers) as pool:
        cases = [
            pool.submit(run_case, jobs, base, background, scenario, seed, prior)
            for seed in range(args.seeds)
            for scenario in BLOCK_SECONDS
        ]
        for case in as_completed(cases):
            g, r, w, work = case.result()
            groups.extend(g)
            global_rows.extend(r)
            windows.extend(w)
            workload[work["scenario"]] = work
            for name, rows in (
                ("outcomes", groups),
                ("local", global_rows),
                ("windows", windows),
                ("workloads", list(workload.values())),
            ):
                write_table(
                    args.out / f"{name}.csv",
                    sorted(
                        rows,
                        key=lambda row: (
                            row["scenario"],
                            row.get("seed", 0),
                            row.get("rule", ""),
                            row.get("bin", ""),
                        ),
                    ),
                )


if __name__ == "__main__":
    main()
