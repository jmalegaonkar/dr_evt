"""Write made-up traces so that every trace study runs without the real ones.

The files have the names, columns and dates the loaders expect. Their contents
are drawn from the round numbers below, which were chosen by hand and not fitted
to any recorded trace, so results on them say nothing about the real machines.
"""

import argparse
import csv
from collections import defaultdict
from datetime import datetime, timedelta
from pathlib import Path
from random import Random

from ..platforms import PROFILES
from .five_platforms import EXTRA_PAIRINGS, PACIFIC, PAIRINGS
from .recorded import START, TRACE_DIR, TRACE_STEMS

COLUMNS = (
    "job.id",
    "user.name",
    "job.name",
    "job.queue",
    "job.node.count",
    "time_limit",
    "event.outcome",
    "t_submit",
    "t_run",
    "t_inactive",
)
HOUR = 3600
ACCOUNTS = 40
LIMITS_H = (0.5, 1, 2, 4, 8, 12, 24)
LIMIT_WEIGHTS = (30, 25, 15, 12, 8, 6, 4)
# Wide enough to matter, narrow enough for every study's machine shares.
MAX_WIDTH = 128
# Each day offers this many node-hours per node-hour the whole machine has.
DAILY_LOAD = (0.15, 0.5)
OUTCOMES = ("COMPLETED", "FAILED", "TIMEOUT", "CANCELLED")
OUTCOME_WEIGHTS = (75, 12, 5, 8)
NEVER_STARTED = 0.5  # share of cancelled jobs


def days_needed():
    """Return each trace file's machine and the local days the loaders read from it."""
    days = defaultdict(set)
    for pairing in (*PAIRINGS.values(), *EXTRA_PAIRINGS.values()):
        for site, (filename, start) in pairing.items():
            midnight = start.replace(hour=0)
            days[site, filename] |= {midnight, midnight + timedelta(days=1)}
    first = datetime.fromtimestamp(START, PACIFIC)
    for site, stem in TRACE_STEMS.items():
        filename = f"{stem}_9_9_pseudonymized.csv"
        days[site, filename] |= {first + timedelta(days=d) for d in range(4)}
    return {key: sorted(value) for key, value in sorted(days.items())}


def campaign(rng, nodes):
    """Draw one account's batch of similar jobs: account, width, limit, size and gap."""
    account = min(int(rng.expovariate(8 / ACCOUNTS)), ACCOUNTS - 1)
    width = min(2 ** int(rng.expovariate(0.6)), max(nodes // 4, 1), MAX_WIDTH)
    limit = int(HOUR * rng.choices(LIMITS_H, LIMIT_WEIGHTS)[0])
    count = min(1 + int(rng.expovariate(1 / 15)), 200)
    return account, width, limit, count, rng.choice((1, 10, 60, 300))


def day_of_jobs(rng, midnight, nodes):
    """Draw jobs until the day's work reaches its load."""
    start = int(midnight.timestamp())
    target = rng.uniform(*DAILY_LOAD) * nodes * 24 * HOUR
    work, jobs = 0, []
    while work < target:
        account, width, limit, count, gap = campaign(rng, nodes)
        # Most campaigns begin in working hours.
        hour = rng.triangular(0, 24, 14)
        submit = start + int(hour * HOUR)
        share = rng.betavariate(0.8, 2)  # how much of the limit these jobs use
        for _ in range(count):
            submit += int(rng.expovariate(1 / gap))
            if work >= target or submit >= start + 24 * HOUR:
                break
            outcome = rng.choices(OUTCOMES, OUTCOME_WEIGHTS)[0]
            used = 1 if outcome == "TIMEOUT" else min(1, share * rng.uniform(0.7, 1.3))
            runtime = max(1, int(limit * used))
            ran = outcome != "CANCELLED" or rng.random() >= NEVER_STARTED
            begin = submit + int(rng.expovariate(1 / 600))
            jobs.append(
                {
                    "user.name": f"synthetic-{account}",
                    "job.name": "synthetic",
                    "job.queue": "pbatch",
                    "job.node.count": width,
                    "time_limit": limit,
                    "event.outcome": outcome,
                    "t_submit": submit,
                    "t_run": begin if ran else "-",
                    "t_inactive": begin + runtime if ran else begin,
                }
            )
            work += width * runtime if ran else 0
    return jobs


def write_traces(out, seed=0):
    """Write every trace file the studies read and return each file's job count."""
    out = Path(out)
    files = days_needed()
    present = [name for _, name in files if (out / name).exists()]
    if present:
        raise FileExistsError(f"{out} already holds {', '.join(present)}; nothing written")
    out.mkdir(parents=True, exist_ok=True)
    counts, number = {}, 0
    for site, name in files:
        jobs = []
        for midnight in files[site, name]:
            rng = Random(f"synthetic-trace/{seed}/{name}/{midnight.date()}")
            jobs += day_of_jobs(rng, midnight, PROFILES[site].total_nodes)
        jobs.sort(key=lambda row: row["t_submit"])
        with (out / name).open("x", newline="", encoding="utf-8") as stream:
            writer = csv.DictWriter(stream, COLUMNS)
            writer.writeheader()
            # Loaders treat one ID in two of a machine's files as one job.
            writer.writerows({"job.id": i, **row} for i, row in enumerate(jobs, number + 1))
        counts[name] = len(jobs)
        number += len(jobs)
    return counts


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--out", type=Path, default=TRACE_DIR)
    parser.add_argument("--seed", type=int, default=0)
    args = parser.parse_args()
    try:
        counts = write_traces(args.out, args.seed)
    except FileExistsError as error:
        parser.error(str(error))
    for name, count in counts.items():
        print(f"{name}: {count} jobs")
    print(f"wrote {sum(counts.values())} synthetic jobs to {args.out}")


if __name__ == "__main__":
    main()
