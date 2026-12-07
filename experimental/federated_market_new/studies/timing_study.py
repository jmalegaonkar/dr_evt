"""Paired study of dispatch and privately reported patience for completion time."""

import argparse
from collections import Counter, defaultdict
from dataclasses import dataclass
from itertools import groupby
from pathlib import Path
from statistics import mean
from tempfile import TemporaryDirectory

from federated_market.platforms import federation

from ..completion import CompletionAuction
from ..market import DISPATCH_MODES, Site, run
from ..replay.synthetic import PILOT_PROFILES, timing_workload
from .reporting import MINUTES_BY_RATE, bootstrap_interval, write_table


@dataclass
class Replay:
    metrics: dict
    destinations: list
    turnaround: list
    utility: list


def replay_fifo(jobs, decisions, shares, cutoff):
    """Keep every destination and admission time; restore input order within ties."""
    admitted = [
        (j, row)
        for j, row in zip(jobs, decisions, strict=True)
        if row.platform is not None
    ]
    with TemporaryDirectory() as work:
        sites = {
            k: Site(p) for k, p in federation(work, share=shares, names=shares).items()
        }
        for job, row in sorted(admitted, key=lambda entry: entry[1].admitted_s):
            site = sites[row.platform]
            site.advance_to(row.admitted_s)
            # Matching commits single jobs to each site in every pass.
            site.admit(row.admitted_s, [job])
        return {
            row.job_id: row for site in sites.values() for row in site.outcomes(cutoff)
        }


def replay(jobs, base, decay, mode, individual):
    pivots = mode == "window-joint" and individual
    auction = CompletionAuction(
        base, decay, individual=individual, record_pivots=pivots
    )
    shares = {p.name: 8 / p.total_nodes for p in PILOT_PROFILES}
    cutoff = jobs[-1].submit_s + 1800
    with TemporaryDirectory() as work:
        sites = [Site(p) for p in federation(work, share=shares, names=shares).values()]
        rows = run(
            jobs,
            sites,
            until_s=cutoff,
            dispatch=mode,
            choose=auction.match if mode == "window-matching" else auction.joint,
        )

    # Count within-site, same-tick pairs that arrived in one order and were sent
    # into the native queue in the opposite order. Backfill execution order is separate.
    order = {j.job_id: i for i, j in enumerate(jobs)}
    pairs = inversions = 0
    for site in sites:
        for _, group in groupby(site.admissions, key=lambda entry: entry[1]):
            ranks = [order[j.job_id] for j, _, _ in group]
            pairs += len(ranks) * (len(ranks) - 1) // 2
            inversions += sum(
                rank > later for i, rank in enumerate(ranks) for later in ranks[i + 1 :]
            )

    realized, turnaround, destinations = [], [], []
    for job, row in zip(jobs, rows, strict=True):
        if job.job_id != row.job_id:
            raise RuntimeError("cohort order changed")
        elapsed = None if row.platform is None else row.finish_s - row.submit_s
        turnaround.append(elapsed)
        destinations.append(row.platform)
        realized.append(
            0.0 if elapsed is None else auction.true_value(job, elapsed) - row.charge
        )
    completed = [t for t in turnaround if t is not None]
    charges = sum(r.charge for r in rows if r.platform is not None)
    premiums = list(auction.premiums.values())
    metrics = dict(
        jobs=len(jobs),
        completed=len(completed),
        utility=mean(realized),
        turnaround_s=mean(completed) if completed else None,
        gross_value=(sum(realized) + charges) / len(jobs),
        tariff=charges / len(jobs),
        negative_utility=sum(u < -1e-9 for u in realized),
        same_site_pairs=pairs,
        inversions=inversions,
        approximate=auction.approximate_clearings,
        priced=len(premiums),
        positive_premiums=sum(p > 1e-9 for p in premiums),
        negative_premiums=sum(p < -1e-9 for p in premiums),
        premium_total=sum(premiums),
    )
    metrics.update(order_net_effect=None, order_turnaround_effect_s=None)
    if mode == "window-matching":
        fifo = replay_fifo(jobs, rows, shares, cutoff)
        fifo_net = 0.0
        fifo_time = 0
        for job in jobs:
            if job.job_id in fifo:
                row = fifo[job.job_id]
                elapsed = row.finish_s - row.submit_s
                fifo_net += auction.true_value(job, elapsed) - row.charge
                fifo_time += elapsed
        metrics["order_net_effect"] = (sum(realized) - fifo_net) / len(jobs)
        if completed:
            metrics["order_turnaround_effect_s"] = (sum(completed) - fifo_time) / len(
                completed
            )
    return Replay(metrics, destinations, turnaround, realized)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--seeds", type=int, default=48)
    parser.add_argument(
        "--out", type=Path, help="write per-stream metrics and seeded user types"
    )
    args = parser.parse_args()
    if args.seeds < 1:
        parser.error("--seeds must be positive")
    users, records, samples = [], [], defaultdict(list)
    by_patience = defaultdict(Counter)
    for seed in range(args.seeds):
        for shape in ("spread", "burst"):
            jobs, base, decay = timing_workload(seed, shape)
            if shape == "spread":
                counts = Counter(j.user for j in jobs)
                for user, rate in decay.items():
                    users.append(
                        dict(
                            seed=seed,
                            user=user,
                            jobs=counts[user],
                            half_life_minutes=MINUTES_BY_RATE[rate],
                            lambda_per_hour=rate,
                        )
                    )
            for mode in DISPATCH_MODES:
                for individual in (False, True):
                    info = "individual" if individual else "population"
                    result = replay(jobs, base, decay, mode, individual)
                    samples[shape, mode, info].append(result)
                    records.append(
                        dict(
                            seed=seed,
                            arrivals=shape,
                            dispatch=mode,
                            patience=info,
                            **result.metrics,
                        )
                    )
                    for job, elapsed, net in zip(
                        jobs, result.turnaround, result.utility, strict=True
                    ):
                        rate = decay[job.user]
                        half_life = MINUTES_BY_RATE[rate]
                        bucket = by_patience[shape, mode, info, half_life]
                        bucket.update(
                            jobs=1,
                            completed=int(elapsed is not None),
                            total_utility=net,
                            total_turnaround_s=elapsed or 0,
                            common_completed=0,
                            common_turnaround_s=0,
                        )
                public = samples[shape, mode, "population"][-1]
                private = samples[shape, mode, "individual"][-1]
                for job, tp, ti in zip(
                    jobs, public.turnaround, private.turnaround, strict=True
                ):
                    if tp is not None and ti is not None:
                        rate = decay[job.user]
                        half_life = MINUTES_BY_RATE[rate]
                        for info, elapsed in (("population", tp), ("individual", ti)):
                            by_patience[shape, mode, info, half_life].update(
                                common_completed=1, common_turnaround_s=elapsed
                            )
    if args.out is not None:
        args.out.mkdir(parents=True, exist_ok=True)
        classes = [
            dict(
                arrivals=shape,
                dispatch=mode,
                patience=info,
                half_life_minutes=half_life,
                **totals,
            )
            for (shape, mode, info, half_life), totals in sorted(by_patience.items())
        ]
        for name, rows in (
            ("runs", records),
            ("users", users),
            ("by_patience", classes),
        ):
            write_table(args.out / f"{name}.csv", rows)

    for key, streams in samples.items():
        metrics = [s.metrics for s in streams]
        completed = sum(m["completed"] for m in metrics)
        seconds = sum((m["turnaround_s"] or 0) * m["completed"] for m in metrics)
        pairs = sum(m["same_site_pairs"] for m in metrics)
        inversions = sum(m["inversions"] for m in metrics)
        print(
            *key,
            "net",
            f"{mean(m['utility'] for m in metrics):.5f}",
            "turnaround_s",
            f"{seconds/completed:.2f}" if completed else "n/a",
            "completed",
            completed,
            "of",
            sum(m["jobs"] for m in metrics),
            "reordered_pairs",
            f"{inversions}/{pairs}",
        )

    def contrast(shape, a, b):
        paired = list(zip(samples[(shape,) + a], samples[(shape,) + b], strict=True))
        differences = [x.metrics["utility"] - y.metrics["utility"] for x, y in paired]
        changed = mean(
            k != l
            for x, y in paired
            for k, l in zip(x.destinations, y.destinations, strict=True)
        )
        rerouted = mean(
            k != l
            for x, y in paired
            for k, l in zip(x.destinations, y.destinations, strict=True)
            if k is not None and l is not None
        )
        times = [
            mean(
                tx - ty
                for tx, ty in zip(x.turnaround, y.turnaround, strict=True)
                if tx is not None and ty is not None
            )
            for x, y in paired
        ]
        print(
            shape,
            *a,
            "minus",
            *b,
            "net",
            bootstrap_interval(differences),
            "matched_turnaround_s",
            bootstrap_interval(times),
            "changed_destination_or_admission",
            f"{changed:.2%}",
            "rerouted_among_common_completers",
            f"{rerouted:.2%}",
        )
        return differences

    for shape in ("spread", "burst"):
        personalization = {
            m: contrast(shape, (m, "individual"), (m, "population"))
            for m in DISPATCH_MODES
        }
        for baseline in DISPATCH_MODES[:-1]:
            contrast(shape, ("window-joint", "individual"), (baseline, "individual"))
        matching = samples[shape, "window-matching", "individual"]
        print(
            shape,
            "matching minus same routes in FIFO order",
            "net",
            bootstrap_interval([s.metrics["order_net_effect"] for s in matching]),
            "turnaround_s",
            bootstrap_interval(
                [s.metrics["order_turnaround_effect_s"] for s in matching]
            ),
        )
        print(
            shape,
            "interaction: personalization gain, joint minus same-clock sequential",
            bootstrap_interval(
                [
                    a - b
                    for a, b in zip(
                        personalization["window-joint"],
                        personalization["window-sequential"],
                        strict=True,
                    )
                ]
            ),
        )


if __name__ == "__main__":
    main()
