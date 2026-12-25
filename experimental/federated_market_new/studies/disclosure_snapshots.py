"""Enumerate earlier-finish opportunities on the five-platform earliest-finish history."""

import argparse
from collections import Counter, defaultdict
from concurrent.futures import ProcessPoolExecutor, as_completed
from dataclasses import dataclass
from functools import cache
from itertools import groupby, product
from math import inf
from pathlib import Path

import numpy as np

from ..completion import draw_patience
from ..platforms import execution_seconds
from ..replay.five_platforms import PAIRINGS, WARMUP_S
from ..replay.recorded import TRACE_DIR
from .five_platform_information import (
    GROUP,
    MODELS,
    POLICIES,
    DisclosureAuction,
    fastest,
    prepared,
    simulate,
)
from .reporting import write_table


def contention(times, solo):
    """Smallest unavoidable worst delay and which jobs can exchange a solo finish."""
    delay = int(np.maximum(times - solo, 0).max(axis=1).min())
    n = len(solo)
    masks = set(((times <= solo) @ (1 << np.arange(n))).tolist())
    maximal = [
        m for m in masks if not any(m != other and (m & other) == m for other in masks)
    ]
    union, intersection = 0, (1 << n) - 1
    for mask in maximal:
        union |= mask
        intersection &= mask
    return delay, union ^ intersection


BINS = ("zero", "(0,1]", "(1,5]", "(5,30]", ">30")


def delay_bin(seconds):
    return next(
        label for label, bound in zip(BINS, (0, 60, 300, 1800, inf)) if seconds <= bound
    )


@dataclass
class GroupMenu:
    routes: np.ndarray
    times: np.ndarray
    solo: np.ndarray
    cost: np.ndarray
    # Each job's distinct (destination, turnaround) pairs and the index for every route.
    options: list

    @classmethod
    def forecast(cls, group, sites, now):
        eligible = [
            [
                k
                for k, s in enumerate(sites)
                if s.profile.fits(j) and j.price(s.profile.name) is not None
            ]
            for j in group
        ]

        @cache
        def turns(k, members):
            jobs = [group[i] for i in members]
            site = sites[k]
            return tuple(
                start + execution_seconds(job, site.profile) - job.submit_s
                for job, start in zip(jobs, site.quote_starts(now, jobs), strict=True)
            )

        solo = np.array(
            [
                min(turns(k, (i,))[0] for k in options)
                for i, options in enumerate(eligible)
            ]
        )
        assignments = list(product(*eligible))
        times = np.empty((len(assignments), len(group)), dtype=int)
        for row, route in enumerate(assignments):
            for k in set(route):
                members = tuple(i for i, dest in enumerate(route) if dest == k)
                times[row, list(members)] = turns(k, members)
        routes = np.array(assignments)
        options = []
        cost = np.empty_like(times, dtype=float)
        for i, job in enumerate(group):
            keys, inverse = np.unique(
                np.column_stack((routes[:, i], times[:, i])),
                axis=0,
                return_inverse=True,
            )
            options.append((keys, inverse.reshape(-1)))
            cost[:, i] = [sites[k].profile.cost(job) for k in routes[:, i]]
        return cls(routes, times, solo, cost, options)

    def values(self, jobs, sites, auction):
        columns = []
        for job, (keys, indices) in zip(jobs, self.options, strict=True):
            values = [
                auction.value_on_site(job, sites[k].profile, int(t)) for k, t in keys
            ]
            columns.append(np.array(values)[indices])
        return np.column_stack(columns)

    def best(self, values, site_count):
        # Match the live solver's FIFO enumeration, per-site summation and first tie.
        net = values - self.cost
        scores = np.zeros(len(net))
        for k in range(site_count):
            scores += np.where(self.routes == k, net, 0.0).sum(axis=1)
        return int(scores.argmax())


def snapshot_task(trace_dir, pairing, seeds):
    work = prepared(trace_dir, pairing, MODELS[0], seeds[0])
    reference, ref_local = simulate(work, fastest, sequential=True)
    scheduled = {r.job_id: r for r in reference}
    groups = {}
    offset = 0
    for _, rows in groupby(reference, key=lambda r: r.admitted_s):
        size = sum(1 for _ in rows)
        for i in range(0, size, GROUP):
            span = slice(offset + i, offset + min(i + GROUP, size))
            groups[work.bidders[span.start].job_id] = span
        offset += size
    if offset != len(work.bidders):
        raise AssertionError("reference group partition mismatch")

    draws = {}
    for model in MODELS:
        for seed in seeds:
            jobs = prepared(trace_dir, pairing, model, seed).bidders
            if [j.job_id for j in jobs] != [j.job_id for j in work.bidders]:
                raise AssertionError("unaligned type draws")
            decay = draw_patience((j.user for j in jobs), seed)
            draws[model, seed] = jobs, {
                p: DisclosureAuction(decay, model, p) for p in POLICIES
            }

    physical, scores = [], defaultdict(Counter)

    def inspect(span, sites, now):
        group = work.bidders[span]
        measured = np.array([j.submit_s >= WARMUP_S for j in group])
        if not measured.any():
            return
        menu = GroupMenu.forecast(group, sites, now)
        seconds, movable = contention(menu.times, menu.solo)
        bucket = delay_bin(seconds)
        n = int(measured.sum())
        mobile = sum(
            int(in_cohort) * ((movable >> i) & 1)
            for i, in_cohort in enumerate(measured)
        )
        physical.append(
            dict(
                pairing=pairing,
                group=len(physical) + 1,
                size=len(group),
                jobs=n,
                plans=len(menu.routes),
                min_worst_delay_s=seconds,
                delay_bin=bucket,
                can_trade=int(bool(movable)),
                switchable_jobs=mobile,
            )
        )
        for (model, seed), (jobs, auctions) in draws.items():
            reports = {
                policy: menu.values(jobs[span], sites, a)
                for policy, a in auctions.items()
            }
            winners = {
                p: menu.best(values, len(sites)) for p, values in reports.items()
            }
            truth = reports["both"]
            optimum = (truth - menu.cost).sum(axis=1)
            if not np.isclose(
                optimum[winners["both"]], optimum.max(), rtol=1e-12, atol=1e-10
            ):
                raise AssertionError(
                    "full-information outcome missed the true forecast optimum"
                )
            base = winners["public"]
            recipients = {
                policy: (menu.times[i] <= menu.solo) & measured
                for policy, i in winners.items()
            }
            for policy, winner in winners.items():
                count = scores[model, seed, policy, bucket, int(bool(movable))]
                gross = truth[winner, measured].sum()
                tariff = menu.cost[winner, measured].sum()
                early = recipients[policy]
                gained = early & ~recipients["public"]
                lost = ~early & recipients["public"]
                before_rates = recipients["patience"]
                count.update(
                    dict(
                        groups=1,
                        jobs=n,
                        gross=float(gross),
                        tariff=float(tariff),
                        net=float(gross - tariff),
                        gained_solo_vs_public=int(gained.sum()),
                        lost_solo_vs_public=int(lost.sum()),
                        swap_vs_public_groups=int(gained.any() and lost.any()),
                        swap_vs_patience_groups=int(
                            (early & ~before_rates).any()
                            and (~early & before_rates).any()
                        ),
                        turn_min=float(menu.times[winner, measured].sum() / 60),
                        changed_site=int(
                            (
                                menu.routes[winner, measured]
                                != menu.routes[base, measured]
                            ).sum()
                        ),
                        earlier=int(
                            (
                                menu.times[winner, measured]
                                < menu.times[base, measured]
                            ).sum()
                        ),
                        later=int(
                            (
                                menu.times[winner, measured]
                                > menu.times[base, measured]
                            ).sum()
                        ),
                    )
                )

    def replay_reference(batch, sites, now):
        (job,) = batch
        if job.job_id in groups:
            inspect(groups[job.job_id], sites, now)
        target = scheduled[job.job_id]
        if target.admitted_s != now:
            raise AssertionError("snapshot moved to a different clearing")
        return {job.job_id: next(s for s in sites if s.profile.name == target.platform)}

    repeated, local = simulate(work, replay_reference, sequential=True)
    if reference != repeated or ref_local != local:
        raise AssertionError("snapshot probes altered the reference schedule")
    if sum(r["jobs"] for r in physical) != sum(
        j.submit_s >= WARMUP_S for j in work.bidders
    ):
        raise AssertionError("snapshot measurements missed a measured job")
    results = [
        dict(
            pairing=pairing,
            rates=model,
            seed=seed,
            policy=policy,
            delay_bin=bucket,
            can_trade=can_trade,
            **counts
        )
        for (model, seed, policy, bucket, can_trade), counts in sorted(scores.items())
    ]
    return physical, results


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--traces", type=Path, default=TRACE_DIR)
    parser.add_argument("--out", type=Path, required=True)
    parser.add_argument("--seeds", type=int, nargs="+", default=[0, 1, 2, 3])
    args = parser.parse_args()
    args.out.mkdir(parents=True, exist_ok=True)
    physical, scores = [], []
    with ProcessPoolExecutor(len(PAIRINGS)) as pool:
        tasks = {
            pool.submit(snapshot_task, args.traces, p, args.seeds): p for p in PAIRINGS
        }
        for f in as_completed(tasks):
            groups, stats = f.result()
            physical.extend(groups)
            scores.extend(stats)
            print(tasks[f], len(groups), "reference groups", flush=True)
    write_table(
        args.out / "snapshot_groups.csv",
        sorted(physical, key=lambda r: (r["pairing"], r["group"])),
    )
    write_table(
        args.out / "snapshot_scores.csv",
        sorted(scores, key=lambda r: tuple(r.values())[:6]),
    )


if __name__ == "__main__":
    main()
