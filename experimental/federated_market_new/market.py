"""Clear bids for admission to independently scheduled DR_EVT queues."""

from collections import deque
from dataclasses import replace
from math import inf, isfinite

from .bids import job_value
from .jobs import Job
from .queues.native import Outcome, Site

CLEARING_SECONDS = 30
DISPATCH_MODES = ("arrival", "window-sequential", "window-matching", "window-joint")


def clear(batch: list[Job], sites: list[Site], now: int = 0) -> dict[str, Site]:
    """Choose the best affordable placement for each job, with ties in site order."""
    placements = {}
    for job in batch:
        best_gain = -inf
        for site in sites:
            profile = site.profile
            rate = job.price(profile.name)
            if rate is None or rate <= 0 or not profile.fits(job):
                continue
            gain = job_value(job, profile) - profile.cost(job)
            if gain >= 0 and gain > best_gain:
                best_gain = gain
                placements[job.job_id] = site
    return placements


def _admit_winners(group, decision, sites_by_name, now, auction_charges, *, matching):
    """Commit the clearing at each site and return unassigned jobs.

    A placement map enters each site in input order. A list of priced Decisions
    enters each site in list order, so a mechanism can choose the entry order.
    """
    if isinstance(decision, list):
        # Priced mechanisms return the federation's standard Decision records.
        by_id = {job.job_id: job for job in group}
        placements = {}
        entry_order = []
        for winner in decision:
            if winner.job_id in placements:
                raise ValueError("duplicate priced admission")
            if winner.job_id not in by_id:
                raise ValueError(f"{winner.job_id}: priced admission outside the group")
            placements[winner.job_id] = sites_by_name[winner.platform]
            auction_charges[winner.job_id] = winner.charge
            entry_order.append(by_id[winner.job_id])
    else:
        placements = decision
        entry_order = group
    if matching and len(set(placements.values())) != len(placements):
        raise ValueError("a matching pass may assign at most one job per platform")
    for site in sites_by_name.values():
        assigned = [job for job in entry_order if placements.get(job.job_id) is site]
        if assigned:
            site.admit(now, assigned)
    return [job for job in group if job.job_id not in placements]


def run(
    jobs: list[Job],
    sites: list[Site],
    *,
    until_s: int,
    prefix: int = 32,
    dispatch: str = "window-joint",
    choose=clear,
    expires_at=None,
    group_size: int | None = None,
    reject_permanently=None,
) -> list[Outcome]:
    """Clear each prefix at one tick, optionally in FIFO groups, then drain.

    reject_permanently(job) screens a job when its FIFO prefix opens. Rejected
    jobs appear as unplaced outcomes and do not return in later windows.
    """
    if dispatch not in DISPATCH_MODES:
        raise ValueError(f"unknown dispatch mode {dispatch!r}")
    if until_s < 0 or prefix < 1:
        raise ValueError("until_s must be nonnegative and prefix must be positive")
    if group_size is not None and group_size < 1:
        raise ValueError("group_size must be positive")
    sites_by_name = {s.profile.name: s for s in sites}
    if len(sites_by_name) != len(sites):
        raise ValueError("each platform must appear once")
    if len({j.job_id for j in jobs}) != len(jobs):
        raise ValueError("each job must be submitted once")
    for job in jobs:
        rates = job.bid.values() if isinstance(job.bid, dict) else [job.bid]
        if job.submit_s < 0 or job.num_nodes < 1 or job.limit_s < 1:
            raise ValueError(
                f"{job.job_id}: invalid submission time, width or time limit"
            )
        if any(not isfinite(rate) or rate < 0 for rate in rates):
            raise ValueError(f"{job.job_id}: bids must be finite and nonnegative")

    ordered = sorted(
        (j for j in jobs if j.submit_s <= until_s), key=lambda j: j.submit_s
    )
    arrivals, waiting = deque(ordered), deque()
    auction_charges = {}
    next_tick = 0
    while arrivals or waiting:
        if not waiting:
            tick = -(-arrivals[0].submit_s // CLEARING_SECONDS)
            next_tick = max(next_tick, tick * CLEARING_SECONDS)
        now = next_tick
        if dispatch == "arrival" and arrivals:
            now = min(now, arrivals[0].submit_s)
        if now > until_s:
            break
        while arrivals and arrivals[0].submit_s <= now:
            waiting.append(arrivals.popleft())
        if expires_at is not None:
            waiting = deque(job for job in waiting if now < expires_at[job.job_id])
        for site in sites:
            site.advance_to(now)
        count = len(waiting) if dispatch == "arrival" else min(len(waiting), prefix)
        batch = [waiting.popleft() for _ in range(count)]
        if reject_permanently is not None:
            batch = [job for job in batch if not reject_permanently(job)]
        if dispatch in ("arrival", "window-sequential"):
            groups = deque([job] for job in batch)
        elif group_size is None:
            groups = deque([batch])
        else:
            groups = deque(batch[i : i + group_size] for i in range(0, count, group_size))
        deferred = []
        while groups:
            group = groups.popleft()
            decision = choose(group, sites, now)
            remaining = _admit_winners(
                group,
                decision,
                sites_by_name,
                now,
                auction_charges,
                matching=dispatch == "window-matching",
            )
            if (
                dispatch == "window-matching"
                and remaining
                and len(remaining) < len(group)
            ):
                groups.appendleft(remaining)
            else:
                deferred.extend(remaining)
        waiting.extendleft(reversed(deferred))
        if now == next_tick:
            next_tick += CLEARING_SECONDS

    placed = {row.job_id: row for site in sites for row in site.outcomes(until_s)}
    for job_id, charge in auction_charges.items():
        placed[job_id] = replace(placed[job_id], charge=charge)
    return [placed.get(j.job_id, Outcome(j.job_id, j.submit_s)) for j in ordered]
