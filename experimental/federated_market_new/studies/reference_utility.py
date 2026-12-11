"""Measure the value of patience information and the incidence of stage-pivot bills."""

import argparse
from collections import defaultdict
from concurrent.futures import ProcessPoolExecutor, as_completed
from dataclasses import dataclass
from math import exp
from pathlib import Path
from statistics import fmean

from ..completion import CompletionAuction, DECAY_RATES, draw_patience
from ..platforms import federation
from ..replay.guaranteed import replay_guaranteed
from ..replay.recorded import DAY, TRACE_DIR, TRACE_STEMS, load_workload
from .reporting import MINUTES_BY_RATE, write_table

INFORMATION = ("population", "one_bit", "individual")
COMMON_BIDS = {"0.75x": 0.75, "1.00x": 1.0, "1.25x": 1.25}
BILLING = ("posted", "stage_vcg")
EPSILON = 1e-9


class OneBitAuction(CompletionAuction):
    """Use the two equally likely decay rates consistent with the disclosed class."""

    def __init__(self, base_value, user_decay, *, individual=True):
        super().__init__(base_value, user_decay, individual=individual)
        short, long = DECAY_RATES[:2], DECAY_RATES[2:]
        self.class_rates = {
            user: short if rate in short else long for user, rate in user_decay.items()
        }

    def reported_value(self, job, elapsed_s):
        first_rate, second_rate = self.class_rates[job.user]
        hours = elapsed_s / 3600
        retention_sum = exp(-first_rate * hours) + exp(-second_rate * hours)
        return self.base_value[job.job_id] * retention_sum / 2


def replay(jobs, base, background, info, seed, pivot):
    scale = COMMON_BIDS.get(info, 1.0)
    reported = (
        base if scale == 1 else {key: scale * value for key, value in base.items()}
    )
    return replay_guaranteed(
        jobs,
        reported,
        background,
        "window-matching",
        seed,
        0.5,
        stage_vcg=pivot,
        include_tariff=True,
        auction_factory=OneBitAuction if info == "one_bit" else CompletionAuction,
    )


@dataclass(frozen=True)
class Observation:
    account: tuple[int, str]
    half_life: float
    site: str
    turnaround: int
    gross: float
    posted: float
    stage_vcg: float


def observations(cohort, schedule, truth, profiles, seed):
    rows = []
    for job, row in zip(cohort, schedule.rows, strict=True):
        if row.job_id != job.job_id or row.submit_s != job.submit_s:
            raise ValueError("unpaired cohort")
        elapsed = row.finish_s - job.submit_s
        rows.append(
            Observation(
                (seed, job.user),
                MINUTES_BY_RATE[truth.user_decay[job.user]],
                row.platform,
                elapsed,
                truth.true_value(job, elapsed),
                profiles[row.platform].cost(job),
                row.charge,
            )
        )
    return rows


def account_mean(rows, values):
    groups = defaultdict(list)
    for row, value in zip(rows, values, strict=True):
        groups[row.account].append(value)
    return fmean(fmean(group) for group in groups.values())


def arm(rows, waits, info, bill, seed, dimension):
    bills = [getattr(r, bill) for r in rows]
    utilities = [r.gross - p for r, p in zip(rows, bills, strict=True)]
    return dict(
        seed=seed,
        **{dimension: info},
        billing=bill,
        jobs=len(rows),
        account_draws=len({r.account for r in rows}),
        gross=fmean(r.gross for r in rows),
        bill=fmean(bills),
        utility=fmean(utilities),
        equal_account_utility=account_mean(rows, utilities),
        negative_utility=sum(u < -EPSILON for u in utilities),
        negative_bills=sum(p < -EPSILON for p in bills),
        turnaround_min=fmean(r.turnaround for r in rows) / 60,
        local_jobs=len(waits),
        local_wait_min=fmean(waits) / 60,
    )


def contrast(pairs, after, before, seed, group):
    rows, base_rows = zip(*pairs)
    bill_change = [getattr(r, after[1]) - getattr(b, before[1]) for r, b in pairs]
    gross_change = [r.gross - b.gross for r, b in pairs]
    delta = [v - p for v, p in zip(gross_change, bill_change, strict=True)]
    negative_before = [b.gross - getattr(b, before[1]) < -EPSILON for b in base_rows]
    negative_after = [r.gross - getattr(r, after[1]) < -EPSILON for r in rows]
    return dict(
        seed=seed,
        after="/".join(after),
        before="/".join(before),
        half_life_min=group,
        jobs=len(rows),
        switched=sum(r.site != b.site for r, b in pairs),
        gained=sum(d > EPSILON for d in delta),
        lost=sum(d < -EPSILON for d in delta),
        became_negative=sum(
            n and not o for n, o in zip(negative_after, negative_before)
        ),
        became_nonnegative=sum(
            o and not n for n, o in zip(negative_after, negative_before)
        ),
        gross_delta=fmean(gross_change),
        bill_delta=fmean(bill_change),
        utility_delta=fmean(delta),
        equal_account_delta=account_mean(rows, delta),
        turnaround_delta_min=fmean(r.turnaround - b.turnaround for r, b in pairs) / 60,
    )


def summarize(seed, by_info, waits, arms, paired, contrasts, dimension):
    for info in by_info:
        for bill in BILLING:
            arms.append(arm(by_info[info], waits[info], info, bill, seed, dimension))
    comparisons = [
        ((info, bill), (baseline, bill))
        for info, baseline in contrasts
        for bill in BILLING
    ]
    comparisons.extend(((info, "stage_vcg"), (info, "posted")) for info in by_info)
    for after, before in comparisons:
        pairs = list(zip(by_info[after[0]], by_info[before[0]], strict=True))
        paired.append(contrast(pairs, after, before, seed, "all"))
        if seed == "pooled":
            by_patience = defaultdict(list)
            for r, b in pairs:
                by_patience[r.half_life].append((r, b))
            for h, group in sorted(by_patience.items()):
                paired.append(contrast(group, after, before, seed, h))


def verify_billing_control(priced, posted, cohort, profiles):
    if priced.local_wait != posted.local_wait:
        raise ValueError("billing changed local waits")
    for a, b, j in zip(priced.rows, posted.rows, cohort, strict=True):
        if (a.job_id, a.platform, a.admitted_s, a.start_s, a.finish_s) != (
            b.job_id,
            b.platform,
            b.admitted_s,
            b.start_s,
            b.finish_s,
        ) or b.charge != profiles[a.platform].cost(j):
            raise ValueError("billing changed the physical schedule or tariff")


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--seeds", type=int, default=8)
    parser.add_argument("--workers", type=int, default=4)
    parser.add_argument("--trace-dir", type=Path, default=TRACE_DIR)
    parser.add_argument("--out", type=Path, required=True)
    parser.add_argument(
        "--common-bids",
        action="store_true",
        help="scale all monetary reports, keeping individual patience truthful",
    )
    args = parser.parse_args()
    if min(args.seeds, args.workers) < 1:
        parser.error("seeds and workers must be positive")
    jobs, base, background = load_workload(args.trace_dir)
    cohort = [j for j in jobs if j.submit_s >= DAY]
    profiles = federation(".", names=TRACE_STEMS, share=0.5)
    if args.common_bids:
        policies = tuple(COMMON_BIDS)
        contrasts = [("0.75x", "1.00x"), ("1.25x", "1.00x")]
        dimension = "report_multiplier"
    else:
        policies = INFORMATION
        contrasts = [
            ("one_bit", "population"),
            ("individual", "one_bit"),
            ("individual", "population"),
        ]
        dimension = "information"
    # The blind arm has one schedule. Score it with each paired draw of true patience.
    tasks = [
        (p, s, True) for s in range(args.seeds) for p in policies if p != "population"
    ]
    if "population" in policies:
        tasks.insert(0, ("population", None, True))
    tasks.extend((p, None if p == "population" else 0, False) for p in policies)
    schedules = {}
    with ProcessPoolExecutor(args.workers) as pool:
        pending = {pool.submit(replay, jobs, base, background, *t): t for t in tasks}
        for future in as_completed(pending):
            key = pending[future]
            schedules[key] = future.result()
            print(f"{len(schedules)}/{len(tasks)} finished {key}", flush=True)
    for info in policies:
        seed = None if info == "population" else 0
        verify_billing_control(
            schedules[info, seed, True], schedules[info, seed, False], cohort, profiles
        )

    pooled, pooled_waits = defaultdict(list), defaultdict(list)
    arms, paired = [], []
    for seed in range(args.seeds):
        truth = CompletionAuction(base, draw_patience((j.user for j in cohort), seed))
        by_info, waits = {}, {}
        for info in policies:
            sched = schedules[info, None if info == "population" else seed, True]
            by_info[info] = observations(cohort, sched, truth, profiles, seed)
            waits[info] = sched.local_wait
            pooled[info].extend(by_info[info])
            pooled_waits[info].extend(waits[info])
        summarize(seed, by_info, waits, arms, paired, contrasts, dimension)
    summarize("pooled", pooled, pooled_waits, arms, paired, contrasts, dimension)
    args.out.mkdir(parents=True, exist_ok=True)
    write_table(args.out / "arms.csv", arms)
    write_table(args.out / "paired.csv", paired)


if __name__ == "__main__":
    main()
