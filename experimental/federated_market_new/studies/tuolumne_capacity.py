"""Replay time-utility dispatch against lowest-bill or earliest-finish routing."""

import argparse
from collections import defaultdict
from pathlib import Path
from statistics import fmean, median

from ..job_type_priors import CompletionCurve
from ..market import run
from ..platforms import Tuolumne, execution_seconds
from ..queues.native import Site
from ..replay.posted_rate_population import POPULATION as POSTED_RATE_POPULATION
from ..replay.recorded import DAY
from ..replay.three_curve_population import read_samples
from .forecast_objective import choose_arrival
from .performance_dispatch import dispatch_by_turnaround, dispatcher_wait
from .reporting import p95, write_table
from .three_curve_dispatch import PACKAGE, POPULATION, load_profiles

RESULTS = PACKAGE / "results" / "tuolumne_capacity"
CAPACITIES = (300, 225, 150)
POLICIES = ("cheapest", "retention")


def replay(samples, profiles, policy, *, record_earliest=False):
    jobs = [s.job for s in samples]
    preferences = {s.job.job_id: (s.typ.curve, s.typ.patience_s) for s in samples}
    predicted_wait = {}
    earliest_on_snapshot = {}

    def retention(job, elapsed):
        curve, patience = preferences[job.job_id]
        return curve.retention(elapsed, patience)

    def choose(batch, sites, now):
        (job,) = batch
        if policy == "basic" or record_earliest:
            earliest = dispatch_by_turnaround(batch, sites, now)
            earliest_on_snapshot[job.job_id] = earliest[job.job_id].profile.name
        if policy == "basic":
            placement = earliest
        else:
            placement = choose_arrival(
                batch,
                sites,
                now,
                forecast="dispatcher",
                objective=policy,
                completion_value=retention,
            )
        site = placement[job.job_id]
        duration = execution_seconds(job, site.profile)
        predicted_wait[job.job_id] = dispatcher_wait(job, site, duration)
        return placement

    outcomes = run(
        jobs,
        [Site(p) for p in profiles.values()],
        until_s=DAY,
        dispatch="arrival",
        choose=choose,
    )
    rows = []
    for sample, r in zip(samples, outcomes, strict=True):
        j, typ = sample.job, sample.typ
        if j.job_id != r.job_id or r.admitted_s != j.submit_s:
            raise RuntimeError(
                f"{j.job_id}: missing or out-of-order immediate admission"
            )
        elapsed = r.finish_s - j.submit_s
        rows.append(
            dict(
                tuolumne_nodes=profiles["tuolumne"].exposed_nodes,
                policy=policy,
                job_id=j.job_id,
                curve=typ.curve.name.lower(),
                platform=r.platform,
                submit_s=j.submit_s,
                admit_s=r.admitted_s,
                start_s=r.start_s,
                finish_s=r.finish_s,
                predicted_wait_s=predicted_wait[j.job_id],
                bill_credits=r.charge,
                retention=retention(j, elapsed),
                before_cutoff=(
                    None
                    if typ.curve is CompletionCurve.EXPONENTIAL
                    else int(elapsed < typ.patience_s)
                ),
            )
        )
        if record_earliest:
            rows[-1]["earliest_platform_on_snapshot"] = earliest_on_snapshot[j.job_id]
    return rows


def summarize(rows):
    groups = defaultdict(list)
    for r in rows:
        for category, label in (
            ("overall", "all"),
            ("curve", r["curve"]),
            ("platform", r["platform"]),
        ):
            groups[r["tuolumne_nodes"], r["policy"], category, label].append(r)
    summaries = []
    for (size, policy, category, label), group in groups.items():
        waits = [r["start_s"] - r["submit_s"] for r in group]
        turns = [r["finish_s"] - r["submit_s"] for r in group]
        cutoffs = [r["before_cutoff"] for r in group if r["before_cutoff"] is not None]
        summaries.append(
            dict(
                tuolumne_nodes=size,
                policy=policy,
                category=category,
                label=label,
                jobs=len(group),
                mean_turn_min=fmean(turns) / 60,
                mean_wait_min=fmean(waits) / 60,
                median_wait_min=median(waits) / 60,
                p95_wait_min=p95(waits) / 60,
                mean_predicted_wait_min=fmean(r["predicted_wait_s"] for r in group)
                / 60,
                mean_abs_wait_error_min=fmean(
                    abs(r["predicted_wait_s"] - w)
                    for r, w in zip(group, waits, strict=True)
                )
                / 60,
                mean_retention=fmean(r["retention"] for r in group),
                mean_bill_credits=fmean(r["bill_credits"] for r in group),
                jobs_with_cutoff=len(cutoffs),
                before_cutoff=sum(cutoffs) if cutoffs else None,
            )
        )
    return summaries


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        "--compare-base",
        action="store_true",
        help="compare only the base dispatcher and time utility at the saved capacity",
    )
    parser.add_argument("--population", type=Path)
    parser.add_argument("--out", type=Path)
    args = parser.parse_args()
    population = args.population or (
        POSTED_RATE_POPULATION if args.compare_base else POPULATION
    )
    out = args.out or (
        RESULTS.parent / "posted_rate_dispatch_10000" if args.compare_base else RESULTS
    )
    samples = read_samples(population / "jobs.csv", time_only=True)
    profiles = load_profiles(population / "capacity.csv")
    base = profiles["tuolumne"]
    rows = []
    sizes = (base.exposed_nodes,) if args.compare_base else CAPACITIES
    policies = ("basic", "retention") if args.compare_base else POLICIES
    for nodes in sizes:
        profiles["tuolumne"] = Tuolumne(
            ".", share=nodes / base.total_nodes, execution_tariff=base.execution_tariff
        )
        for policy in policies:
            rows.extend(
                replay(samples, profiles, policy, record_earliest=args.compare_base)
            )
    out.mkdir(parents=True, exist_ok=True)
    write_table(out / "placements.csv", rows)
    write_table(out / "summary.csv", summarize(rows))


if __name__ == "__main__":
    main()
