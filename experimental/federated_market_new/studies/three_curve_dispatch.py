"""Compare turnaround, utility and execution-cost dispatch on the saved five-site day."""

import argparse
import csv
from collections import defaultdict
from functools import partial
from pathlib import Path
from statistics import fmean

from ..job_type_priors import CompletionCurve
from ..market import run
from ..platforms import (
    CoreHourTariff,
    LC_CORE_HOUR_TARIFFS,
    execution_seconds,
    federation,
)
from ..queues.native import Site
from ..replay.recorded import DAY
from ..replay.three_curve_population import read_samples
from .forecast_objective import choose_arrival
from .performance_dispatch import dispatch_by_turnaround
from .reporting import p95, write_table

PACKAGE = Path(__file__).resolve().parents[1]
POPULATION = PACKAGE / "populations" / "three_curves_5000_cost_based"
RESULTS = PACKAGE / "results" / "three_curve_dispatch_cost_based"


def load_profiles(capacity_file):
    with capacity_file.open(newline="", encoding="utf-8") as stream:
        capacity = list(csv.DictReader(stream))
    shares = {r["platform"]: float(r["share"]) for r in capacity}
    tariffs = LC_CORE_HOUR_TARIFFS
    if capacity and "credits_per_core_hour" in capacity[0]:
        tariffs = {
            r["platform"]: CoreHourTariff(
                float(r["credits_per_core_hour"]), int(r["cores_per_node"])
            )
            for r in capacity
        }
    profiles = federation(".", share=shares, execution_tariffs=tariffs)
    nodes = {r["platform"]: int(r["federated_nodes"]) for r in capacity}
    if {k: p.exposed_nodes for k, p in profiles.items()} != nodes:
        raise ValueError("instantiated platform sizes differ from the saved population")
    return profiles


def replay(population, profiles, policy, choose):
    jobs = [s.job for s in population]
    outcomes = run(
        jobs,
        [Site(p) for p in profiles.values()],
        until_s=DAY,
        dispatch="arrival",
        choose=choose,
    )
    rows = []
    for sample, result in zip(population, outcomes, strict=True):
        job, typ = sample.job, sample.typ
        if result.job_id != job.job_id or result.admitted_s != job.submit_s:
            raise RuntimeError(f"{job.job_id}: missing or out-of-order admission")
        profile = profiles[result.platform]
        runtime = result.finish_s - result.start_s
        if not profile.fits(job) or runtime != execution_seconds(job, profile):
            raise RuntimeError(
                f"{job.job_id}: incompatible placement or wrong duration"
            )
        elapsed = result.finish_s - job.submit_s
        gross = typ.completion_value(elapsed, has_gpu="gpu" in profile.hardware)
        rows.append(
            dict(
                policy=policy,
                job_id=job.job_id,
                curve=typ.curve.name.lower(),
                source=job.source,
                platform=result.platform,
                submit_s=job.submit_s,
                admit_s=result.admitted_s,
                start_s=result.start_s,
                finish_s=result.finish_s,
                wait_min=(result.start_s - job.submit_s) / 60,
                turn_min=elapsed / 60,
                gross=gross,
                bill=result.charge,
                net=gross - result.charge,
                before_cutoff=(
                    None
                    if typ.curve is CompletionCurve.EXPONENTIAL
                    else int(elapsed < typ.patience_s)
                ),
            )
        )
    return rows


def summarize(placements):
    groups = defaultdict(list)
    for row in placements:
        for curve in ("all", row["curve"]):
            groups[row["policy"], curve].append(row)
    summaries = []
    for (policy, curve), rows in groups.items():
        cutoffs = [r["before_cutoff"] for r in rows if r["before_cutoff"] is not None]
        summaries.append(
            dict(
                policy=policy,
                curve=curve,
                jobs=len(rows),
                mean_wait_min=fmean(r["wait_min"] for r in rows),
                mean_turn_min=fmean(r["turn_min"] for r in rows),
                p95_turn_min=p95([r["turn_min"] for r in rows]),
                mean_gross=fmean(r["gross"] for r in rows),
                mean_bill=fmean(r["bill"] for r in rows),
                mean_net=fmean(r["net"] for r in rows),
                negative_net_jobs=sum(r["net"] < 0 for r in rows),
                jobs_with_cutoff=len(cutoffs),
                before_cutoff=sum(cutoffs) if cutoffs else None,
            )
        )
    return summaries


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--population", type=Path, default=POPULATION)
    parser.add_argument("--out", type=Path, default=RESULTS)
    parser.add_argument(
        "--policy",
        choices=("basic", "utility", "cheapest"),
        help="run just this dispatcher and write policy-prefixed tables",
    )
    args = parser.parse_args()
    population = read_samples(args.population / "jobs.csv")
    profiles = load_profiles(args.population / "capacity.csv")
    types = {s.job.job_id: s.typ for s in population}

    def value(job, elapsed):
        typ = types[job.job_id]
        return typ.baseline_value * typ.curve.retention(elapsed, typ.patience_s)

    rules = {
        "basic": dispatch_by_turnaround,
        "utility": partial(
            choose_arrival,
            forecast="dispatcher",
            objective="surplus",
            completion_value=value,
        ),
        "cheapest": partial(
            choose_arrival, forecast="dispatcher", objective="cheapest"
        ),
    }
    policies = (args.policy,) if args.policy else ("basic", "utility")
    placements = []
    for policy in policies:
        placements.extend(replay(population, profiles, policy, rules[policy]))
    prefix = f"{args.policy}_" if args.policy else ""
    args.out.mkdir(parents=True, exist_ok=True)
    write_table(args.out / f"{prefix}placements.csv", placements)
    write_table(args.out / f"{prefix}summary.csv", summarize(placements))


if __name__ == "__main__":
    main()
