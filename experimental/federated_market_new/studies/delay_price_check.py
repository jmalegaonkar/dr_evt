"""Compare the delay each job would be charged for with the delay it caused.

Replay one stream under one dispatcher and keep every placement. For a sampled
job, rebuild its machine at the moment it was placed and price it there, then
rerun the machine's native queue without it, with every other admission at its
recorded time, and add up how much earlier other jobs start. Several prices can
be checked on the same placements. Holding the placements fixed isolates the
job's own effect on its machine.
"""

import argparse
from concurrent.futures import ProcessPoolExecutor
from pathlib import Path
from random import Random

from ..delay_price import draw_urgency
from ..platforms import LC_CORE_HOUR_TARIFFS, federation
from ..queues.snapshot import KnownDurationSite
from ..replay.five_platforms import SHARE, WARMUP_S
from .delay_price_replay import (
    ARMS,
    MEAN_URGENCY,
    STREAMS,
    later_delay,
    past_admissions,
    set_admissions,
    simulate,
    workload,
)
from .reporting import write_table

# Prices of delay to later arrivals: the closed form, and simulation from other
# days or, as a best case, from this one.
PRICES = ("full", "history", "foresight")


def native_starts(site, admissions):
    """Run one machine's recorded admissions and return each job's start."""
    queue = site._new_queue()
    requests = [r for job, admitted in admissions for r in site._requests(admitted, [job])]
    ids = queue.append_jobs(requests)
    queue.advance_to(admissions[-1][1] + sum(r.limit_time for r in requests))
    return [int(status.start_time) for status in queue.get_job_statuses(ids)]


def placements(stream, arm, mean):
    """Replay a stream and return each machine's admissions and the measured jobs."""
    urgency = draw_urgency(workload(stream).bidders, 0, 0, mean)
    rows, sites, *_ = simulate(stream, ARMS[arm], urgency, mean)
    logs = {s.profile.name: [(j, t) for j, t, _ in s.admissions] for s in sites if s.admissions}
    start = {row.job_id: row.start_s for row in rows}
    for site in sites:
        if site.admissions:
            log = logs[site.profile.name]
            for (job, _), begin in zip(log, native_starts(site, log), strict=True):
                if start.get(job.job_id, begin) != begin:
                    raise AssertionError(f"{job.job_id}: the machine replay does not match the run")
    return logs, [j.job_id for j in workload(stream).bidders if j.submit_s >= WARMUP_S]


def price_and_remove(stream, name, log, chosen, prices):
    """Price the chosen admissions of one machine and measure what each caused."""
    profile = federation(".", share=SHARE, execution_tariffs=LC_CORE_HOUR_TARIFFS)[name]
    site = KnownDurationSite(profile)
    later = {key: later_delay(stream, key) for key in prices}
    base = native_starts(site, log)
    out = []
    for i, (job, now) in enumerate(log[: chosen[-1] + 1]):
        site.advance_to(now)
        if i in chosen:
            starts, pending = site.quote_with_pending(now, [job])
            before = {j.job_id: s for j, s in site.quote_with_pending(now, [])[1]}
            queued = sum(j.num_nodes * (s - before[j.job_id]) for j, s in pending) / 3600
            without = native_starts(site, log[:i] + log[i + 1 :])
            hours = [
                other.num_nodes * (base[m + (m >= i)] - without[m]) / 3600
                for m, (other, _) in enumerate(log[:i] + log[i + 1 :])
            ]
            row = dict(
                stream=stream,
                job_id=job.job_id,
                platform=name,
                nodes=job.num_nodes,
                admitted_s=now,
                run_s=site._requests(now, [job])[0].actual_run_time,
                caused_queued=sum(hours[:i]),
                caused_later=sum(hours[i:]),
                priced_queued=max(queued, 0.0),
            )
            for key, price in later.items():
                row[key] = price.node_hours(site, [job], starts, pending, now)
            out.append(row)
        site.admit(now, [job])
    return out


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--out", type=Path, required=True)
    parser.add_argument("--streams", nargs="+", choices=STREAMS, default=list(STREAMS))
    parser.add_argument("--sample", type=int, default=400)
    parser.add_argument("--seed", type=int, default=0)
    parser.add_argument("--arm", choices=list(ARMS), default="average-free")
    parser.add_argument("--prices", nargs="+", choices=PRICES, default=list(PRICES))
    parser.add_argument("--mean-urgency", type=float, default=MEAN_URGENCY)
    parser.add_argument("--chunk", type=int, default=40)
    parser.add_argument("--workers", type=int, default=6)
    args = parser.parse_args()
    if ARMS[args.arm].bids:
        parser.error("the check needs a bid-blind dispatcher")
    args.out.mkdir(parents=True, exist_ok=True)
    rows = []
    logs = past_admissions(args.workers)
    with ProcessPoolExecutor(args.workers, initializer=set_admissions, initargs=(logs,)) as pool:
        runs = [
            (s, pool.submit(placements, s, args.arm, args.mean_urgency)) for s in args.streams
        ]
        parts = []
        for stream, run in runs:
            logs, measured = run.result()
            chosen = set(Random(args.seed).sample(measured, min(args.sample, len(measured))))
            for name, log in logs.items():
                index = [i for i, (job, _) in enumerate(log) if job.job_id in chosen]
                parts += [
                    pool.submit(
                        price_and_remove, stream, name, log, index[a : a + args.chunk], args.prices
                    )
                    for a in range(0, len(index), args.chunk)
                ]
        for part in parts:
            rows += part.result()
    write_table(args.out / f"check_{args.arm}.csv", rows)


if __name__ == "__main__":
    main()
