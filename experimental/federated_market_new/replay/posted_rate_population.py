"""Extend the saved 5,000-job day with distinct trace jobs for posted-rate dispatch."""

import argparse
from collections import Counter
from pathlib import Path
from random import Random

from ..job_type_priors import CompletionCurve, JobType, ResourceDemand
from ..platforms import LC_CORE_HOUR_TARIFFS, PROFILES, federation
from .population import CUTOFF_RANGE_S
from .recorded import TRACE_DIR
from .three_curve_population import (
    read_samples,
    trace_sample,
    trace_sampling_frame,
    write_population,
)

POPULATIONS = Path(__file__).resolve().parents[1] / "populations"
POPULATION = POPULATIONS / "three_curves_10000_posted_rate"
FEDERATED_NODES = {"corona": 22, "dane": 290, "matrix": 6, "tioga": 6, "tuolumne": 150}


def extend_day(saved_jobs, trace_dir, profiles, count, seed):
    samples = read_samples(saved_jobs, time_only=True)
    if count < len(samples):
        raise ValueError("requested population is smaller than the starting cohort")
    pool, files = trace_sampling_frame(trace_dir, profiles)
    retained = Counter(s.trace for s in samples)
    for s in samples:
        if not any(p.fits(s.job) for p in profiles.values()):
            raise ValueError(
                f"{s.job.job_id}: existing job does not fit the fixed shares"
            )
        del pool[s.job.job_id]
    candidates = list(pool)
    Random(seed).shuffle(candidates)
    infeasible = Counter()
    for key in candidates:
        if len(samples) == count:
            break
        filename, row = pool[key]
        speed = profiles[row.source].speed["cpu"]
        demand = ResourceDemand(row.nodes, row.runtime * speed, filename)
        rng = Random(f"posted-rate/{seed}/{key}")
        curve = rng.choice(tuple(CompletionCurve))
        gpu = rng.random() < 0.5
        patience = rng.uniform(*CUTOFF_RANGE_S)
        typ = JobType(demand, gpu, 1.0, patience, curve)
        s = trace_sample(key, filename, row, speed, typ)
        if any(p.fits(s.job) for p in profiles.values()):
            samples.append(s)
        else:
            infeasible[filename] += 1
    if len(samples) != count:
        raise ValueError(
            f"found only {len(samples)} jobs eligible for the fixed shares"
        )
    samples.sort(key=lambda s: (s.job.submit_s, s.job.source, s.trace, s.source_row))
    counts = Counter(s.trace for s in samples)
    for f in files:
        name = f["trace"]
        f.update(
            retained=retained[name],
            added=counts[name] - retained[name],
            infeasible_draws=infeasible[name],
            sampled=counts[name],
        )
    return samples, files


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--traces", type=Path, default=TRACE_DIR)
    parser.add_argument(
        "--starting-jobs",
        type=Path,
        default=POPULATIONS / "three_curves_5000_cost_based" / "jobs.csv",
    )
    parser.add_argument("--seed", type=int, default=0)
    parser.add_argument("--count", type=int, default=10000)
    parser.add_argument("--out", type=Path, default=POPULATION)
    args = parser.parse_args()
    profiles = federation(
        ".",
        share={k: n / PROFILES[k].total_nodes for k, n in FEDERATED_NODES.items()},
        execution_tariffs=LC_CORE_HOUR_TARIFFS,
    )
    samples, sources = extend_day(
        args.starting_jobs, args.traces, profiles, args.count, args.seed
    )
    capacities = [
        dict(
            platform=k,
            physical_nodes=p.total_nodes,
            federated_nodes=p.exposed_nodes,
            share=p.share,
            cores_per_node=p.execution_tariff.cores_per_node,
            credits_per_core_hour=p.execution_tariff.per_core_hour,
        )
        for k, p in profiles.items()
    ]
    write_population(
        args.out, [s.to_row(time_only=True) for s in samples], sources, capacities
    )


if __name__ == "__main__":
    main()
