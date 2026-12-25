"""Price the delay a placement causes later arrivals by simulating them.

Each sample extends a machine's native queue with the arrivals of one past day
and runs that queue with and without the new work. The price is how much later
those arrivals start, in node-hours, averaged over days. Unlike the closed form
in delay_price.LaterArrivals, it sees a job that takes the last free nodes of a
machine nobody is waiting for. See docs/2026-12-24_delay_price.md.
"""

from bisect import bisect_right
from itertools import accumulate
from random import Random

import dr_evt

from .bids import Decision
from .group_vcg import Clearing
from .platforms import execution_seconds

HOUR = 3600
# A horizon is rounded up to one of these, so that jobs cleared in one window
# share a machine's forecast without new work.
HORIZONS_S = tuple(HOUR * 2**i for i in range(5))


class SimulatedArrivals:
    """Estimate the node-hours of delay added work causes jobs yet to arrive.

    `history` maps a machine to past days, each a list of (job, admitted_s) on
    the same clock as the run. Each day supplies one sample of future arrivals.
    A running job's remaining time is drawn from the shares of their limits that
    past jobs used, given that it is still running. Arrivals continue for twice
    the time the new work needs to finish and stop at `until_s`, the end of a
    finite stream. No input depends on a bid.

    With `foresight`, running jobs end when they really will. Together with a
    history taken from the same day, that gives a best case no operator has.
    It serves as GroupVcg's `later`.
    """

    def __init__(self, history, *, until_s, foresight=False):
        self.history = history
        self.until_s = until_s
        self.foresight = foresight
        self._machines = {}

    def node_hours(self, site, jobs, starts, pending, now):
        """Estimate the delay `jobs`, forecast to start at `starts`, will cause."""
        machine = self._machines.get(site.profile.name)
        if machine is None:
            days = self.history.get(site.profile.name, [])
            machine = self._machines[site.profile.name] = _Machine(site, days, self.foresight)
        machine.refresh(site, now)
        end = max(
            s + execution_seconds(j, site.profile) for j, s in zip(jobs, starts, strict=True)
        )
        reach = next((h for h in HORIZONS_S if h >= 2 * (end - now)), HORIZONS_S[-1])
        until = min(now + reach, self.until_s)
        added = site._forecast_requests(now, jobs)
        nodes = sum(j.num_nodes for j in jobs)
        total = 0
        for day in range(len(machine.days)):
            if machine.stays_quiet(site, now, nodes, end, day):
                continue
            forecast = machine.forecast(site, now, until, day)
            if not forecast.arrivals or forecast.has_room(nodes, end):
                continue
            late = run_starts(site, forecast.queue + added, forecast.arrivals)
            total += sum(
                r.num_nodes * (a - b)
                for r, a, b in zip(forecast.arrivals, late, forecast.starts, strict=True)
            )
        return max(total / HOUR / max(len(machine.days), 1), 0.0)


class _Machine:
    """One site's past days, its current jobs, and its forecasts at this moment."""

    def __init__(self, site, days, foresight):
        self.foresight = foresight
        self.days = []
        self.busy = []  # per day, event times and nodes in use if no one ever waited
        shares = []
        for day in days:
            day = sorted(day, key=lambda entry: entry[1])
            times = [admitted for _, admitted in day]
            requests = [r for job, admitted in day for r in site._requests(admitted, [job])]
            self.days.append((times, requests))
            shares += [r.actual_run_time / r.limit_time for r in requests]
            self.busy.append(_nodes_in_use([(r, r.submit_time) for r in requests]))
        self.shares = sorted(shares)
        self.state = None
        self.cursor = 0
        self.live = []  # (job, admitted, key) for jobs that have not finished

    def refresh(self, site, now):
        state = now, len(site.admissions)
        if self.state == state:
            return
        entries = self.live + site.admissions[self.cursor :]
        statuses = site.sim.get_job_statuses([key for _, _, key in entries])
        self.live, self.running, self.pending = [], [], []
        for entry, status in zip(entries, statuses, strict=True):
            if status.state == dr_evt.JobState.RUNNING:
                self.running.append((entry[0], int(status.start_time)))
            elif status.state == dr_evt.JobState.PENDING:
                self.pending.append(entry[0])
            else:
                continue
            self.live.append(entry)
        self.cursor = len(site.admissions)
        self.state = state
        self.forecasts = {}

    def stays_quiet(self, site, now, nodes, end, day):
        """Is it certain, without simulating, that adding `nodes` delays nobody?

        It is when no one waits now and the machine could hold everything running
        now, the whole day's arrivals started on submission, and the new work.
        """
        if self.pending:
            return False
        times, used = self.busy[day]
        first = max(bisect_right(times, now) - 1, 0)
        peak = max(used[first : bisect_right(times, end)], default=0)
        running = sum(job.num_nodes for job, _ in self.running)
        return running + peak + nodes <= site.profile.exposed_nodes

    def forecast(self, site, now, until, day):
        """Forecast the machine without new work, on one past day's arrivals."""
        if (until, day) not in self.forecasts:
            queue = []
            for job, start in self.running:
                planned = start + site.profile.run_time(job) - now
                left = self._time_left(site, job, now - start, planned, day)
                queue.append(dr_evt.JobAppendRequest(now, job.num_nodes, "1", planned, left))
            times, requests = self.days[day]
            arrivals = requests[bisect_right(times, now) : bisect_right(times, until)]
            self.forecasts[until, day] = _Forecast(
                site, now, queue, site._forecast_requests(now, self.pending), arrivals
            )
        return self.forecasts[until, day]

    def _time_left(self, site, job, elapsed, planned, day):
        """Return a running job's remaining time, drawn or known."""
        if self.foresight:
            return max(1, execution_seconds(job, site.profile) - elapsed)
        limit = elapsed + planned
        first = bisect_right(self.shares, elapsed / limit)
        if first == len(self.shares):
            return planned
        u = Random(f"remaining/{job.job_id}/{day}").random()
        share = self.shares[first + int(u * (len(self.shares) - first))]
        return min(planned, max(1, round(share * limit) - elapsed))


class _Forecast:
    """One machine's future without new work, on one sample of arrivals."""

    def __init__(self, site, now, running, waiting, arrivals):
        self.queue = running + waiting
        self.arrivals = arrivals
        self.starts = run_starts(site, self.queue, arrivals)
        self.nodes = site.profile.exposed_nodes
        self.clear_until = min(
            [r.submit_time for r, s in zip(arrivals, self.starts, strict=True) if s > r.submit_time],
            default=float("inf"),
        )
        if waiting:
            self.clear_until = now
        spans = [(r, now) for r in running] + list(zip(arrivals, self.starts, strict=True))
        self.times, used = _nodes_in_use(spans)
        self.peak = list(accumulate(used, max))

    def has_room(self, nodes, end):
        """Is it certain that `nodes` held from now to `end` would delay nobody?

        That holds when no one waits before `end` and that many nodes stay free.
        """
        if end >= self.clear_until:
            return False
        seen = bisect_right(self.times, end)
        return nodes + (self.peak[seen - 1] if seen else 0) <= self.nodes


def _nodes_in_use(spans):
    """Return event times and the nodes in use after each, for (request, start) pairs."""
    # Starts sort before ends at one time, which can only overstate use.
    events = [(start, 0, r.num_nodes) for r, start in spans]
    events += [(start + r.actual_run_time, 1, -r.num_nodes) for r, start in spans]
    events.sort()
    return [t for t, _, _ in events], list(accumulate(change for _, _, change in events))


def run_starts(site, queue, arrivals):
    """Return the arrivals' start times when they follow `queue` at `site`."""
    if not arrivals:
        return []
    shadow = site._new_queue()
    ids = shadow.append_jobs(queue + arrivals)
    shadow.advance_to(arrivals[-1].submit_time + sum(r.limit_time for r in queue + arrivals))
    return [int(s.start_time) for s in shadow.get_job_statuses(ids[len(queue) :])]


class PostedDelayPrice:
    """Send one job where compute, delay price and its own delay cost least.

    This is GroupVcg for a group of one. It prices machines from the cheapest up
    and stops once the next one cannot win even with no later delay, so most
    simulations are skipped. A machine's price never depends on the report.
    """

    def __init__(self, auction, *, delay_price, later):
        self.auction = auction
        self.delay_price = delay_price
        self.later = later
        self.stats = {"floored": 0}

    def clear(self, batch, sites, now):
        (job,) = batch
        options = []
        for k, site in enumerate(sites):
            profile = site.profile
            if not self.auction.accepts(job, profile):
                continue
            starts, pending = site.quote_with_pending(now, batch)
            queued = 0.0
            if pending:
                before = [start for _, start in site.quote_with_pending(now, [])[1]]
                queued = sum(
                    other.num_nodes * (start - b) / 3600
                    for (other, start), b in zip(pending, before, strict=True)
                )
            queued = max(queued, 0.0)
            finish = starts[0] + execution_seconds(job, profile)
            net = self.auction.value_on_site(job, profile, finish - job.submit_s) - profile.cost(job)
            options.append((net - self.delay_price * queued, -k, net, queued, starts, pending, finish))
        if not options:
            raise ValueError(f"{job.job_id}: no compatible site")
        best = None
        for bound, minus_k, net, queued, starts, pending, finish in sorted(
            options, key=lambda option: option[:2], reverse=True
        ):
            if best is not None and bound < best[0]:
                break
            later = self.later.node_hours(sites[-minus_k], batch, starts, pending, now)
            value = net - self.delay_price * (queued + later)
            if best is None or (value, minus_k) > best[:2]:
                best = value, minus_k, (queued, later), finish
        value, minus_k, delay, finish = best
        profile = sites[-minus_k].profile
        charge = self.delay_price * sum(delay)
        return Clearing(
            [Decision(job.job_id, profile.name, profile.cost(job) + charge)],
            value,
            {job.job_id: charge},
            {job.job_id: finish},
            (),
            {profile.name: delay},
        )
