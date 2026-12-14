"""Forecast unrestricted queue placements in fully occupied two-platform windows."""

from dataclasses import dataclass
from itertools import combinations, product

from ..jobs import Job
from ..market import CLEARING_SECONDS, run
from ..platforms import Corona, execution_seconds
from ..queues.snapshot import KnownDurationSite

TICK = CLEARING_SECONDS
RUNTIME = 1800


@dataclass(frozen=True)
class Execution:
    turnaround_s: tuple
    local_wait_s: tuple
    destinations: tuple


class QueuedWindow:
    """Enumerate routes, then verify schedules used by the policies in native DR_EVT."""

    def __init__(self, size, short_local_width):
        if not 1 <= short_local_width <= size:
            raise ValueError("invalid short local job width")
        self.jobs = [
            Job(f"job-{i}", TICK, 1, RUNTIME, {}, user=f"user-{i}") for i in range(size)
        ]
        self.profiles = {}
        self.local = {}
        for name in ("A", "B"):
            profile = Corona(".", share=size / Corona.total_nodes)
            profile.name = name
            profile.price_per_node_hour = 2
            self.profiles[name] = profile
            # The running job is identical on both sites. Only queued work differs.
            local = [Job(f"running-{name}", 0, size, TICK + 300, {})]
            if name == "A":
                local.append(Job("queued-short-A", 1, short_local_width, 300, {}))
                long_width = size - short_local_width
            else:
                long_width = size
            if long_width:
                local.append(Job(f"queued-long-{name}", 1, long_width, 2100, {}))
            local.append(Job(f"probe-{name}", TICK + 1, 1, 60, {}))
            self.local[name] = local

        self.tariff = self.profiles["A"].cost(self.jobs[0])
        forecasts = self.forecast_routes()
        finishes = sorted({t for times in forecasts.values() for t in times})
        if len(finishes) != 2:
            raise ValueError("this comparison requires two distinct forecast finishes")
        self.early_s, self.late_s = finishes
        # product emits A before B, defining a public tie-break for equal job finishes.
        routes = {}
        for destinations, times in forecasts.items():
            early = frozenset(i for i, t in enumerate(times) if t == self.early_s)
            routes.setdefault(early, destinations)
        self.early_count = max(map(len, routes))
        self.outcomes = {}
        for group in combinations(range(size), self.early_count):
            early = frozenset(group)
            destinations = routes[early]
            execution = self.replay(destinations)
            if execution.turnaround_s != forecasts[destinations]:
                raise RuntimeError("route forecasts differ from native execution")
            self.outcomes[early] = execution
        self.local_only = self.replay(()).local_wait_s

    def sites(self):
        return [
            KnownDurationSite(profile, self.local[name])
            for name, profile in self.profiles.items()
        ]

    def forecast_routes(self):
        sites = self.sites()
        for site in sites:
            site.advance_to(TICK)
            if (
                site.sim.get_available_nodes() != 0
                or site.sim.get_active_job_count() < 1
            ):
                raise RuntimeError(
                    "each native queue must have running and waiting work"
                )
        forecasts = {}
        for route in product(self.profiles, repeat=len(self.jobs)):
            times = [None] * len(self.jobs)
            for site in sites:
                indices = [
                    i for i, name in enumerate(route) if name == site.profile.name
                ]
                group = [self.jobs[i] for i in indices]
                for i, j, start in zip(
                    indices, group, site.quote_starts(TICK, group), strict=True
                ):
                    times[i] = start + execution_seconds(j, site.profile) - j.submit_s
            forecasts[route] = tuple(times)
        return forecasts

    def replay(self, destinations):
        sites = self.sites()
        by_name = {s.profile.name: s for s in sites}
        jobs = self.jobs if destinations else []
        assignment = {
            j.job_id: by_name[name] for j, name in zip(jobs, destinations, strict=True)
        }
        rows = run(
            jobs,
            sites,
            until_s=TICK + 1,
            dispatch="window-joint",
            choose=lambda batch, platforms, now: assignment,
        )
        waits = []
        for site in sites:
            (probe,) = (
                r
                for r in site.background_outcomes
                if r.job_id == f"probe-{site.profile.name}"
            )
            waits.append(probe.start_s - probe.submit_s)
        if any(r.admitted_s != TICK for r in rows):
            raise RuntimeError("missing admission or wrong clearing time")
        return Execution(
            tuple(r.finish_s - r.submit_s for r in rows),
            tuple(waits),
            tuple(r.platform for r in rows),
        )
