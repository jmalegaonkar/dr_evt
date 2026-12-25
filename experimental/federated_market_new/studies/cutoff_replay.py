"""Measure the routing value of a linear completion-value cutoff on five queues."""

import argparse
from collections import Counter, defaultdict
from concurrent.futures import ProcessPoolExecutor, as_completed
from dataclasses import dataclass, replace
from pathlib import Path
from statistics import fmean

import numpy as np

from ..platforms import LC_CORE_HOUR_TARIFFS, federation
from ..replay.five_platforms import PAIRINGS, SHARE, WARMUP_S, load_slice
from ..replay.population import CUTOFF_RANGE_S, RATE_RANGE, sample_recorded_types
from ..replay.recorded import TRACE_DIR
from .disclosure_snapshots import GroupMenu
from .five_platform_information import fastest, simulate
from .reporting import p95, write_table

POLICIES = ("public", "slope", "full", "fastest")


def draw_types(work, profiles, seed, *, value_and_patience=None):
    types = sample_recorded_types(
        work.bidders, seed, value_and_patience=value_and_patience
    )
    jobs = []
    for job in work.bidders:
        typ = types[job.job_id]
        requires = frozenset({"gpu"} if typ.requires_gpu else {"cpu"})
        # Finite scalar is only the native admission API's eligibility marker.
        # Each score below reads its authorized inputs directly from the type.
        job = replace(job, requires=requires, bid=0.0)
        if not any(p.fits(job) for p in profiles.values()):
            raise ValueError(f"{job.job_id}: no compatible platform")
        jobs.append(job)
    return replace(work, bidders=jobs), types


def describe_types(work, types, profiles):
    """Count jobs whose instant value cannot cover even their cheapest bill."""
    counts = Counter(jobs=0, gpu_jobs=0, below_cheapest_bill=0)
    for job in work.bidders:
        if job.submit_s < WARMUP_S:
            continue
        typ = types[job.job_id]
        cheapest = min(p.cost(job) for p in profiles.values() if p.fits(job))
        counts.update(
            jobs=1,
            gpu_jobs=int(typ.requires_gpu),
            below_cheapest_bill=int(typ.baseline_value < cheapest),
        )
    return counts


def public_retention(times, bounds=CUTOFF_RANGE_S):
    """Integrate max(0, 1 - time/cutoff) under the uniform cutoff prior."""
    low, high = bounds
    q = np.clip(times, low, high)
    return (high - q - times * np.log(high / q)) / (high - low)


def forecast_values(times, types, policy):
    if policy == "public":
        mean_rate = fmean(RATE_RANGE)
        base = np.array([mean_rate * t.demand.reference_node_hours for t in types])
        return base * public_retention(times)
    base = np.array([t.baseline_value for t in types])
    cutoff = np.array([t.patience_s for t in types])
    # With guaranteed admission the omitted intercept is constant across routes.
    if policy == "slope":
        return -(base / cutoff) * times
    if policy == "full":
        return np.maximum(0, base * (1 - times / cutoff))
    raise ValueError(f"unknown information policy {policy}")


@dataclass(frozen=True)
class Observation:
    site: str
    turn_s: float
    gross: float
    bill: float
    on_time: bool

    @property
    def net(self):
        return self.gross - self.bill


def observe(typ, site, turnaround, bill, profiles):
    has_gpu = "gpu" in profiles[site].hardware
    if not typ.hardware_compatible(has_gpu=has_gpu):
        raise AssertionError("incompatible hardware")
    return Observation(
        site,
        turnaround,
        typ.completion_value(turnaround, has_gpu=has_gpu),
        bill,
        turnaround < typ.patience_s,
    )


def compare(count, candidate, baseline):
    count.update(
        jobs=1,
        rescued=int(candidate.on_time and not baseline.on_time),
        lost=int(baseline.on_time and not candidate.on_time),
        switched_site=int(candidate.site != baseline.site),
        gross_delta=candidate.gross - baseline.gross,
        bill_delta=candidate.bill - baseline.bill,
        net_delta=candidate.net - baseline.net,
        turn_delta_min=(candidate.turn_s - baseline.turn_s) / 60,
    )


class GroupPlacement:
    """Enumerate FIFO destinations on the live queues and audit the public arm."""

    def __init__(self, policy, types, profiles):
        self.policy = policy
        self.types = types
        self.profiles = profiles
        self.cohorts = {}
        self.comparisons = defaultdict(Counter)
        self.checks = Counter(groups=0, all_before_groups=0, tied_choices=0)

    def __call__(self, group, sites, now):
        menu = GroupMenu.forecast(group, sites, now)
        types = [self.types[j.job_id] for j in group]
        values = forecast_values(menu.times, types, self.policy)
        winner = menu.best(values, len(sites))
        if self.policy == "public" and any(j.submit_s >= WARMUP_S for j in group):
            self.audit(group, sites, menu, types, winner)
        return {
            j.job_id: sites[k] for j, k in zip(group, menu.routes[winner], strict=True)
        }

    def audit(self, group, sites, menu, types, public):
        cutoff = np.array([t.patience_s for t in types])
        before = menu.times < cutoff
        full_values = forecast_values(menu.times, types, "full")
        slope_values = forecast_values(menu.times, types, "slope")
        full = menu.best(full_values, len(sites))
        slope = menu.best(slope_values, len(sites))
        full_scores = (full_values - menu.cost).sum(axis=1)
        if not np.isclose(full_scores[full], full_scores.max(), atol=1e-11, rtol=1e-12):
            raise AssertionError("full placement missed the true forecast optimum")
        self.checks["groups"] += 1
        if before.all():
            intercept = sum(t.baseline_value for t in types)
            slope_scores = (slope_values - menu.cost).sum(axis=1)
            if not np.allclose(
                full_scores, slope_scores + intercept, atol=1e-11, rtol=1e-12
            ):
                raise AssertionError("pre-cutoff objective identity failed")
            if not np.isclose(
                full_scores[slope], full_scores[full], atol=1e-11, rtol=1e-12
            ):
                raise AssertionError("slope missed the pre-cutoff optimum")
            self.checks["all_before_groups"] += 1
            self.checks["tied_choices"] += int(slope != full)
        for i, job in enumerate(group):
            if job.submit_s < WARMUP_S:
                continue
            cohort = (
                "all"
                if before[:, i].all()
                else "some" if before[:, i].any() else "none"
            )
            self.cohorts[job.job_id] = cohort

            def outcome(row):
                site = sites[menu.routes[row, i]].profile.name
                return observe(
                    types[i], site, menu.times[row, i], menu.cost[row, i], self.profiles
                )

            candidate = outcome(full)
            for policy, row in (("public", public), ("slope", slope)):
                compare(self.comparisons[policy, cohort], candidate, outcome(row))


def replay_task(trace_dir, pairing, seed):
    profiles = federation(".", share=SHARE, execution_tariffs=LC_CORE_HOUR_TARIFFS)
    work = load_slice(trace_dir, pairing, "none", profiles=profiles)
    work, types = draw_types(work, profiles, seed)
    results, local, comparisons = [], [], []
    outcomes = {}
    key = dict(pairing=pairing, seed=seed)
    for policy in POLICIES:
        choose = (
            fastest if policy == "fastest" else GroupPlacement(policy, types, profiles)
        )
        rows, site_stats = simulate(
            work, choose, sequential=policy == "fastest", profiles=profiles
        )
        if policy == "public":
            reference = choose
        measured = {}
        for job, r in zip(work.bidders, rows, strict=True):
            if job.submit_s < WARMUP_S:
                continue
            # Verify the bill independently from the quote implementation, using
            # observed native start/finish times and the destination tariff.
            tariff = LC_CORE_HOUR_TARIFFS[r.platform]
            core_hours = (
                (r.finish_s - r.start_s) * job.num_nodes * tariff.cores_per_node / 3600
            )
            if not np.isclose(
                r.charge, tariff.per_core_hour * core_hours, atol=1e-12, rtol=1e-12
            ):
                raise AssertionError("realized core-hour bill mismatch")
            measured[job.job_id] = observe(
                types[job.job_id],
                r.platform,
                r.finish_s - job.submit_s,
                r.charge,
                profiles,
            )
        if measured.keys() != reference.cohorts.keys():
            raise AssertionError("measured cohorts differ across policies")
        outcomes[policy] = measured
        obs = measured.values()
        results.append(
            dict(
                **key,
                policy=policy,
                jobs=len(obs),
                gross=fmean(o.gross for o in obs),
                bill=fmean(o.bill for o in obs),
                net=fmean(o.net for o in obs),
                negative_net_jobs=sum(o.net < 0 for o in obs),
                turn_min=fmean(o.turn_s / 60 for o in obs),
                p95_turn_min=p95([o.turn_s / 60 for o in obs]),
                on_time=sum(o.on_time for o in obs),
            )
        )
        local.extend(
            dict(**key, policy=policy, site=s, **stats)
            for s, stats in site_stats.items()
        )
        print(pairing, seed, policy, "finished", flush=True)

    realized = defaultdict(Counter)
    for jid, cohort in reference.cohorts.items():
        for baseline in ("public", "slope", "fastest"):
            compare(
                realized[baseline, cohort],
                outcomes["full"][jid],
                outcomes[baseline][jid],
            )
    for phase, contrasts in (
        ("forecast", reference.comparisons),
        ("realized", realized),
    ):
        for (baseline, cohort), count in sorted(contrasts.items()):
            comparisons.append(
                dict(**key, phase=phase, baseline=baseline, cohort=cohort, **count)
            )
    return (
        results,
        local,
        comparisons,
        [dict(**key, **reference.checks)],
        [dict(**key, **describe_types(work, types, profiles))],
    )


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--traces", type=Path, default=TRACE_DIR)
    parser.add_argument("--out", type=Path, required=True)
    parser.add_argument("--workers", type=int, default=4)
    parser.add_argument("--seeds", type=int, nargs="+", default=[0, 1, 2, 3])
    args = parser.parse_args()
    if args.workers < 1 or len(set(args.seeds)) != len(args.seeds):
        parser.error("workers must be positive and seeds distinct")
    args.out.mkdir(parents=True, exist_ok=True)
    tables = {
        k: []
        for k in (
            "replays",
            "local_wait",
            "cutoff_comparisons",
            "optimum_checks",
            "preference_draws",
        )
    }
    with ProcessPoolExecutor(args.workers) as pool:
        tasks = [
            pool.submit(replay_task, args.traces, p, s)
            for p in PAIRINGS
            for s in args.seeds
        ]
        for f in as_completed(tasks):
            for table, rows in zip(tables.values(), f.result(), strict=True):
                table.extend(rows)
    for name, rows in tables.items():
        write_table(
            args.out / f"{name}.csv", sorted(rows, key=lambda r: tuple(r.values())[:5])
        )


if __name__ == "__main__":
    main()
