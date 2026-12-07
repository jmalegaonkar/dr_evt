"""Admit jobs to DR_EVT and forecast starts on an independent copy of the queue."""

from dataclasses import dataclass
from math import ceil
from pathlib import Path

import dr_evt

from federated_market.jobs import Job
from federated_market.platforms import Platform


def execution_seconds(job: Job, profile: Platform) -> int:
    """Scale the observed runtime by site speed and cap it at the requested limit."""
    limit = profile.run_time(job)
    if job.runtime_s is None:
        return limit
    return min(limit, max(1, ceil(job.runtime_s / profile.job_speed(job))))


@dataclass(frozen=True)
class Outcome:
    """Admission, native execution times and final charge for one submission."""

    job_id: str
    submit_s: int
    platform: str | None = None
    admitted_s: int | None = None
    start_s: int | None = None
    finish_s: int | None = None
    charge: float | None = None


class Site:
    """Submit assigned jobs to this site's unbounded native queue."""

    def __init__(self, profile: Platform):
        if profile.exposed_nodes < 1:
            raise ValueError(f"{profile.name}: the selected share contains no nodes")
        self.profile = profile
        # Native simulations keep a reference to their configuration. Live and
        # forecast queues share these parameters but own independent job state.
        self._params = dr_evt.SimParams()
        self._params.infile = str(Path(__file__).with_name("empty_trace.csv"))
        self._params.total_nodes = profile.exposed_nodes
        self._params.trace_format = "simple"
        self._params.timestamp_format = "epoch"
        self._params.run_time_mode = dr_evt.RunTimeMode.ACTUAL
        self._params.backfill_policy = dr_evt.BackfillPolicy.EASY
        self._params.priority_policy = dr_evt.PriorityPolicy.FCFS
        self.sim = self._new_queue()
        self.admissions = []
        self._batches = []
        self._admitted_limits_s = 0

    def _new_queue(self):
        return dr_evt.Simulation(self._params)

    def _can_start_together(self, jobs):
        return (
            self.sim.get_active_job_count() == 0
            and sum(job.num_nodes for job in jobs) <= self.sim.get_available_nodes()
        )

    def _requests(self, now, jobs):
        return [
            dr_evt.JobAppendRequest(
                now,
                job.num_nodes,
                "1",
                self.profile.run_time(job),
                execution_seconds(job, self.profile),
            )
            for job in jobs
        ]

    def advance_to(self, now):
        self.sim.advance_to(now)

    def admit(self, now: int, jobs: list[Job]) -> None:
        requests = self._requests(now, jobs)
        ids = self.sim.append_jobs(requests)
        self.admissions.extend(
            (job, now, key) for job, key in zip(jobs, ids, strict=True)
        )
        self.sim.advance_to(now)
        self._batches.append((now, requests))
        self._admitted_limits_s += sum(req.limit_time for req in requests)

    def quote_starts(self, now: int, jobs: list[Job]) -> list[int]:
        """Forecast this ordered group using public durations and no later arrivals."""
        if self._can_start_together(jobs):
            return [now] * len(jobs)
        # Replay committed batches into a separate native queue. The live queue
        # is unchanged, and each alternative sees the same previously admitted work.
        shadow = self._new_queue()
        for admitted, requests in self._batches:
            shadow.advance_to(admitted)
            shadow.append_jobs(requests)
            shadow.advance_to(admitted)
        shadow.advance_to(now)
        requests = self._requests(now, jobs)
        ids = shadow.append_jobs(requests)
        shadow.advance_to(
            now + self._admitted_limits_s + sum(r.limit_time for r in requests)
        )
        return [int(status.start_time) for status in shadow.get_job_statuses(ids)]

    def outcomes(self, cutoff: int) -> list[Outcome]:
        if not self.admissions:
            return []
        # A serial execution of all admitted limits bounds the time needed to drain.
        self.sim.advance_to(cutoff + self._admitted_limits_s)
        statuses = self.sim.get_job_statuses([key for _, _, key in self.admissions])
        rows = []
        for (job, admitted, _), status in zip(self.admissions, statuses, strict=True):
            if status.state != dr_evt.JobState.COMPLETED:
                raise RuntimeError(f"{job.job_id}: native queue failed to drain")
            rows.append(
                Outcome(
                    job.job_id,
                    job.submit_s,
                    self.profile.name,
                    admitted,
                    int(status.start_time),
                    int(status.end_time),
                    self.profile.cost(job),
                )
            )
        return rows
