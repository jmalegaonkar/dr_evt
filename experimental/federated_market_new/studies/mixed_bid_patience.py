"""Replay a mixed population to measure what a monetary bid adds to patience."""

import argparse
from collections import Counter, defaultdict
from concurrent.futures import ProcessPoolExecutor, as_completed
from dataclasses import replace
from pathlib import Path
from statistics import fmean

import numpy as np

from ..platforms import LC_CORE_HOUR_TARIFFS, federation
from ..replay.five_platforms import PAIRINGS, SHARE, WARMUP_S, load_slice
from ..replay.population import (
    CUTOFF_BANDS_S,
    MEAN_RATE,
    mixed_preferences,
    population_label,
)
from ..replay.recorded import TRACE_DIR
from .cutoff_replay import (
    compare,
    describe_types,
    draw_types,
    observe,
    public_retention,
)
from .disclosure_snapshots import GroupMenu
from .five_platform_information import simulate
from .reporting import p95, write_table

POLICIES = ("public", "patience", "patience_and_bid")


def population(job, typ):
    return population_label(typ.patience_s, job.bid)


def placement_values(times, reference_hours, *, cutoffs=None, bids=None):
    """Use the public expectation for each undisclosed preference."""
    if cutoffs is None:
        retention = sum(public_retention(times, band) for band in CUTOFF_BANDS_S) / len(
            CUTOFF_BANDS_S
        )
    else:
        retention = np.maximum(0.0, 1.0 - times / cutoffs)
    rates = MEAN_RATE if bids is None else bids
    return rates * reference_hours * retention


def incompatible_pairs(times, without_bid, with_bid, measured):
    """Find an earlier/later pair whose two better finishes cannot coexist."""
    gain = times[without_bid] - times[with_bid]
    pairs = []
    for i in np.flatnonzero(measured & (gain > 0)):
        for j in np.flatnonzero(measured & (gain < 0)):
            both = (times[:, i] <= times[with_bid, i]) & (
                times[:, j] <= times[without_bid, j]
            )
            if not both.any():
                pairs.append((i, j))
    return pairs


def add_comparison(count, candidate, baseline):
    compare(count, candidate, baseline)
    count.update(
        earlier=int(candidate.turn_s < baseline.turn_s),
        later=int(candidate.turn_s > baseline.turn_s),
    )


class MixedPlacement:
    def __init__(self, policy, types, profiles):
        self.policy, self.types, self.profiles = policy, types, profiles
        self.snapshot_groups = Counter(
            groups=0,
            multi_job_groups=0,
            changed_route_groups=0,
            earlier_and_later_groups=0,
            incompatible_pair_groups=0,
        )
        self.snapshot_jobs = defaultdict(Counter)
        self.example = []
        self.example_rank = None

    def __call__(self, group, sites, now):
        menu = GroupMenu.forecast(group, sites, now)
        hours = np.array(
            [self.types[j.job_id].demand.reference_node_hours for j in group]
        )
        cutoffs = None
        if self.policy != "public":
            cutoffs = np.array([self.types[j.job_id].patience_s for j in group])
        rates = (
            np.array([j.bid for j in group])
            if self.policy == "patience_and_bid"
            else None
        )
        values = placement_values(menu.times, hours, cutoffs=cutoffs, bids=rates)
        winner = menu.best(values, len(sites))
        if self.policy == "patience" and any(j.submit_s >= WARMUP_S for j in group):
            truth = placement_values(
                menu.times,
                hours,
                cutoffs=cutoffs,
                bids=np.array([j.bid for j in group]),
            )
            with_bid = menu.best(truth, len(sites))
            net = (truth - menu.cost).sum(axis=1)
            if not np.isclose(net[with_bid], net.max(), rtol=1e-12, atol=1e-11):
                raise AssertionError("full report missed the exact forecast optimum")
            self.audit(menu, group, sites, winner, with_bid)
        return {
            j.job_id: sites[k] for j, k in zip(group, menu.routes[winner], strict=True)
        }

    def audit(self, menu, group, sites, old, new):
        measured = np.array([j.submit_s >= WARMUP_S for j in group])
        gain = menu.times[old] - menu.times[new]
        pairs = incompatible_pairs(menu.times, old, new, measured)
        earlier = measured & (gain > 0)
        later = measured & (gain < 0)
        trade = bool(earlier.any() and later.any())
        self.snapshot_groups.update(
            groups=1,
            multi_job_groups=int(measured.sum() >= 2),
            changed_route_groups=int(
                np.any(measured & (menu.routes[old] != menu.routes[new]))
            ),
            earlier_and_later_groups=int(trade),
            incompatible_pair_groups=int(bool(pairs)),
        )
        example_rows = []
        for i in np.flatnonzero(measured):
            job = group[i]
            typ = self.types[job.job_id]
            cohort = population(job, typ)
            outcomes = []
            for row in (old, new):
                site = sites[menu.routes[row, i]].profile.name
                outcomes.append(
                    observe(
                        typ,
                        site,
                        int(menu.times[row, i]),
                        float(menu.cost[row, i]),
                        self.profiles,
                    )
                )
            before, after = outcomes
            add_comparison(self.snapshot_jobs[cohort], after, before)
            if trade:
                example_rows.append(
                    dict(
                        member=i + 1,
                        population=cohort,
                        bid=job.bid,
                        cutoff_h=typ.patience_s / 3600,
                        before_site=before.site,
                        after_site=after.site,
                        before_min=before.turn_s / 60,
                        after_min=after.turn_s / 60,
                        before_bill=before.bill,
                        after_bill=after.bill,
                        in_incompatible_pair=int(any(i in pair for pair in pairs)),
                    )
                )
        if trade:
            # Prefer a genuine pair conflict, then the largest two-sided change.
            magnitude = max(
                (min(gain[i], -gain[j]) for i, j in pairs),
                default=min(gain[earlier].max(), -gain[later].min()),
            )
            rank = (bool(pairs), magnitude)
            if self.example_rank is None or rank > self.example_rank:
                self.example_rank, self.example = rank, example_rows


def replay_task(trace_dir, pairing, seed):
    profiles = federation(".", share=SHARE, execution_tariffs=LC_CORE_HOUR_TARIFFS)
    work = load_slice(trace_dir, pairing, "none", profiles=profiles)
    work, types = draw_types(work, profiles, seed, value_and_patience=mixed_preferences)
    # This experiment's monetary report is the actual rate per reference node-hour.
    jobs = [
        replace(
            j,
            bid=types[j.job_id].baseline_value
            / types[j.job_id].demand.reference_node_hours,
        )
        for j in work.bidders
    ]
    work = replace(work, bidders=jobs)
    key = dict(pairing=pairing, seed=seed)
    results = dict(
        replays=[],
        local_wait=[],
        comparisons=[],
        snapshots=[],
        examples=[],
        preference_draws=[dict(**key, **describe_types(work, types, profiles))],
    )
    measured = [j for j in jobs if j.submit_s >= WARMUP_S]
    observations = {}
    for policy in POLICIES:
        rule = MixedPlacement(policy, types, profiles)
        rows, local = simulate(work, rule, profiles=profiles)
        obs = {}
        for job, row in zip(jobs, rows, strict=True):
            if job.submit_s >= WARMUP_S:
                obs[job.job_id] = observe(
                    types[job.job_id],
                    row.platform,
                    row.finish_s - job.submit_s,
                    row.charge,
                    profiles,
                )
        observations[policy] = obs
        values = obs.values()
        results["replays"].append(
            dict(
                **key,
                policy=policy,
                jobs=len(obs),
                gross=fmean(o.gross for o in values),
                bill=fmean(o.bill for o in values),
                net=fmean(o.net for o in values),
                turn_min=fmean(o.turn_s / 60 for o in values),
                p95_turn_min=p95([o.turn_s / 60 for o in values]),
                on_time=sum(o.on_time for o in values),
                negative_net=sum(o.net < 0 for o in values),
            )
        )
        results["local_wait"].extend(
            dict(**key, policy=policy, site=k, **v) for k, v in local.items()
        )
        if policy == "patience":
            results["snapshots"].append(dict(**key, **rule.snapshot_groups))
            results["examples"].extend(dict(**key, **row) for row in rule.example)
            results["comparisons"].extend(
                dict(
                    **key,
                    phase="forecast",
                    candidate="patience_and_bid",
                    baseline="patience",
                    population=pop,
                    **v,
                )
                for pop, v in rule.snapshot_jobs.items()
            )
            if sum(v["jobs"] for v in rule.snapshot_jobs.values()) != len(measured):
                raise AssertionError("incomplete snapshot cohort")
        print(pairing, seed, policy, "finished", flush=True)

    for candidate, baseline in (
        ("patience", "public"),
        ("patience_and_bid", "patience"),
        ("patience_and_bid", "public"),
    ):
        contrasts = defaultdict(Counter)
        for j in measured:
            add_comparison(
                contrasts[population(j, types[j.job_id])],
                observations[candidate][j.job_id],
                observations[baseline][j.job_id],
            )
        results["comparisons"].extend(
            dict(
                **key,
                phase="realized",
                candidate=candidate,
                baseline=baseline,
                population=pop,
                **v,
            )
            for pop, v in contrasts.items()
        )
    return results


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--traces", type=Path, default=TRACE_DIR)
    parser.add_argument("--out", type=Path, required=True)
    parser.add_argument("--workers", type=int, default=8)
    parser.add_argument("--seeds", type=int, nargs="+", default=[0, 1, 2, 3])
    args = parser.parse_args()
    if args.workers < 1 or len(set(args.seeds)) != len(args.seeds):
        parser.error("workers must be positive and seeds distinct")
    args.out.mkdir(parents=True, exist_ok=True)
    tables = defaultdict(list)
    with ProcessPoolExecutor(args.workers) as pool:
        tasks = [
            pool.submit(replay_task, args.traces, pairing, seed)
            for seed in args.seeds
            for pairing in PAIRINGS
        ]
        for f in as_completed(tasks):
            for name, rows in f.result().items():
                tables[name].extend(rows)
    for name, rows in tables.items():
        if rows:
            write_table(
                args.out / f"{name}.csv",
                sorted(rows, key=lambda row: tuple(row.values())),
            )


if __name__ == "__main__":
    main()
