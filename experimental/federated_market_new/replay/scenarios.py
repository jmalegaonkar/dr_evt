"""Paired synthetic arrivals, platform eligibility, local work and user patience."""

from dataclasses import dataclass
from itertools import product
from math import floor
from random import Random

from ..completion import DECAY_RATES
from ..jobs import Job
from ..market import CLEARING_SECONDS
from ..platforms import PROFILES, federation

NODES = {"corona": 24, "tioga": 16, "tuolumne": 48}
SOLVER = "licensed_solver"
JOBS_PER_BLOCK = 8
BLOCK_SECONDS = JOBS_PER_BLOCK * CLEARING_SECONDS
WARMUP_BLOCKS = 8
MEASURED_BLOCKS = 24
MEASURE_FROM = WARMUP_BLOCKS * BLOCK_SECONDS
USERS = tuple(f"user-{i}" for i in range(32))
LOCAL_SECONDS = {"light": 60, "heavy": 210}


@dataclass(frozen=True)
class Scenario:
    arrivals: str
    local_load: str
    eligibility: str
    short_fraction: float


def scenario_grid():
    return [
        Scenario(*case)
        for case in product(
            ("spread", "burst"), LOCAL_SECONDS, ("broad", "restricted"), (0.25, 0.75)
        )
    ]


def scenario_profiles():
    shares = {name: count / PROFILES[name].total_nodes for name, count in NODES.items()}
    profiles = federation(".", names=NODES, share=shares)
    # Add a license to this instance without changing the platform's CPU speed.
    profiles["tioga"].hardware = profiles["tioga"].hardware | {SOLVER}
    return profiles


def patience_by_user(seed, short_fraction):
    users = list(USERS)
    Random(f"scenario/{seed}/patience").shuffle(users)
    short_count = int(short_fraction * len(users))
    return {
        user: DECAY_RATES[(0 if i < short_count else 2) + i % 2]
        for i, user in enumerate(users)
    }


def scenario_workload(seed, scenario, profiles):
    """Keep job work, monetary values and accounts paired across all scenarios."""
    work = Random(f"scenario/{seed}/work")
    timing = Random(f"scenario/{seed}/arrivals")
    eligibility = Random(f"scenario/{seed}/eligibility")
    accounts = Random(f"scenario/{seed}/accounts")
    local = Random(f"scenario/{seed}/local")
    jobs, values = [], {}
    background = {name: [] for name in profiles}
    deck = []
    for block in range(WARMUP_BLOCKS + MEASURED_BLOCKS):
        start = block * BLOCK_SECONDS
        offsets = sorted(timing.sample(range(1, CLEARING_SECONDS), JOBS_PER_BLOCK))
        burst_slot = timing.randrange(JOBS_PER_BLOCK)
        restricted = eligibility.sample(range(JOBS_PER_BLOCK), JOBS_PER_BLOCK // 2)
        for i, offset in enumerate(offsets):
            if not deck:
                deck = list(USERS)
                accounts.shuffle(deck)
            slot = i if scenario.arrivals == "spread" else burst_slot
            submit = start + slot * CLEARING_SECONDS + offset
            width = work.choice((1, 2, 4, 8))
            duration = work.choice((180, 360, 600, 900))
            key = f"enrolled-{len(jobs)}"
            needs_license = scenario.eligibility == "restricted" and i in restricted
            needs = {SOLVER} if needs_license else set()
            jobs.append(Job(key, submit, width, duration, {}, needs, user=deck.pop()))
            values[key] = work.uniform(6, 10) * width * duration / 3600
        for name, profile in profiles.items():
            submit = start + local.randrange(BLOCK_SECONDS)
            duration = floor(LOCAL_SECONDS[scenario.local_load] * profile.speed["cpu"])
            background[name].append(
                Job(
                    f"local-{block}-{name}", submit, NODES[name] // 2,
                    duration, {}, source=name,
                )
            )
    return jobs, values, background
