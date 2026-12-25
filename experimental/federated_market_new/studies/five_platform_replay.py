"""Compare reported per-platform rates on two five-site streams of queue admissions."""

import argparse
from collections import Counter
from concurrent.futures import ProcessPoolExecutor, as_completed
from dataclasses import dataclass
from hashlib import sha256
from math import ceil, isfinite
from operator import itemgetter
from pathlib import Path
from statistics import fmean
from time import perf_counter

from ..bids import Decision
from ..completion import RateCompletionAuction, draw_patience
from ..group_vcg import GroupVcg
from ..market import CLEARING_SECONDS, run
from ..platforms import execution_seconds, federation
from ..queues.snapshot import KnownDurationSite
from ..replay.five_platforms import DURATION_S, PAIRINGS, SHARE, WARMUP_S, load_slice
from ..replay.recorded import TRACE_DIR
from .forecast_objective import choose_arrival
from .reporting import p95, write_table


@dataclass(frozen=True)
class Arm:
    rule: str
    prefix: int = 32
    pricing: str = "posted"
    objective: str = "tariff-adjusted"
    group_size: int | None = None
    orders: str | None = None
    delay_price: float = 0.0

    @property
    def dispatch(self):
        return {
            "source": "arrival",
            "fastest": "window-sequential",
            "greedy": "window-sequential",
            "repeated": "window-matching",
            "exact-fifo": "window-joint",
            "exact-order": "window-joint",
        }[self.rule]


ARMS = (
    Arm("source", objective="recorded"),
    Arm("fastest", objective="turnaround"),
    Arm("greedy"),
    *(
        Arm("repeated", 32, price, obj)
        for obj in ("tariff-adjusted", "gross")
        for price in ("posted", "pass-pivot")
    ),
    Arm("greedy", 3),
    Arm("repeated", 3),
    Arm("repeated", 3, "pass-pivot"),
    Arm("exact-fifo", 3),
    Arm("exact-fifo", 3, "window-vcg"),
)

GROUPED_ARMS = (
    Arm("repeated", group_size=3),
    Arm("repeated", pricing="pass-pivot", group_size=3),
    Arm("exact-fifo", group_size=3),
    Arm("exact-fifo", pricing="group-vcg", group_size=3),
)

# Exact group VCG over destinations and entry orders (group_vcg.py). The FIFO
# arms must reproduce the exact-fifo schedule of the same group size; main()
# checks this through the schedule digest.
ORDER_ARMS = (
    Arm("fastest", objective="turnaround"),
    Arm("exact-fifo", group_size=3),
    Arm("exact-fifo", group_size=4),
    *(
        Arm("exact-order", pricing=price, group_size=size, orders=orders)
        for size in (3, 4)
        for orders in ("fifo", "free")
        for price in ("posted", "group-vcg")
    ),
    *(
        Arm("exact-order", pricing="group-vcg", group_size=3, orders="free",
            delay_price=price)
        for price in (0.01, 0.1, 1.0, 8.0)
    ),
    Arm("exact-order", pricing="group-vcg", group_size=3, orders="fifo", delay_price=1.0),
)


def play(workload, pairing, seed, rate_model, arm):
    profiles = federation(".", share=SHARE)
    sites = [KnownDurationSite(p, workload.local[k]) for k, p in profiles.items()]
    by_name = {s.profile.name: s for s in sites}
    bidders = workload.bidders
    decay = draw_patience((j.user for j in bidders), seed)
    joint_pivots = arm.pricing in ("window-vcg", "group-vcg")
    auction = RateCompletionAuction(decay, record_pivots=joint_pivots)
    mechanism = None
    if arm.rule == "exact-order":
        mechanism = GroupVcg(auction, orders=arm.orders, delay_price=arm.delay_price)
    ticks = Counter()
    calls = Counter()
    elapsed_by_tick = Counter()
    start_time = perf_counter()

    def choose(batch, sites, now):
        start = perf_counter()
        if arm.rule == "source":
            decision = {j.job_id: by_name[j.source] for j in batch}
        elif arm.rule == "fastest":
            decision = choose_arrival(
                batch,
                sites,
                now,
                forecast="native",
                objective="turnaround",
                auction=None,
            )
        elif arm.rule in ("greedy", "repeated"):
            decision = auction.match(
                batch,
                sites,
                now,
                guaranteed=True,
                stage_vcg=arm.pricing == "pass-pivot",
                include_tariff=arm.objective == "tariff-adjusted",
            )
        elif arm.rule == "exact-order":
            decision = mechanism(batch, sites, now)
            if arm.pricing == "posted":
                jobs = {j.job_id: j for j in batch}
                decision = [
                    Decision(
                        d.job_id, d.platform, by_name[d.platform].profile.cost(jobs[d.job_id])
                    )
                    for d in decision
                ]
        else:
            chosen = auction.joint(batch, sites, now, guaranteed=True)
            if auction.approximate_clearings:
                raise RuntimeError(
                    "whole-window VCG requires exact allocations and repricing"
                )
            decision = chosen
            if joint_pivots:
                decision = [
                    Decision(
                        j.job_id,
                        chosen[j.job_id].profile.name,
                        chosen[j.job_id].profile.cost(j)
                        + auction.premiums.pop(j.job_id),
                    )
                    for j in batch
                ]
        if now >= WARMUP_S:
            ticks[now] += len(decision)
            calls[now] += 1
            elapsed_by_tick[now] += perf_counter() - start
        return decision

    cutoff = DURATION_S + (1 + ceil(len(bidders) / arm.prefix)) * CLEARING_SECONDS
    rows = run(
        bidders,
        sites,
        until_s=cutoff,
        prefix=arm.prefix,
        dispatch=arm.dispatch,
        choose=choose,
        group_size=arm.group_size,
    )
    local_jobs = {j.job_id: j for jobs in workload.local.values() for j in jobs}
    expected = Counter(j.job_id for j in bidders)
    expected.update(local_jobs.keys())
    actual = Counter(j.job_id for site in sites for j, _, _ in site.admissions)
    if actual != expected or any(count != 1 for count in actual.values()):
        raise AssertionError(
            "each enrolled and local job must be admitted exactly once"
        )

    # Independent posted and pivot runs must agree on every physical outcome,
    # including warm-up and local work. Only the digest crosses process boundaries.
    digest = sha256()

    def verify(job, row):
        p = profiles[row.platform]
        if not (
            p.fits(job)
            and job.job_id == row.job_id
            and row.submit_s == job.submit_s
            and job.submit_s <= row.admitted_s <= row.start_s
            and row.finish_s - row.start_s == execution_seconds(job, p)
            and isfinite(row.charge)
        ):
            raise AssertionError("invalid admission, native execution, or bill")
        digest.update(
            repr(
                (row.job_id, row.platform, row.admitted_s, row.start_s, row.finish_s)
            ).encode()
        )

    local_waits = []
    for site in sites:
        for row in site.background_outcomes:
            job = local_jobs[row.job_id]
            verify(job, row)
            if row.platform != job.source or row.admitted_s != job.submit_s:
                raise AssertionError("a local job moved or its admission was delayed")
            if job.submit_s >= WARMUP_S:
                local_waits.append((row.start_s - row.submit_s) / 60)

    gross, charges, costs, turn, federation_wait = [], [], [], [], []
    routes = Counter()
    for job, row in zip(bidders, rows, strict=True):
        verify(job, row)
        p = profiles[row.platform]
        if job.price(p.name) is None or (
            arm.pricing == "posted" and row.charge != p.cost(job)
        ):
            raise AssertionError("ineligible destination or incorrect posted bill")
        if job.submit_s < WARMUP_S:
            continue
        elapsed = row.finish_s - row.submit_s
        gross.append(auction.value_on_site(job, p, elapsed))
        charges.append(row.charge)
        costs.append(p.cost(job))
        turn.append(elapsed / 60)
        federation_wait.append((row.admitted_s - row.submit_s) / 60)
        routes[job.source, row.platform] += 1

    n = len(gross)
    key = dict(
        pairing=pairing,
        seed=seed,
        rates=rate_model,
        rule=arm.rule,
        objective=arm.objective,
        pricing=arm.pricing,
        prefix=arm.prefix,
    )
    if arm.group_size is not None:
        key["group_size"] = arm.group_size
    if arm.orders is not None:
        key["orders"] = arm.orders
        key["delay_price"] = arm.delay_price
    data = dict(
        **key,
        jobs=n,
        local_jobs=len(local_waits),
        gross=fmean(gross),
        bill=fmean(charges),
        surplus=fmean(v - b for v, b in zip(gross, charges)),
        value_less_tariff=fmean(v - c for v, c in zip(gross, costs)),
        mean_turn_min=fmean(turn),
        p95_turn_min=p95(turn),
        local_wait_min=fmean(local_waits),
        federation_wait_min=fmean(federation_wait),
        switched_source_pct=100 * sum(x for (a, b), x in routes.items() if a != b) / n,
        negative_surplus_pct=100 * sum(v < b for v, b in zip(gross, charges)) / n,
        above_tariff_pct=100 * sum(b > c + 1e-8 for b, c in zip(charges, costs)) / n,
        below_tariff_pct=100 * sum(b < c - 1e-8 for b, c in zip(charges, costs)) / n,
        ticks=len(ticks),
        multi_job_ticks=sum(size > 1 for size in ticks.values()),
        max_tick_size=max(ticks.values()),
        decisions=sum(calls.values()),
        p95_clear_ms=1000 * p95(elapsed_by_tick.values()),
        run_seconds=perf_counter() - start_time,
    )
    if mechanism is not None:
        # Counts cover every clearing, warm-up included.
        for name in (
            "groups",
            "winners",
            "reordered",
            "negative_externality",
            "floored",
            "forecasts",
            "plans",
        ):
            data[name] = mechanism.stats[name]
    flows = [
        dict(**key, source=a, destination=b, count=routes[a, b])
        for a in profiles
        for b in profiles
    ]
    return data, flows, digest.digest()


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--traces", type=Path, default=TRACE_DIR)
    parser.add_argument("--out", type=Path, required=True)
    parser.add_argument("--seeds", type=int, nargs="+", default=[0])
    parser.add_argument(
        "--pairings", choices=list(PAIRINGS), nargs="+", default=list(PAIRINGS)
    )
    parser.add_argument(
        "--rates", choices=["native", "speed-normalized"], default="native"
    )
    parser.add_argument("--workers", type=int, default=3)
    arm_sets = parser.add_mutually_exclusive_group()
    arm_sets.add_argument(
        "--grouped",
        action="store_true",
        help="Clear the 32-job prefix in FIFO groups of three.",
    )
    arm_sets.add_argument(
        "--orders",
        action="store_true",
        help="Exact group VCG over destinations and entry orders, groups of 3 and 4.",
    )
    args = parser.parse_args()
    args.out.mkdir(parents=True, exist_ok=True)
    workloads = {p: load_slice(args.traces, p, args.rates) for p in args.pairings}
    write_table(
        args.out / "workloads.csv", [r for w in workloads.values() for r in w.manifest]
    )
    arms = ORDER_ARMS if args.orders else GROUPED_ARMS if args.grouped else ARMS
    data, flows, schedules = [], [], {}
    with ProcessPoolExecutor(max_workers=args.workers) as pool:
        futures = [
            pool.submit(play, w, p, seed, args.rates, arm)
            for seed in args.seeds
            for p, w in workloads.items()
            for arm in arms
        ]
        for future in as_completed(futures):
            row, routes, digest = future.result()
            key = schedule_key(row)
            if schedules.setdefault(key, digest) != digest:
                raise AssertionError(f"posted and pivot schedules differ for {key}")
            data.append(row)
            flows.extend(routes)
            print(*key, row["pricing"], f'{row["run_seconds"]:.1f}s', flush=True)
    columns = ("pairing", "seed", "rates", "rule", "objective", "pricing", "prefix")
    write_table(
        args.out / "mechanisms.csv", sorted(pad(data), key=itemgetter(*columns))
    )
    write_table(
        args.out / "routes.csv",
        sorted(pad(flows), key=itemgetter(*columns, "source", "destination")),
    )


def schedule_key(row):
    """Rows with equal keys must produce the same physical schedule."""
    rule, orders = row["rule"], row.get("orders")
    delay_price = row.get("delay_price", 0.0)
    if rule == "exact-order" and orders == "fifo" and not delay_price:
        # Same plans and tie-breaking as completion.joint.
        rule, orders = "exact-fifo", None
    return (
        row["pairing"],
        row["seed"],
        rule,
        row["objective"],
        row["prefix"],
        row.get("group_size"),
        orders,
        delay_price,
    )


def pad(rows):
    """Give every row the columns of the widest row, blank where an arm has none."""
    fields = list(max(rows, key=len))
    if any(set(row) - set(fields) for row in rows):
        raise AssertionError("arms report incompatible columns")
    return [{name: row.get(name, "") for name in fields} for row in rows]


if __name__ == "__main__":
    main()
