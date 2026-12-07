"""Forecast a recorded queue by reconstructing running releases and pending jobs."""

from collections import deque
from itertools import groupby

import dr_evt

from .native import Site


class KnownDurationSite(Site):
    """Forecast FCFS/EASY from current releases and pending jobs with exact durations."""

    def __init__(self, profile, background=()):
        super().__init__(profile)
        if any(not profile.fits(j) for j in background):
            raise ValueError(f"background job exceeds the {profile.name} share")
        self._background = deque(
            (t, list(group))
            for t, group in groupby(background, key=lambda j: j.submit_s)
        )
        self._background_ids = {j.job_id for j in background}
        self.background_outcomes = []
        self._pending = []
        self._cursor = 0
        self._state = None

    def advance_to(self, now):
        while self._background and self._background[0][0] <= now:
            t, jobs = self._background.popleft()
            self.sim.advance_to(t)
            self.admit(t, jobs)
        self.sim.advance_to(now)

    def outcomes(self, cutoff):
        self.advance_to(cutoff)
        if self._background:
            raise ValueError("some background arrivals fall after the admission cutoff")
        rows = super().outcomes(cutoff)
        self.background_outcomes = [r for r in rows if r.job_id in self._background_ids]
        return rows

    def quote_starts(self, now, jobs):
        if not jobs or self._can_start_together(jobs):
            return [now] * len(jobs)
        state = now, len(self.admissions)
        if self._state != state:
            window = self.sim.get_backfill_window()
            running = [
                dr_evt.JobAppendRequest(
                    now, r.nodes_released, "1", int(r.time) - now, int(r.time) - now
                )
                for r in window.releases
            ]
            if self.sim.get_active_job_count():
                candidates = self._pending + self.admissions[self._cursor :]
                statuses = self.sim.get_job_statuses([key for _, _, key in candidates])
                self._pending = [
                    entry
                    for entry, status in zip(candidates, statuses, strict=True)
                    if status.state == dr_evt.JobState.PENDING
                ]
            else:
                self._pending = []
            if len(self._pending) != self.sim.get_active_job_count():
                raise RuntimeError("missing pending jobs from native queue")
            self._cursor = len(self.admissions)
            self._initial = running + self._requests(
                now, [j for j, _, _ in self._pending]
            )
            self._bound = sum(r.limit_time for r in self._initial)
            self._state = state
        shadow = self._new_queue()
        requests = self._requests(now, jobs)
        ids = shadow.append_jobs(self._initial + requests)[-len(jobs) :]
        shadow.advance_to(now + self._bound + sum(r.limit_time for r in requests))
        return [int(s.start_time) for s in shadow.get_job_statuses(ids)]
