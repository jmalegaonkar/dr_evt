"""Measure signed utility changes when only one job's monetary report changes."""

import argparse
from collections import defaultdict
from concurrent.futures import ProcessPoolExecutor, as_completed
from pathlib import Path
from statistics import mean

from ..completion import CompletionAuction, draw_patience
from ..replay.recorded import TRACE_DIR, load_workload
from .reporting import MINUTES_BY_RATE, write_table
from .unilateral_reports import (
    EPSILON,
    ForecastCache,
    Report,
    replay_report,
    sample_targets,
    truthful_stream,
)

SCALES = (0.5, 0.75, 1.25, 2.0)


def target_rows(jobs, base, background, decay, truth, seed, targets):
    true_value = CompletionAuction(base, decay).true_value
    rows = []
    for stratum, sample, job in targets:
        old = truth.outcomes[job.job_id]
        truthful_turn = old.finish - job.submit_s
        truthful_value = true_value(job, truthful_turn)
        forecasts = ForecastCache(truth.forecasts)
        trajectories = {}
        for scale in SCALES:
            outcome = replay_report(
                jobs,
                base,
                background,
                decay,
                truth,
                job,
                Report("value", scale, decay[job.user]),
                forecasts=forecasts,
                trajectories=trajectories,
            )
            turn = outcome.finish - job.submit_s
            gross = true_value(job, turn)
            gross_delta = gross - truthful_value
            rows.append(
                dict(
                    seed=seed,
                    stratum=stratum,
                    sample=sample,
                    half_life_min=MINUTES_BY_RATE[decay[job.user]],
                    scale=scale,
                    base_value=base[job.job_id],
                    truthful_site=old.site,
                    reported_site=outcome.site,
                    truthful_pass=old.pass_no,
                    reported_pass=outcome.pass_no,
                    truthful_turn_s=truthful_turn,
                    reported_turn_s=turn,
                    truthful_value=truthful_value,
                    realized_value=gross,
                    truthful_posted=old.posted,
                    reported_posted=outcome.posted,
                    truthful_vcg=old.vcg,
                    reported_vcg=outcome.vcg,
                    delta_posted_utility=gross_delta - (outcome.posted - old.posted),
                    delta_vcg_utility=gross_delta - (outcome.vcg - old.vcg),
                )
            )
    return rows


def summarize(rows):
    """Count wins, ties and losses against truth for each fixed bid multiplier."""
    groups = defaultdict(list)
    for row in rows:
        groups[row["stratum"], row["half_life_min"], row["scale"]].append(row)
    summary = []
    for (stratum, half_life, scale), sample in sorted(groups.items()):
        for billing in ("posted", "vcg"):
            gains = [r[f"delta_{billing}_utility"] for r in sample]
            up = sum(g > EPSILON for g in gains)
            down = sum(g < -EPSILON for g in gains)
            summary.append(
                dict(
                    stratum=stratum,
                    half_life_min=half_life,
                    scale=scale,
                    billing=billing,
                    targets=len(sample),
                    better=up,
                    tied=len(sample) - up - down,
                    worse=down,
                    mean_utility_change=mean(gains),
                    mean_value_change=mean(
                        r["realized_value"] - r["truthful_value"] for r in sample
                    ),
                    mean_bill_change=mean(
                        r[f"reported_{billing}"] - r[f"truthful_{billing}"]
                        for r in sample
                    ),
                )
            )
    return summary


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--trace-dir", type=Path, default=TRACE_DIR)
    parser.add_argument("--out", type=Path, required=True)
    parser.add_argument("--workers", type=int, default=4)
    parser.add_argument("--seeds", type=int, default=2)
    parser.add_argument("--per-stratum", type=int, default=32)
    args = parser.parse_args()
    if min(args.workers, args.seeds, args.per_stratum) < 1:
        parser.error("workers, seeds and per-stratum must be positive")
    jobs, base, background = load_workload(args.trace_dir)
    rows = []
    with ProcessPoolExecutor(args.workers) as pool:
        for seed in range(args.seeds):
            decay = draw_patience((job.user for job in jobs), seed)
            truth = truthful_stream(jobs, base, background, decay)
            targets = [
                (stratum, index, job)
                for stratum, _, group in sample_targets(
                    jobs, truth, seed, args.per_stratum
                )
                for index, job in enumerate(group, 1)
            ]
            # Small chunks let slow native queues run alongside jobs that settle immediately.
            chunks = [targets[i : i + 4] for i in range(0, len(targets), 4)]
            print(
                f"Seed {seed}: truthful replay complete, {len(targets)} targets",
                flush=True,
            )
            futures = [
                pool.submit(
                    target_rows, jobs, base, background, decay, truth, seed, chunk
                )
                for chunk in chunks
            ]
            for count, future in enumerate(as_completed(futures), 1):
                rows.extend(future.result())
                print(f"Seed {seed}: finished {count}/{len(chunks)} chunks", flush=True)
    rows.sort(key=lambda r: (r["seed"], r["stratum"], r["sample"], r["scale"]))
    args.out.mkdir(exist_ok=True, parents=True)
    write_table(args.out / "paired.csv", rows)
    write_table(args.out / "by_patience.csv", summarize(rows))


if __name__ == "__main__":
    main()
