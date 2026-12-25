"""Assign reproducible job types to the arrivals in the five-platform replay."""

import argparse
import csv
from math import isclose
from pathlib import Path
from random import Random
from statistics import fmean
from tempfile import TemporaryDirectory

from ..job_type_priors import (
    CompletionCurve,
    EmpiricalDemand,
    JobType,
    JobTypePrior,
    ResourceDemand,
)
from .five_platforms import PAIRINGS, WARMUP_S, load_slice
from .recorded import TRACE_DIR

RATE_RANGE = (0.001, 1.0)
CUTOFF_RANGE_S = (3600, 100 * 3600)
RATE_BANDS = ((0.10, 0.30), (0.70, 0.90))
CUTOFF_BANDS_S = ((3600, 4 * 3600), (24 * 3600, 100 * 3600))
MEAN_RATE = fmean(fmean(band) for band in RATE_BANDS)


def mixed_preferences(rng, _curve, _demand, _requires_gpu):
    cutoff = rng.uniform(*rng.choice(CUTOFF_BANDS_S))
    rate = rng.uniform(*rng.choice(RATE_BANDS))
    return rate, cutoff


def population_label(cutoff_s, value_rate):
    patience = "short" if cutoff_s <= CUTOFF_BANDS_S[0][1] else "long"
    value = "low" if value_rate < MEAN_RATE else "high"
    return f"{patience}_{value}"


def sample_recorded_types(jobs, seed, *, value_and_patience=None):
    """Keep recorded demands in arrival order and draw preferences by stable job ID."""
    if not jobs:
        return {}
    demand_pool = EmpiricalDemand(
        tuple(
            ResourceDemand(j.num_nodes, j.runtime_s * j.reference_speed, j.source)
            for j in jobs
        )
    )
    if value_and_patience is None:
        prior = JobTypePrior.simplified(
            demand_pool, rate_range=RATE_RANGE, patience_range_s=CUTOFF_RANGE_S
        )
    else:
        prior = JobTypePrior(demand_pool, value_and_patience)
    types = {}
    for job, demand in zip(jobs, demand_pool.observations, strict=True):
        rng = Random(f"linear-cutoff-v1/{seed}/{job.job_id}")
        if job.job_id in types:
            raise ValueError(f"duplicate job ID in replay stream: {job.job_id}")
        types[job.job_id] = prior.sample_for_demand(demand, rng)
    return types


def write_population(trace_dir, path, seed=0):
    """Write one reusable assignment per enrolled job, including warm-up arrivals."""
    path.parent.mkdir(parents=True, exist_ok=True)
    with TemporaryDirectory(dir=path.parent) as tmp:
        output = Path(tmp) / "population.csv"
        with output.open("w", newline="", encoding="utf-8") as stream:
            writer = csv.writer(stream, lineterminator="\n")
            writer.writerow(
                (
                    "pairing",
                    "job_id",
                    "phase",
                    "seed",
                    "population",
                    "patience_cutoff_s",
                    "value_per_reference_node_hour",
                    "instant_value_credits",
                    "requires_gpu",
                )
            )
            for pairing in PAIRINGS:
                jobs = load_slice(trace_dir, pairing, "none").bidders
                types = sample_recorded_types(
                    jobs, seed, value_and_patience=mixed_preferences
                )
                for job in jobs:
                    typ = types[job.job_id]
                    rate = typ.baseline_value / typ.demand.reference_node_hours
                    phase = "warmup" if job.submit_s < WARMUP_S else "measured"
                    writer.writerow(
                        (
                            pairing,
                            job.job_id,
                            phase,
                            seed,
                            population_label(typ.patience_s, rate),
                            typ.patience_s,
                            rate,
                            typ.baseline_value,
                            int(typ.requires_gpu),
                        )
                    )
        output.replace(path)


def read_population(path, pairing, jobs):
    """Join the saved job types to one complete stream, including its warm-up."""
    with path.open(newline="", encoding="utf-8") as stream:
        rows = [row for row in csv.DictReader(stream) if row["pairing"] == pairing]
    by_id = {row["job_id"]: row for row in rows}
    if (
        len(by_id) != len(rows)
        or len(by_id) != len(jobs)
        or set(by_id) != {j.job_id for j in jobs}
    ):
        raise ValueError(
            f"stream {pairing}: population and trace job IDs do not match one to one"
        )
    if len({row["seed"] for row in rows}) != 1:
        raise ValueError(f"stream {pairing}: expected one population seed")
    types = {}
    for job in jobs:
        row = by_id[job.job_id]
        demand = ResourceDemand(
            job.num_nodes, job.runtime_s * job.reference_speed, job.source
        )
        rate = float(row["value_per_reference_node_hour"])
        cutoff = float(row["patience_cutoff_s"])
        value = float(row["instant_value_credits"])
        phase = "warmup" if job.submit_s < WARMUP_S else "measured"
        if (
            row["phase"] != phase
            or row["requires_gpu"] not in {"0", "1"}
            or row["population"] != population_label(cutoff, rate)
            or not isclose(value, rate * demand.reference_node_hours, rel_tol=1e-12)
        ):
            raise ValueError(
                f"{job.job_id}: population record disagrees with the replay"
            )
        types[job.job_id] = JobType(
            demand, row["requires_gpu"] == "1", value, cutoff, CompletionCurve.LINEAR
        )
    return types


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--traces", type=Path, default=TRACE_DIR)
    parser.add_argument("--seed", type=int, default=0)
    parser.add_argument("--out", type=Path, required=True)
    args = parser.parse_args()
    write_population(args.traces, args.out, args.seed)


if __name__ == "__main__":
    main()
