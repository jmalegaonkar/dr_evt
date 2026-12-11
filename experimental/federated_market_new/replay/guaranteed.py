"""Replay compulsory service and verify the enrolled and local cohorts."""

from collections import Counter
from dataclasses import dataclass
from functools import partial
from math import ceil, isfinite
from tempfile import TemporaryDirectory

from ..completion import CompletionAuction, draw_patience
from ..market import CLEARING_SECONDS, DISPATCH_MODES, run
from ..platforms import execution_seconds, federation
from ..queues.snapshot import KnownDurationSite
from .recorded import DAY, TRACE_STEMS

PREFIX = 32


@dataclass
class Schedule:
    rows: list
    local_wait: list
    calls: int
    approx: int


def replay_guaranteed(
    jobs,
    base,
    background,
    mode,
    seed,
    share,
    *,
    observe=None,
    arrival_rule=None,
    stage_vcg=False,
    include_tariff=True,
    auction_factory=CompletionAuction,
):
    """Replay compulsory placement with the selected reports and billing rule."""
    users = () if mode == "local-only" else (j.user for j in jobs)
    decay = {} if seed is None else draw_patience(users, seed)
    auction = auction_factory(base, decay, individual=seed is not None)
    with TemporaryDirectory() as work:
        profiles = federation(work, names=TRACE_STEMS, share=share)
        return simulate_guaranteed(
            jobs,
            background,
            mode,
            auction,
            profiles,
            measure_from=DAY,
            count_calls_before=4 * DAY,
            observe=observe,
            arrival_rule=arrival_rule,
            stage_vcg=stage_vcg,
            include_tariff=include_tariff,
        )


def simulate_guaranteed(
    jobs,
    background,
    mode,
    auction,
    profiles,
    *,
    measure_from,
    count_calls_before=None,
    observe=None,
    arrival_rule=None,
    stage_vcg=False,
    include_tariff=True,
):
    """Drain the given queues and measure jobs by their original submission time."""
    if arrival_rule is not None and mode != "arrival":
        raise ValueError("a custom arrival rule requires arrival dispatch")
    if (stage_vcg or not include_tariff) and mode != "window-matching":
        raise ValueError("stage pricing and cost options require window-matching")
    local = [j for group in background.values() for j in group]
    bidders = [] if mode == "local-only" else jobs
    last = max(j.submit_s for j in jobs + local)
    # Even if all bidders arrived at the final second, this many ticks clears them.
    cutoff = last + (1 + ceil(len(bidders) / PREFIX)) * CLEARING_SECONDS
    calls = approx = 0
    sites = [KnownDurationSite(p, background[p.name]) for p in profiles.values()]
    by_name = {s.profile.name: s for s in sites}
    allocation = (
        partial(
            auction.match,
            guaranteed=True,
            stage_vcg=stage_vcg,
            include_tariff=include_tariff,
        )
        if mode == "window-matching"
        else partial(auction.joint, guaranteed=True)
    )
    if arrival_rule is not None:
        allocation = arrival_rule

    def choose(batch, sites, now):
        nonlocal calls, approx
        if mode == "source":
            return {j.job_id: by_name[j.source] for j in batch}
        before = auction.approximate_clearings
        placed = allocation(batch, sites, now)
        if observe is not None:
            observe(batch, sites, now)
        if now >= measure_from and (
            count_calls_before is None or now < count_calls_before
        ):
            calls += 1
            approx += auction.approximate_clearings - before
        return placed

    rows = run(
        bidders,
        sites,
        until_s=cutoff,
        prefix=PREFIX,
        choose=choose,
        dispatch=mode if mode in DISPATCH_MODES else "arrival",
    )
    admitted_ids = Counter(j.job_id for s in sites for j, _, _ in s.admissions)
    if admitted_ids != Counter(j.job_id for j in bidders + local):
        raise RuntimeError(
            "native admissions differ from the enrolled and local jobs"
        )
    local_rows = {r.job_id: r for s in sites for r in s.background_outcomes}
    waits = []
    for job in local:
        r = local_rows[job.job_id]
        if (
            r.platform != job.source
            or r.admitted_s != job.submit_s
            or r.start_s < r.admitted_s
        ):
            raise RuntimeError("invalid native background admission")
        if job.submit_s >= measure_from:
            waits.append(r.start_s - job.submit_s)
    for job, r in zip(bidders, rows, strict=True):
        if r.job_id != job.job_id or r.platform not in by_name:
            raise RuntimeError("missing or misaligned assignment")
        p = by_name[r.platform].profile
        if (
            not p.fits(job)
            or not job.submit_s <= r.admitted_s <= r.start_s
            or r.finish_s - r.start_s != execution_seconds(job, p)
            or not isfinite(r.charge)
            or (not stage_vcg and r.charge != p.cost(job))
        ):
            raise RuntimeError("invalid completion or charge")
    measured = [r for r in rows if r.submit_s >= measure_from]
    return Schedule(measured, waits, calls, approx)
