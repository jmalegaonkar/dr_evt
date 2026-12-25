"""Do urgency bids beat a bid-blind price for the delay a placement causes?

Every job reports one number, credits per node-hour of delay. The dispatchers
share arrivals, 30-second windows, native queues, forecasts and compute costs.
They differ in whose urgency they use and in whether a placement pays for the
delay it causes others. See docs/2026-12-24_delay_price.md.
"""

import argparse
from collections import Counter, defaultdict
from concurrent.futures import ProcessPoolExecutor, as_completed
from dataclasses import dataclass
from functools import lru_cache
from hashlib import sha256
from math import ceil
from pathlib import Path
from statistics import fmean
from time import perf_counter

from ..delay_price import DelayCost, LaterArrivals, draw_urgency
from ..group_vcg import GroupVcg
from ..market import CLEARING_SECONDS, run
from ..platforms import LC_CORE_HOUR_TARIFFS, execution_seconds, federation
from ..queues.snapshot import KnownDurationSite, LimitForecastSite
from ..replay.five_platforms import (
    DURATION_S,
    EXTRA_PAIRINGS,
    PAIRINGS,
    SHARE,
    WARMUP_S,
    load_slice,
)
from ..replay.recorded import TRACE_DIR
from ..simulated_delay import PostedDelayPrice, SimulatedArrivals
from .forecast_objective import choose_arrival
from .reporting import p95, write_table

PREFIX = 32
STREAMS = (*PAIRINGS, *EXTRA_PAIRINGS)
# Mean urgency. At 0.70 an hour's delay to a node costs about what an hour of
# compute costs on the two large machines (0.76 on Tuolumne, 0.64 on Dane).
MEAN_URGENCY = 0.70
FORECASTS = {"durations": KnownDurationSite, "limits": LimitForecastSite}


@dataclass(frozen=True)
class Arm:
    name: str
    bids: bool = False
    # none; queued; full (queued plus the formula for later arrivals); history or
    # foresight (queued plus later arrivals simulated from other days or this one)
    price: str = "none"
    group_size: int = 1


ARMS = {
    arm.name: arm
    for arm in (
        Arm("fastest"),
        Arm("average-free"),
        Arm("average-queued", price="queued"),
        Arm("average-priced", price="full"),
        Arm("bids-free", bids=True),
        Arm("bids-queued", bids=True, price="queued"),
        Arm("bids-priced", bids=True, price="full"),
        Arm("bids-priced-vcg", bids=True, price="full", group_size=3),
        Arm("average-history", price="history"),
        Arm("bids-history", bids=True, price="history"),
        Arm("average-foresight", price="foresight"),
        Arm("bids-foresight", bids=True, price="foresight"),
    )
}


# Streams that share trace hours at some machine; neither is history for the other.
OVERLAP = {"B": "F", "F": "B"}
# Each stream's admissions by machine under average-free, set in every worker.
ADMISSIONS = {}


@lru_cache(maxsize=2)
def workload(stream):
    return load_slice(TRACE_DIR, stream, "none")


def admissions(stream):
    """Return each machine's (job, admitted_s) list with no delay price."""
    mean = MEAN_URGENCY
    urgency = draw_urgency(workload(stream).bidders, 0, 0, mean)
    sites = simulate(stream, ARMS["average-free"], urgency, mean)[1]
    return {site.profile.name: [(j, t) for j, t, _ in site.admissions] for site in sites}


def later_delay(stream, price):
    """Build the estimate of delay to later arrivals that a price uses, if any."""
    if price == "full":
        return LaterArrivals()
    if price not in ("history", "foresight"):
        return None
    if price == "foresight":
        days = [stream]
    else:
        days = [s for s in sorted(ADMISSIONS) if s not in (stream, OVERLAP.get(stream))]
    machines = {name for s in days for name in ADMISSIONS[s]}
    return SimulatedArrivals(
        {name: [ADMISSIONS[s].get(name, []) for s in days] for name in machines},
        until_s=DURATION_S,
        foresight=price == "foresight",
    )


def make_mechanism(stream, arm, urgency, mean):
    """Build the delay-priced mechanism an arm uses, or None for earliest finish."""
    if arm.name == "fastest":
        return None
    if arm.price in ("history", "foresight"):
        return PostedDelayPrice(
            DelayCost(urgency), delay_price=mean, later=later_delay(stream, arm.price)
        )
    return GroupVcg(
        DelayCost(urgency),
        orders="free",
        delay_price=0.0 if arm.price == "none" else mean,
        later=later_delay(stream, arm.price),
        clamp_delay=True,
    )


def simulate(stream, arm, urgency, mean, forecast="durations", record=None):
    """Replay one stream under one dispatcher and return its outcomes."""
    load = workload(stream)
    profiles = federation(".", share=SHARE, execution_tariffs=LC_CORE_HOUR_TARIFFS)
    sites = [FORECASTS[forecast](p, load.local[k]) for k, p in profiles.items()]
    mechanism = make_mechanism(stream, arm, urgency, mean)
    elapsed = Counter()

    def choose(batch, sites, now):
        start = perf_counter()
        if mechanism is None:
            decision = choose_arrival(
                batch, sites, now, forecast="native", objective="turnaround"
            )
        else:
            clearing = mechanism.clear(batch, sites, now)
            decision = clearing.decisions
            if record is not None:
                (winner,) = decision
                record[winner.job_id] = clearing.delay[winner.platform]
        elapsed[now] += perf_counter() - start
        return decision

    rows = run(
        load.bidders,
        sites,
        until_s=DURATION_S + (1 + ceil(len(load.bidders) / PREFIX)) * CLEARING_SECONDS,
        prefix=PREFIX,
        dispatch="window-joint",
        choose=choose,
        group_size=arm.group_size,
    )
    admitted = Counter(j.job_id for site in sites for j, _, _ in site.admissions)
    expected = Counter(j.job_id for j in load.bidders)
    expected.update(j.job_id for jobs in load.local.values() for j in jobs)
    if admitted != expected:
        raise AssertionError("each enrolled and local job must enter one queue once")
    digest = sha256(
        repr([(r.job_id, r.platform, r.admitted_s, r.start_s, r.finish_s) for r in rows]).encode()
    ).hexdigest()
    for job, row in zip(load.bidders, rows, strict=True):
        profile = profiles[row.platform]
        if (
            row.start_s < row.admitted_s
            or row.finish_s - row.start_s != execution_seconds(job, profile)
            or row.charge < profile.cost(job) - 1e-6
        ):
            raise AssertionError(f"{job.job_id}: invalid execution or a bill below cost")
    return rows, sites, profiles, mechanism, digest, elapsed


def evaluate(stream, rows, sites, profiles, urgency, mean):
    """Score one schedule. Credits are per measured enrolled job."""
    load = workload(stream)
    n = 0
    compute = enrolled_delay = premium = 0.0
    turnaround, by_width, routes = [], defaultdict(list), Counter()
    for job, row in zip(load.bidders, rows, strict=True):
        if job.submit_s < WARMUP_S:
            continue
        n += 1
        cost = profiles[row.platform].cost(job)
        hours = (row.finish_s - job.submit_s) / 3600
        compute += cost
        premium += row.charge - cost
        enrolled_delay += urgency[job.job_id] * job.num_nodes * hours
        turnaround.append(60 * hours)
        width = "1" if job.num_nodes == 1 else "2-16" if job.num_nodes <= 16 else "17+"
        by_width[width].append(60 * hours)
        routes[row.platform] += 1
    local = {j.job_id: j for jobs in load.local.values() for j in jobs}
    local_delay, local_wait = 0.0, []
    for site in sites:
        for row in site.background_outcomes:
            job = local[row.job_id]
            if job.submit_s >= WARMUP_S:
                wait = (row.start_s - row.submit_s) / 3600
                local_delay += mean * job.num_nodes * wait
                local_wait.append(60 * wait)
    return dict(
        jobs=n,
        total_cost=(compute + enrolled_delay + local_delay) / n,
        compute=compute / n,
        enrolled_delay=enrolled_delay / n,
        local_delay=local_delay / n,
        premium=premium / n,
        mean_turn_min=fmean(turnaround),
        p95_turn_min=p95(turnaround),
        local_wait_min=fmean(local_wait),
        **{
            f"turn_min_{w}": fmean(by_width[w]) if by_width[w] else ""
            for w in ("1", "2-16", "17+")
        },
        **{f"jobs_{k}": routes[k] for k in profiles},
    )


def play(stream, name, draws, mean, forecast):
    """Run one arm. A bid-blind schedule is scored under every urgency draw."""
    arm = ARMS[name]
    bidders = workload(stream).bidders
    if arm.bids and len(draws) != 1:
        raise ValueError("an arm that uses bids needs one draw per run")
    start = perf_counter()
    urgencies = {d: draw_urgency(bidders, d[1], d[0], mean) for d in draws}
    acting = urgencies[draws[0]] if arm.bids else draw_urgency(bidders, 0, 0, mean)
    rows, sites, profiles, mechanism, digest, elapsed = simulate(
        stream, arm, acting, mean, forecast
    )
    seconds = perf_counter() - start
    return [
        dict(
            stream=stream,
            arm=name,
            spread=spread,
            seed=seed,
            mean_urgency=mean,
            forecast=forecast,
            **evaluate(stream, rows, sites, profiles, urgencies[spread, seed], mean),
            floored=0 if mechanism is None else mechanism.stats["floored"],
            p95_clear_ms=1000 * p95(elapsed.values()),
            run_seconds=seconds,
            schedule=digest[:16],
        )
        for spread, seed in draws
    ]


def set_admissions(logs):
    ADMISSIONS.update(logs)


def past_admissions(workers):
    """Replay every stream without a delay price, as history for the others."""
    with ProcessPoolExecutor(max_workers=workers) as pool:
        return dict(zip(STREAMS, pool.map(admissions, STREAMS), strict=True))


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--out", type=Path, required=True)
    parser.add_argument("--streams", nargs="+", choices=STREAMS, default=list(STREAMS))
    parser.add_argument("--arms", nargs="+", choices=list(ARMS), default=list(ARMS))
    parser.add_argument("--spreads", nargs="+", type=float, default=[0, 0.5, 1, 1.5])
    parser.add_argument("--seeds", type=int, default=10)
    parser.add_argument("--mean-urgency", type=float, default=MEAN_URGENCY)
    parser.add_argument("--forecast", choices=list(FORECASTS), default="durations")
    parser.add_argument("--workers", type=int, default=7)
    args = parser.parse_args()
    args.out.mkdir(parents=True, exist_ok=True)
    # Zero spread has one draw, since every job then has the mean urgency.
    draws = [
        (spread, seed)
        for spread in args.spreads
        for seed in range(1 if spread == 0 else args.seeds)
    ]
    tasks = []
    for stream in args.streams:
        for name in args.arms:
            batches = [[d] for d in draws] if ARMS[name].bids else [draws]
            tasks += [(stream, name, batch, args.mean_urgency, args.forecast) for batch in batches]
    simulated = any(ARMS[name].price in ("history", "foresight") for name in args.arms)
    logs = past_admissions(args.workers) if simulated else {}
    data = []
    with ProcessPoolExecutor(args.workers, initializer=set_admissions, initargs=(logs,)) as pool:
        futures = [pool.submit(play, *task) for task in tasks]
        for done, future in enumerate(as_completed(futures), 1):
            rows = future.result()
            data += rows
            if done % 25 == 0 or done == len(futures):
                print(f"{done}/{len(futures)} runs", flush=True)
    # With identical bids the bid-aware dispatcher is the bid-blind one.
    zero = {(r["stream"], r["arm"]): r["schedule"] for r in data if r["spread"] == 0}
    for (stream, name), digest in zero.items():
        blind = name.replace("bids-", "average-")
        if ARMS[name].bids and (stream, blind) in zero and zero[stream, blind] != digest:
            raise AssertionError(f"{stream}: {name} differs from {blind} at zero spread")
    data.sort(key=lambda r: (r["stream"], r["spread"], r["seed"], list(ARMS).index(r["arm"])))
    write_table(args.out / "runs.csv", data)


if __name__ == "__main__":
    main()
