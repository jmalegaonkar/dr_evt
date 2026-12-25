"""Sample real jobs, assign three completion curves, and size five platform shares."""

import argparse
import csv
from collections import Counter
from dataclasses import dataclass, replace
from datetime import datetime
from math import ceil, isclose, isfinite
from pathlib import Path
from random import Random
from tempfile import TemporaryDirectory

from ..job_type_priors import (
    CompletionCurve,
    EmpiricalDemand,
    IndependentValueAndPatience,
    JobType,
    JobTypePrior,
    ResourceDemand,
    ScaledBeta,
)
from ..jobs import Job
from ..platforms import LC_CORE_HOUR_TARIFFS, execution_seconds, federation
from .five_platforms import PACIFIC
from .population import CUTOFF_RANGE_S, RATE_RANGE
from .recorded import TRACE_DIR
from .traces import drop_reason, read_lc

DAY_HOURS = 24
TARGET_LOAD = 0.75


@dataclass(frozen=True)
class Sample:
    job: Job
    typ: JobType
    trace: str
    source_row: int
    recorded_submit_s: int
    reference_bill_credits: float | None = None

    def to_row(self, *, time_only=False):
        row = dict(
            job_id=self.job.job_id,
            source=self.job.source,
            trace=self.trace,
            source_row=self.source_row,
            recorded_submit_s=self.recorded_submit_s,
            replay_submit_s=self.job.submit_s,
            num_nodes=self.job.num_nodes,
            source_limit_s=self.job.limit_s,
            source_runtime_s=self.job.runtime_s,
            source_cpu_speed=self.job.reference_speed,
            reference_runtime_s=self.typ.demand.reference_runtime_s,
            requires_gpu=int(self.typ.requires_gpu),
            curve=self.typ.curve.name.lower(),
            patience_s=self.typ.patience_s,
        )
        if time_only:
            return row
        row["value_per_reference_node_hour"] = (
            self.typ.baseline_value / self.typ.demand.reference_node_hours
        )
        row["instant_value_credits"] = self.typ.baseline_value
        if self.reference_bill_credits is not None:
            row["reference_bill_credits"] = self.reference_bill_credits
            row["private_premium_credits"] = (
                self.typ.baseline_value - self.reference_bill_credits
            )
        return row


def trace_sampling_frame(trace_dir, profiles):
    """Pool and deduplicate completed, usable records from all five source machines."""
    pool, files = {}, []
    for path in sorted(trace_dir.glob("*.csv")):
        source = path.stem.split("_")[0]
        if source == "tuo":
            source = "tuolumne"
        profile = profiles[source]
        completed = read_lc(source, path, completed_only=True)
        eligible = duplicates = 0
        for row in completed:
            if drop_reason(row) or row.nodes > profile.total_nodes:
                continue
            # A row without an identifier is linkable only within its own file.
            identity = f"{source}/{row.identity}"
            if row.identity.startswith("row:"):
                identity = f"{source}/{path.name}/{row.identity}"
            if identity in pool:
                previous = pool[identity][1]
                if (
                    previous.submit,
                    previous.nodes,
                    previous.limit,
                    previous.runtime,
                ) != (row.submit, row.nodes, row.limit, row.runtime):
                    raise ValueError(f"conflicting records for {identity}")
                duplicates += 1
                continue
            pool[identity] = (path.name, row)
            eligible += 1
        files.append(
            dict(
                trace=path.name,
                source=source,
                completed=len(completed),
                excluded=len(completed) - eligible - duplicates,
                duplicates=duplicates,
                unique_eligible=eligible,
            )
        )
    return pool, files


def trace_sample(key, filename, row, source_speed, typ):
    local = datetime.fromtimestamp(row.submit, PACIFIC)
    job = Job(
        key,
        local.hour * 3600 + local.minute * 60 + local.second,
        row.nodes,
        row.limit,
        0.0,
        requires={"gpu" if typ.requires_gpu else "cpu"},
        runtime_s=row.runtime,
        source=row.source,
        reference_speed=source_speed,
    )
    return Sample(job, typ, filename, row.order + 1, row.submit)


def sample_traces(trace_dir, profiles, count, seed):
    """Give every unique eligible job in the pooled files one chance to be drawn."""
    pool, files = trace_sampling_frame(trace_dir, profiles)
    if not 1 <= count <= len(pool):
        raise ValueError(f"requested {count} jobs from {len(pool)} eligible rows")
    keys = Random(seed).sample(list(pool), count)
    demands = tuple(
        ResourceDemand(r.nodes, r.runtime * profiles[r.source].speed["cpu"], filename)
        for filename, r in (pool[key] for key in keys)
    )
    prior = JobTypePrior(
        EmpiricalDemand(demands),
        IndependentValueAndPatience(
            ScaledBeta(*RATE_RANGE), ScaledBeta(*CUTOFF_RANGE_S)
        ),
        curve_probabilities=(1 / 3, 1 / 3, 1 / 3),
    )
    population = []
    for key, demand in zip(keys, demands, strict=True):
        filename, row = pool[key]
        typ = prior.sample_for_demand(
            demand, Random(f"fivek-three-curves/{seed}/{key}")
        )
        population.append(
            trace_sample(key, filename, row, profiles[row.source].speed["cpu"], typ)
        )
    population.sort(key=lambda s: (s.job.submit_s, s.job.source, s.trace, s.source_row))
    sampled = Counter(s.trace for s in population)
    for file in files:
        file["sampled"] = sampled[file["trace"]]
    return population, files


def calibrate_starting_values(samples, capacities):
    """Add a frozen, queue-independent execution bill to each private value draw."""
    profiles = federation(
        ".",
        share={r["platform"]: float(r["share"]) for r in capacities},
        names=[r["platform"] for r in capacities],
        execution_tariffs=LC_CORE_HOUR_TARIFFS,
    )
    calibrated = []
    for sample in samples:
        if sample.reference_bill_credits is not None:
            raise ValueError(f"{sample.job.job_id}: starting value already calibrated")
        job = sample.job
        bills = [p.cost(job) for p in profiles.values() if p.fits(job)]
        if not bills:
            raise ValueError(f"{job.job_id}: no compatible share to price")
        benchmark = min(bills)
        typ = replace(sample.typ, baseline_value=benchmark + sample.typ.baseline_value)
        calibrated.append(replace(sample, typ=typ, reference_bill_credits=benchmark))
    return calibrated


def read_samples(path, *, time_only=False):
    """Restore saved jobs. Time-only replays score each job on a unit scale."""
    population, seen = [], set()
    with path.open(newline="", encoding="utf-8") as stream:
        for row in csv.DictReader(stream):
            key, filename = row["job_id"], row["trace"]
            gpu = row["requires_gpu"] == "1"
            if key in seen or row["requires_gpu"] not in {"0", "1"}:
                raise ValueError(f"duplicate job or invalid GPU flag: {key}")
            seen.add(key)
            job = Job(
                key,
                int(row["replay_submit_s"]),
                int(row["num_nodes"]),
                int(row["source_limit_s"]),
                0.0,
                requires={"gpu" if gpu else "cpu"},
                runtime_s=int(row["source_runtime_s"]),
                source=row["source"],
                reference_speed=float(row["source_cpu_speed"]),
            )
            demand = ResourceDemand(
                job.num_nodes, float(row["reference_runtime_s"]), filename
            )
            typ = JobType(
                demand,
                gpu,
                1.0 if time_only else float(row["instant_value_credits"]),
                float(row["patience_s"]),
                CompletionCurve[row["curve"].upper()],
            )
            if not isclose(
                demand.reference_runtime_s, job.runtime_s * job.reference_speed
            ) or (
                not time_only
                and not isclose(
                    typ.baseline_value,
                    float(row["value_per_reference_node_hour"])
                    * demand.reference_node_hours,
                )
            ):
                raise ValueError(f"reference units disagree for {key}")
            benchmark = None
            if not time_only and (
                "reference_bill_credits" in row or "private_premium_credits" in row
            ):
                benchmark = float(row["reference_bill_credits"])
                premium = float(row["private_premium_credits"])
                if (
                    not isfinite(benchmark)
                    or benchmark < 0
                    or premium < 0
                    or not isclose(
                        typ.baseline_value, benchmark + premium, rel_tol=1e-12
                    )
                ):
                    raise ValueError(f"starting value components disagree for {key}")
            population.append(
                Sample(
                    job,
                    typ,
                    filename,
                    int(row["source_row"]),
                    int(row["recorded_submit_s"]),
                    benchmark,
                )
            )
    return population


def planned_work(population, profiles, nodes):
    """Estimate local node-hours under a capacity-weighted split of eligible work."""
    hours = dict.fromkeys(profiles, 0.0)
    for sample in population:
        j = sample.job
        effort = {
            k: j.num_nodes * execution_seconds(j, p) / 3600
            for k, p in profiles.items()
            if p.fits(j) and j.num_nodes <= nodes[k]
        }
        if not effort:
            raise ValueError(
                f"no eligible platform for {j.job_id} ({j.num_nodes} nodes)"
            )
        # Probability proportional to whole-site nodes / local node-hours.
        # Expected site work = probability * local node-hours.
        weight = sum(profiles[k].total_nodes / e for k, e in effort.items())
        for k in effort:
            hours[k] += profiles[k].total_nodes / weight
    return hours


def size_federation(population, profiles):
    total = {k: p.total_nodes for k, p in profiles.items()}
    budget = DAY_HOURS * TARGET_LOAD
    full_hours = planned_work(population, profiles, total)
    nodes = {k: max(1, ceil(w / budget)) for k, w in full_hours.items()}
    # If a wide job lost all its options, give the largest compatible site
    # a wide enough share. Then account for work displaced by smaller shares.
    for sample in population:
        j = sample.job
        compatible = [k for k, p in profiles.items() if p.fits(j)]
        if not any(j.num_nodes <= nodes[k] for k in compatible):
            nodes[max(compatible, key=total.get)] = j.num_nodes
    while True:
        if any(nodes[k] > total[k] for k in nodes):
            raise ValueError(
                "24-hour demand exceeds the target under the planning split"
            )
        hours = planned_work(population, profiles, nodes)
        required = {k: max(nodes[k], ceil(w / budget)) for k, w in hours.items()}
        if required == nodes:
            break
        nodes = required
    return [
        dict(
            platform=k,
            physical_nodes=total[k],
            federated_nodes=n,
            share=n / total[k],
            planned_node_hours=hours[k],
            scenario_hours=DAY_HOURS,
            target_load=TARGET_LOAD,
            planned_load=hours[k] / (DAY_HOURS * n),
        )
        for k, n in nodes.items()
    ]


def write_csv(path, rows):
    with path.open("w", newline="", encoding="utf-8") as stream:
        writer = csv.DictWriter(stream, fieldnames=rows[0], lineterminator="\n")
        writer.writeheader()
        writer.writerows(rows)


def write_population(out, jobs, sources, capacities):
    out.mkdir(parents=True, exist_ok=True)
    with TemporaryDirectory(dir=out) as tmp:
        tables = {"jobs": jobs, "sources": sources, "capacity": capacities}
        for name, rows in tables.items():
            write_csv(Path(tmp) / f"{name}.csv", rows)
        for name in tables:
            (Path(tmp) / f"{name}.csv").replace(out / f"{name}.csv")


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--traces", type=Path, default=TRACE_DIR)
    parser.add_argument("--out", type=Path, required=True)
    parser.add_argument("--count", type=int, default=5000)
    parser.add_argument("--seed", type=int, default=0)
    parser.add_argument(
        "--value-model",
        choices=("cost-plus", "absolute-rate"),
        default="cost-plus",
        help="interpret the private draw as a premium over the minimum bill or as the full value",
    )
    args = parser.parse_args()
    profiles = federation(".")
    population, files = sample_traces(args.traces, profiles, args.count, args.seed)
    capacities = size_federation(population, profiles)
    if args.value_model == "cost-plus":
        population = calibrate_starting_values(population, capacities)
    write_population(args.out, [s.to_row() for s in population], files, capacities)


if __name__ == "__main__":
    main()
