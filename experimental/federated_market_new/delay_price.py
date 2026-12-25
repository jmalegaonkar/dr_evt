"""One-number urgency bids and the delay a placement causes later arrivals.

A job reports its urgency in credits per node-hour of delay. With guaranteed
placement its base value cancels between destinations, so a placement is worth
minus the cost of its turnaround. GroupVcg adds the machine's compute cost and
the public price of the delay the placement causes everyone else.
"""

from collections import deque
from math import exp, sqrt
from random import Random

from .platforms import execution_seconds

# Share of the log-urgency variance common to all of one account's jobs.
ACCOUNT_SHARE = 0.5


class DelayCost:
    """Value a completion at minus urgency x nodes x hours since submission."""

    def __init__(self, urgency):
        self.urgency = urgency

    def accepts(self, job, profile):
        return profile.fits(job)

    def value_on_site(self, job, profile, elapsed_s):
        return -self.urgency[job.job_id] * job.num_nodes * elapsed_s / 3600


def draw_urgency(jobs, seed, spread, mean):
    """Draw lognormal urgencies whose node-weighted mean over `jobs` is `mean`.

    `spread` is the standard deviation of log urgency. Fixing the realized mean
    gives a bid-blind dispatcher that uses `mean` the right average, so any gain
    from bids comes from differences between jobs.
    """
    if spread < 0 or mean <= 0:
        raise ValueError("spread must be nonnegative and mean positive")
    if spread == 0:
        return {job.job_id: mean for job in jobs}
    account = {
        user: Random(f"urgency/{seed}/account/{user}").gauss(0, 1)
        for user in sorted({job.user for job in jobs})
    }
    raw = {}
    for job in jobs:
        own = Random(f"urgency/{seed}/job/{job.job_id}").gauss(0, 1)
        z = sqrt(ACCOUNT_SHARE) * account[job.user] + sqrt(1 - ACCOUNT_SHARE) * own
        raw[job.job_id] = exp(spread * z)
    nodes = sum(job.num_nodes for job in jobs)
    scale = mean * nodes / sum(job.num_nodes * raw[job.job_id] for job in jobs)
    return {key: scale * value for key, value in raw.items()}


class LaterArrivals:
    """Estimate the node-hours of delay added work causes jobs yet to arrive.

    Work W on a machine with N nodes pushes back everyone who arrives before the
    backlog clears by about W / N hours. The estimate multiplies that by the
    nodes expected to arrive while the backlog lasts: the recent arrival rate
    times the hours until the last waiting job is forecast to start, at most
    `horizon_s`. It is zero when no job waits. Every input is public.
    """

    def __init__(self, *, window_s=2 * 3600, horizon_s=12 * 3600):
        if window_s <= 0 or horizon_s <= 0:
            raise ValueError("window_s and horizon_s must be positive")
        self.window_s = window_s
        self.horizon_s = horizon_s
        self._recent = {}

    def nodes_per_hour(self, site, now):
        """Return the width admitted per hour over the trailing window."""
        cursor, recent, total = self._recent.get(site.profile.name, (0, deque(), 0))
        for job, admitted, _ in site.admissions[cursor:]:
            recent.append((admitted, job.num_nodes))
            total += job.num_nodes
        while recent and recent[0][0] <= now - self.window_s:
            total -= recent.popleft()[1]
        self._recent[site.profile.name] = len(site.admissions), recent, total
        # Early in a run the window has not filled; assume at least half an hour.
        return total / (min(self.window_s, max(now, 1800)) / 3600)

    def node_hours(self, site, jobs, starts, pending, now):
        """Estimate the delay `jobs`, forecast to start at `starts`, will cause."""
        last_start = max([start for _, start in pending] + list(starts), default=now)
        backlog_s = min(last_start - now, self.horizon_s)
        if backlog_s <= 0:
            return 0.0
        profile = site.profile
        work = sum(j.num_nodes * execution_seconds(j, profile) for j in jobs) / 3600
        arriving = self.nodes_per_hour(site, now) * backlog_s / 3600
        return work / profile.exposed_nodes * arriving
