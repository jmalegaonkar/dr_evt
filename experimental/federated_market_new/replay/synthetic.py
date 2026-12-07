"""Paired burst and spread workloads for the two-platform placement pilots."""

from dataclasses import replace
from math import log
from random import Random

from federated_market.jobs import Job
from federated_market.platforms import Corona, Dane

from ..completion import draw_patience

PILOT_PROFILES = (Corona, Dane)


def bid_workload(seed, shape):
    attributes, times = Random(seed), Random(10000 + seed)
    jobs, decay = [], {}
    for group in range(8):
        if shape == "burst":
            offsets = sorted(times.sample(range(1, 30), 4))
        else:
            offsets = [45 * i + times.randint(1, 14) for i in range(4)]
        for offset in offsets:
            key = f"j{len(jobs)}"
            gpu = attributes.random() < 0.25
            width = attributes.choice((2, 4, 8, 8))
            duration = attributes.choice((45, 75, 120, 180))
            hardware = "gpu" if gpu else "cpu"
            sites = (Corona,) if gpu else PILOT_PROFILES
            preferred = attributes.choice(sites)
            base = attributes.uniform(6, 10)
            # Convert a platform-specific total value to a bid per local node-hour.
            # Multiplying by speed cancels out the existing CSV's hours conversion.
            bids = {
                p.name: base * p.speed[hardware] * (1.5 if p == preferred else 1)
                for p in sites
            }
            decay[key] = attributes.choice((0, log(2) / 2, log(2) * 6, log(2) * 20))
            jobs.append(
                Job(
                    key,
                    180 * group + offset,
                    width,
                    duration,
                    bids,
                    {hardware},
                    runtime_s=duration,
                )
            )
    return jobs, decay


def timing_workload(seed, shape):
    original, _ = bid_workload(seed, shape)
    users = [f"u{i % 8}" for i in range(len(original))]
    Random(f"timing-users/{seed}").shuffle(users)
    jobs = [
        replace(job, user=user, bid={})
        for job, user in zip(original, users, strict=True)
    ]
    values = {
        j.job_id: Random(f"timing-value/{seed}/{j.job_id}").uniform(6, 10)
        * j.num_nodes
        * j.limit_s
        / 3600
        for j in jobs
    }
    return jobs, values, draw_patience(users, seed)
