"""Compare turnaround and reported user utility on the same site forecasts."""

from functools import cache
from math import exp, inf

from federated_market.mechanism.base import job_value

from .assignment import best_assignment
from .queues.native import execution_seconds


def net_utility(job, profile, decay_per_hour, wait_s):
    value = job_value(job, profile) * exp(-decay_per_hour * wait_s / 3600)
    return value - profile.cost(job)


def place(batch, sites, now, *, objective, decay):
    """Maximize affordable admissions, then the chosen objective within the group."""
    if objective not in ("turnaround", "utility"):
        raise ValueError(f"unknown objective {objective!r}")
    defer = len(sites)
    choices = []
    for job in batch:
        eligible = []
        for k, site in enumerate(sites):
            p = site.profile
            if (
                (job.price(p.name) or 0) > 0
                and p.fits(job)
                and job_value(job, p) >= p.cost(job)
            ):
                eligible.append(k)
        choices.append(eligible + [defer])

    @cache
    def site_score(k, indices):
        jobs = [batch[i] for i in indices]
        site = sites[k]
        value = 0.0
        for job, start in zip(jobs, site.quote_starts(now, jobs), strict=True):
            net = net_utility(job, site.profile, decay[job.job_id], start - now)
            if net < 0:
                return -inf
            turnaround = start - job.submit_s + execution_seconds(job, site.profile)
            value += net if objective == "utility" else -turnaround
        return value

    def score(assignment):
        by_site = [[] for _ in sites]
        for i, k in enumerate(assignment):
            if k != defer:
                by_site[k].append(i)
        total = sum(
            site_score(k, tuple(indices))
            for k, indices in enumerate(by_site)
            if indices
        )
        if total == -inf:
            return -1, -inf
        return len(batch) - assignment.count(defer), total

    assignment = best_assignment(choices, score, defer)
    return {job.job_id: sites[k] for job, k in zip(batch, assignment) if k != defer}
