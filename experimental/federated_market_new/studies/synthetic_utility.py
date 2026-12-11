"""Stress-test the locked auction on paired, independently generated workload seeds."""

import argparse
from collections import defaultdict
from concurrent.futures import ProcessPoolExecutor
from dataclasses import asdict
from functools import partial
from itertools import product
from math import exp, isclose, sqrt
from pathlib import Path
from statistics import fmean, stdev

from scipy.stats import t

from ..completion import CompletionAuction, DECAY_RATES
from ..replay.guaranteed import simulate_guaranteed
from ..replay.scenarios import (
    MEASURE_FROM,
    patience_by_user,
    scenario_grid,
    scenario_profiles,
    scenario_workload,
)
from .reference_utility import (
    BILLING,
    COMMON_BIDS,
    EPSILON,
    OneBitAuction,
    arm,
    contrast,
    observations,
    verify_billing_control,
)
from .reporting import p95, write_table

COMPARISONS = (
    ("one_bit", "population", BILLING),
    ("individual", "one_bit", BILLING),
    ("0.75x", "individual", BILLING),
    ("1.25x", "individual", BILLING),
    ("individual", "sequential", ("posted",)),
)


class PopulationAuction(CompletionAuction):
    """Value a completion using the scenario's public type mix."""

    def __init__(self, values, short_fraction):
        super().__init__(values, {}, individual=False)
        self.probabilities = [short_fraction / 2] * 2 + [(1 - short_fraction) / 2] * 2

    def reported_value(self, job, elapsed_s):
        retention = sum(
            p * exp(-rate * elapsed_s / 3600)
            for p, rate in zip(self.probabilities, DECAY_RATES, strict=True)
        )
        return self.base_value[job.job_id] * retention


def run_case(task):
    scenario, seed = task
    profiles = scenario_profiles()
    jobs, base, background = scenario_workload(seed, scenario, profiles)
    decay = patience_by_user(seed, scenario.short_fraction)
    truth = CompletionAuction(base, decay)
    cohort = [j for j in jobs if j.submit_s >= MEASURE_FROM]
    auctions = {
        "population": PopulationAuction(base, scenario.short_fraction),
        "one_bit": OneBitAuction(base, decay),
        "individual": truth,
        "sequential": truth,
    }
    for label in ("0.75x", "1.25x"):
        reports = {key: value * COMMON_BIDS[label] for key, value in base.items()}
        auctions[label] = CompletionAuction(reports, decay)

    arms, effects, observed = [], [], {}
    for policy, auction in auctions.items():
        matching = policy != "sequential"
        mode = "window-matching" if matching else "window-sequential"
        replay = partial(
            simulate_guaranteed, jobs, background, mode, auction, profiles,
            measure_from=MEASURE_FROM,
        )
        priced = replay(stage_vcg=matching)
        if matching and seed == 0:
            verify_billing_control(priced, replay(stage_vcg=False), cohort, profiles)
        rows = observations(cohort, priced, truth, profiles, seed)
        observed[policy] = rows
        bills = BILLING if matching else ("posted",)
        for bill in bills:
            result = arm(rows, priced.local_wait, policy, bill, seed, "policy")
            premiums = [getattr(r, bill) - r.posted for r in rows]
            arms.append(
                dict(
                    **asdict(scenario),
                    **result,
                    p95_turnaround_min=p95([r.turnaround for r in rows]) / 60,
                    above_tariff=sum(diff > EPSILON for diff in premiums),
                    below_tariff=sum(diff < -EPSILON for diff in premiums),
                )
            )

    for after, before, bills in COMPARISONS:
        pairs = list(zip(observed[after], observed[before], strict=True))
        by_type = defaultdict(list)
        for r, b in pairs:
            by_type[r.half_life].append((r, b))
        for bill in bills:
            for group, members in [("all", pairs), *sorted(by_type.items())]:
                effect = contrast(members, (after, bill), (before, bill), seed, group)
                if not isclose(
                    effect["utility_delta"],
                    effect["gross_delta"] - effect["bill_delta"],
                    abs_tol=EPSILON,
                ):
                    raise ValueError("utility change differs from value less payment")
                effects.append(effect)
    return scenario, arms, effects


def seed_summary(scenario, effects):
    """Pointwise paired Student intervals across independent workload seeds."""
    groups = defaultdict(list)
    for row in effects:
        key = (row["after"], row["before"], row["half_life_min"])
        groups[key].append(row)
    for (after, before, half_life), group in groups.items():
        deltas = [r["utility_delta"] for r in group]
        n = len(deltas)
        average = fmean(deltas)
        margin = t.ppf(0.975, n - 1) * stdev(deltas) / sqrt(n)
        yield dict(
            **asdict(scenario),
            after=after,
            before=before,
            half_life_min=half_life,
            seeds=n,
            jobs_per_seed=group[0]["jobs"],
            gross_delta=fmean(r["gross_delta"] for r in group),
            bill_delta=fmean(r["bill_delta"] for r in group),
            utility_delta=average,
            utility_low=average - margin,
            utility_high=average + margin,
            positive_seeds=sum(d > EPSILON for d in deltas),
            turnaround_delta_min=fmean(r["turnaround_delta_min"] for r in group),
            switched_fraction=fmean(r["switched"] / r["jobs"] for r in group),
        )


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--seeds", type=int, default=16)
    parser.add_argument("--workers", type=int, default=4)
    parser.add_argument("--out", type=Path, required=True)
    args = parser.parse_args()
    if args.seeds < 2 or args.workers < 1:
        parser.error("use at least two workload seeds and one worker")
    cases = scenario_grid()
    arms, paired = [], defaultdict(list)
    with ProcessPoolExecutor(args.workers) as pool:
        tasks = product(cases, range(args.seeds))
        for scenario, rows, effects in pool.map(run_case, tasks):
            arms.extend(rows)
            paired[scenario].extend(effects)
            if rows[0]["seed"] == args.seeds - 1:
                print(f"Finished {scenario}", flush=True)
    args.out.mkdir(parents=True, exist_ok=True)
    write_table(args.out / "arms.csv", arms)
    summaries = [row for case in cases for row in seed_summary(case, paired[case])]
    write_table(args.out / "paired.csv", summaries)


if __name__ == "__main__":
    main()
