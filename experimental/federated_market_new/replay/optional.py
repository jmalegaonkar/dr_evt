"""Replay optional queue admission with an outside option for unplaced jobs."""

from collections import Counter
from functools import partial
from tempfile import TemporaryDirectory

from federated_market.platforms import federation

from ..completion import CompletionAuction, draw_patience
from ..market import run
from ..queues.native import execution_seconds
from ..queues.snapshot import KnownDurationSite
from .recorded import DAY, TRACE_STEMS


def deadlines(jobs, sites, auction, cutoff):
    """First second when even immediate service on every compatible site is a loss."""
    result = {}
    for job in jobs:
        offers = [
            (execution_seconds(job, s.profile), s.profile.cost(job))
            for s in sites
            if s.profile.fits(job)
        ]

        def affordable(t):
            return any(
                auction.reported_value(job, t - job.submit_s + d) >= cost
                for d, cost in offers
            )

        lo, hi = job.submit_s, cutoff + 1
        if affordable(cutoff):
            result[job.job_id] = hi
            continue
        while lo < hi:
            mid = (lo + hi) // 2
            if affordable(mid):
                lo = mid + 1
            else:
                hi = mid
        result[job.job_id] = lo
    return result


def replay_optional(task, *, stage_vcg=False, include_tariff=True):
    jobs, base, background, mode, seed, prefix_rule, share = task
    if (stage_vcg or not include_tariff) and mode != "window-matching":
        raise ValueError("stage pricing and cost options require window-matching")
    individual = seed is not None
    decay = draw_patience((j.user for j in jobs), seed) if individual else {}
    auction = CompletionAuction(base, decay, individual=individual)
    cutoff = jobs[-1].submit_s + 1800
    counts = Counter()
    with TemporaryDirectory() as work:
        sites = [
            KnownDurationSite(p, background.get(p.name, ()))
            for p in federation(work, names=TRACE_STEMS, share=share).values()
        ]
        # With zero public cost every compatible edge stays affordable.
        expiry = deadlines(jobs, sites, auction, cutoff) if include_tariff else None
        allocation = (
            partial(auction.match, stage_vcg=stage_vcg, include_tariff=include_tariff)
            if mode == "window-matching"
            else auction.joint
        )

        def choose(batch, sites, now):
            if not batch:
                return {}
            day = now // DAY
            counts[day, "calls"] += 1
            if expiry is not None and all(now >= expiry[j.job_id] for j in batch):
                # Even jointly, every member is strictly worse off than deferring.
                counts[day, "all_expired_calls"] += 1
                return {}
            before = auction.approximate_clearings
            placements = allocation(batch, sites, now)
            counts[day, "heuristic"] += auction.approximate_clearings - before
            return placements

        rows = run(
            jobs,
            sites,
            until_s=cutoff,
            dispatch=mode,
            choose=choose,
            expires_at=expiry if prefix_rule == "live" else None,
        )
    if any(row.job_id != j.job_id for j, row in zip(jobs, rows, strict=True)):
        raise RuntimeError("replay lost or reordered arrivals")
    return (mode, seed, prefix_rule), (rows, counts)
