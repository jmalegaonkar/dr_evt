"""Replay greedy first-price queue admissions under two private-value distributions."""

import argparse
from collections import Counter
from dataclasses import replace
from math import ceil, isclose
from pathlib import Path
from tempfile import TemporaryDirectory

from ..bids import Decision
from ..job_type_priors.distributions import platform_value_ranges, sample_platform_value
from ..market import CLEARING_SECONDS, run
from ..matching import greedy_bid_matching
from ..platforms import execution_seconds
from ..queues.native import Site
from ..replay.posted_rate_population import POPULATION
from ..replay.three_curve_population import read_samples
from .reporting import write_table
from .three_curve_dispatch import load_profiles


RESULTS = Path(__file__).resolve().parents[1] / "results" / "platform_bid_ranges"


def declared_jobs(jobs, profiles, *, shared, seed):
    """Keep all compatible draws for reporting; submit bids that cover the floor."""
    costs = {name: p.execution_tariff.per_core_hour for name, p in profiles.items()}
    bounds = platform_value_ranges(costs, shared=shared)
    declarations, eligible_jobs = {}, []
    for job in jobs:
        bids = {
            name: sample_platform_value(job.job_id, name, bounds[name], seed=seed)
            for name, profile in profiles.items()
            if profile.fits(job)
        }
        declarations[job.job_id] = bids
        eligible = {name: rate for name, rate in bids.items() if rate >= costs[name]}
        eligible_jobs.append(replace(job, bid=eligible))
    return eligible_jobs, declarations


def first_price_pass(batch, sites):
    """Rank by the per-core-hour rate and bill the winner for local execution."""
    profiles = [site.profile for site in sites]
    bids = [[job.price(p.name) for p in profiles] for job in batch]
    winners = []
    for i, k in greedy_bid_matching(bids):
        job, profile = batch[i], profiles[k]
        cores = job.num_nodes * profile.execution_tariff.cores_per_node
        charge = bids[i][k] * cores * execution_seconds(job, profile) / 3600
        winners.append(Decision(job.job_id, profile.name, charge))
    return winners


def replay(jobs, profiles, *, shared, seed, prefix=32):
    jobs, declarations = declared_jobs(jobs, profiles, shared=shared, seed=seed)
    return replay_declared(jobs, profiles, declarations, prefix=prefix)


def replay_declared(jobs, profiles, declarations, *, prefix=32):
    """Replay saved bids, recording each winner's clearing pass and local finish."""
    if not jobs:
        raise ValueError("the replay requires at least one job")
    if prefix < 1:
        raise ValueError("the FIFO prefix must be positive")
    jobs = sorted(jobs, key=lambda job: job.submit_s)
    pass_counts, winning_pass = Counter(), {}

    def choose(batch, sites, now):
        decisions = first_price_pass(batch, sites)
        pass_counts[now] += 1
        for winner in decisions:
            winning_pass[winner.job_id] = pass_counts[now]
        return decisions

    # Even if every job arrived together at the end, allow its prefix to clear.
    last_tick = ceil(jobs[-1].submit_s / CLEARING_SECONDS)
    cutoff = (last_tick + ceil(len(jobs) / prefix)) * CLEARING_SECONDS
    outcomes = run(
        jobs, [Site(p) for p in profiles.values()], until_s=cutoff, prefix=prefix,
        dispatch="window-matching", choose=choose,
        reject_permanently=lambda job: not job.bid,
    )
    rows = []
    for job, outcome in zip(jobs, outcomes, strict=True):
        placed = outcome.platform is not None
        if job.job_id != outcome.job_id or bool(job.bid) != placed:
            raise RuntimeError(f"{job.job_id}: missing or unexpected assignment")
        bids = declarations[job.job_id]
        row = dict(
            job_id=job.job_id, source=job.source, submit_s=job.submit_s,
            num_nodes=job.num_nodes, requires_gpu=int("gpu" in job.requires),
            source_runtime_s=job.runtime_s, source_limit_s=job.limit_s,
            **{f"bid_per_core_hour_{name}": bids.get(name) for name in profiles},
            eligible_platforms=len(job.bid),
            status="below_all_floors" if bids else "no_compatible_platform",
            platform=outcome.platform, admitted_s=outcome.admitted_s,
            matching_pass=winning_pass.get(job.job_id), start_s=outcome.start_s,
            finish_s=outcome.finish_s, turnaround_min=None, billable_core_hours=None,
            winning_rate=None, platform_cost_credits=0.0, payment_credits=0.0,
        )
        if placed:
            p = profiles[outcome.platform]
            runtime = outcome.finish_s - outcome.start_s
            hours = job.num_nodes * p.execution_tariff.cores_per_node * runtime / 3600
            rate = job.price(p.name)
            if runtime != execution_seconds(job, p) or not isclose(
                outcome.charge, rate * hours
            ):
                raise RuntimeError(f"{job.job_id}: bill disagrees with native execution")
            row.update(
                status="completed", turnaround_min=(outcome.finish_s - job.submit_s) / 60,
                billable_core_hours=hours, winning_rate=rate,
                platform_cost_credits=p.cost(job), payment_credits=outcome.charge,
            )
        rows.append(row)
    return rows


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--population", type=Path, default=POPULATION)
    parser.add_argument("--out", type=Path, default=RESULTS)
    parser.add_argument("--seed", type=int, default=0)
    args = parser.parse_args()
    profiles = load_profiles(args.population / "capacity.csv")
    samples = read_samples(args.population / "jobs.csv", time_only=True)
    jobs = [sample.job for sample in samples]
    args.out.mkdir(parents=True, exist_ok=True)
    with TemporaryDirectory(dir=args.out) as temp:
        names = ("shared_range.csv", "platform_specific_ranges.csv")
        for filename, shared in zip(names, (True, False), strict=True):
            rows = replay(jobs, profiles, shared=shared, seed=args.seed)
            write_table(Path(temp) / filename, rows)
        for name in names:
            (Path(temp) / name).replace(args.out / name)


if __name__ == "__main__":
    main()
