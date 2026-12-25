################################################################################
#         Copyright 2023 Lawrence Livermore National Security, LLC             #
#         See the top-level LICENSE file for details.                          #
#                                                                              #
#         SPDX-License-Identifier: MIT                                         #
################################################################################

"""LLNL machine profiles used by the federation and their direct simulation API."""

import math
from collections.abc import Mapping
from dataclasses import dataclass
from fractions import Fraction
from functools import lru_cache
from numbers import Real
from pathlib import Path

from .jobs import Job

# Statistics available through the profile's direct simulation API.
# The federation wraps each profile in queues.native.Site to track queued admissions.
_STATISTIC_FIELDS = ("jobs_completed", "utilization", "makespan")


@lru_cache(maxsize=256)
def _duration_ratio(source_speed, destination_speed):
    """Convert the configured decimal speed factors without rounding at an integer second."""
    return (Fraction(str(source_speed)) / Fraction(str(destination_speed))).as_integer_ratio()


@dataclass(frozen=True)
class CoreHourTariff:
    """Charge for every allocated CPU core during a whole-node execution."""

    per_core_hour: float
    cores_per_node: int

    def __post_init__(self):
        if not math.isfinite(self.per_core_hour) or self.per_core_hour < 0:
            raise ValueError("core-hour price must be finite and nonnegative")
        if type(self.cores_per_node) is not int or self.cores_per_node < 1:
            raise ValueError("cores per node must be a positive integer")

    @property
    def per_node_hour(self):
        return self.per_core_hour * self.cores_per_node


class Platform:
    """One real machine, exposing a share of itself as a dr_evt simulation."""

    name: str
    total_nodes: int
    price_per_node_hour: float
    hardware: frozenset[str]
    speed: dict[str, float]

    def __init__(
        self,
        work_dir: str | Path,
        share: float = 1.0,
        *,
        execution_tariff: CoreHourTariff | None = None,
    ) -> None:
        """Set the exposed share; the dr_evt simulation starts on first use."""
        if (
            isinstance(share, bool)
            or not isinstance(share, Real)
            or not 0 <= share <= 1
        ):
            raise ValueError("share must be a number in [0, 1]")
        self.share = float(share)
        self.execution_tariff = execution_tariff
        if execution_tariff is not None:
            self.price_per_node_hour = execution_tariff.per_node_hour
        self.exposed_nodes = round(self.total_nodes * self.share)
        self._work_dir = Path(work_dir).resolve()
        self._simulation = None
        self._last_time_s = 0

    def _started(self):
        # Training reads only a platform's facts, so dr_evt loads when a market runs.
        if self._simulation is None:
            import dr_evt

            self._work_dir.mkdir(parents=True, exist_ok=True)
            header = self._work_dir / f"{self.name}.csv"
            header.write_text(
                "job_submit_time,num_nodes,q_id,time_limit\n", encoding="utf-8"
            )
            params = dr_evt.SimParams()
            params.infile = str(header)
            params.total_nodes = self.exposed_nodes
            params.trace_format = "simple"
            params.timestamp_format = "epoch"
            # Jobs plan with their limit and hold their nodes for the run they carry.
            params.run_time_mode = dr_evt.RunTimeMode.ACTUAL
            params.backfill_policy = dr_evt.BackfillPolicy.EASY
            params.priority_policy = dr_evt.PriorityPolicy.FCFS
            # The simulation reads its parameters by reference: keep them alive.
            self._params = params
            self._dr_evt = dr_evt
            self._simulation = dr_evt.Simulation(params)
        return self._simulation

    def fits(self, job) -> bool:
        """Return whether a job's hardware and node demand fit this platform."""
        return job.requires <= self.hardware and job.num_nodes <= self.exposed_nodes

    def job_speed(self, job) -> float:
        """Return speed relative to the machine used to express the job's durations."""
        hardware = "gpu" if "gpu" in job.requires else "cpu"
        return self.speed[hardware] / job.reference_speed

    def run_time(self, job) -> int:
        """Return the integer time this job asks for: its limit at this speed."""
        return self.local_seconds(job, job.limit_s)

    def local_seconds(self, job, source_seconds: int) -> int:
        """Round source duration up once after converting to destination seconds."""
        mode = "gpu" if "gpu" in job.requires else "cpu"
        num, den = _duration_ratio(job.reference_speed, self.speed[mode])
        return max(1, (source_seconds * num + den - 1) // den)

    def hold_time(self, job) -> int:
        """Return the integer time this job holds nodes: its real run when it carries
        one, never past its limit."""
        return execution_seconds(job, self)

    def cost(self, job) -> float:
        """Bill local execution under a core tariff, or the legacy reserved time."""
        if self.execution_tariff is not None:
            hourly_charge = self.price_per_node_hour * job.num_nodes
            return hourly_charge * execution_seconds(job, self) / 3600
        return (
            self.price_per_node_hour
            * job.num_nodes
            * job.limit_s
            / self.job_speed(job)
            / 3600
        )

    def advance_to(self, time_s: int) -> None:
        """Advance the simulation to a nondecreasing integer time."""
        if isinstance(time_s, bool) or not isinstance(time_s, int):
            raise ValueError("advance time must be an integer")
        if time_s < self._last_time_s:
            raise ValueError("advance time cannot move backwards")
        self._started().advance_to(time_s)
        self._last_time_s = time_s

    def free_nodes(self) -> int:
        """Return the number of nodes currently available."""
        return int(self._started().get_available_nodes())

    def waiting(self) -> int:
        """Return the number of jobs waiting for scheduler placement."""
        return int(self._started().get_active_job_count())

    def submit(self, jobs, time_s: int) -> None:
        """Submit jobs at one time, in their given order."""
        simulation = self._started()
        requests = [
            self._dr_evt.JobAppendRequest(
                time_s, job.num_nodes, "1", self.run_time(job), self.hold_time(job)
            )
            for job in jobs
        ]
        if requests:
            simulation.append_jobs(requests)

    def statistics(self) -> dict[str, float]:
        """Return the simulation's completed jobs, utilization and makespan."""
        statistics = self._started().get_statistics()
        return {field: float(getattr(statistics, field)) for field in _STATISTIC_FIELDS}


def execution_seconds(job: Job, profile: Platform) -> int:
    """Scale the observed runtime by site speed and cap it at the requested limit."""
    limit = profile.run_time(job)
    if job.runtime_s is None:
        return limit
    return min(limit, profile.local_seconds(job, job.runtime_s))


# Speeds were derived on 2026-09-28 from ranks == 1 rows by removing the
# "(via quartz)" marks, taking each platform column's median relative run time,
# and using its reciprocal. The sample has 635 rows across 8 applications.
# Corona has no matrix row and uses 1.0. Dane's CPU values are bimodal, so its
# median-based speed is sensitive to the aggregation rule.
#
# Node counts: Corona's and Tuolumne's are LLNL's published numbers. Tioga's page
# lists 24 compute nodes; it keeps 32 until its size is confirmed. Posted prices per
# node-hour, like Dane's and Matrix's node counts, were set on 2026-09-28.


class Corona(Platform):
    """The Corona GPU platform profile."""

    name = "corona"
    total_nodes = 121
    price_per_node_hour = 1.5
    hardware = frozenset({"cpu", "gpu"})
    speed = {"cpu": 1.0, "gpu": 1.0}


class Dane(Platform):
    """The Dane CPU platform profile."""

    name = "dane"
    total_nodes = 1544
    price_per_node_hour = 0.18
    hardware = frozenset({"cpu"})
    speed = {"cpu": 0.861}


class Matrix(Platform):
    """The Matrix GPU platform profile."""

    name = "matrix"
    total_nodes = 30
    price_per_node_hour = 1.6
    hardware = frozenset({"cpu", "gpu"})
    speed = {"cpu": 2.574, "gpu": 3.695}


class Tioga(Platform):
    """The Tioga GPU platform profile."""

    name = "tioga"
    total_nodes = 32
    price_per_node_hour = 2.7
    hardware = frozenset({"cpu", "gpu"})
    speed = {"cpu": 1.594, "gpu": 7.042}


class Tuolumne(Platform):
    """The Tuolumne GPU platform profile."""

    name = "tuolumne"
    total_nodes = 1152
    price_per_node_hour = 0.19
    hardware = frozenset({"cpu", "gpu"})
    speed = {"cpu": 1.401, "gpu": 3.313}


PLATFORMS = (Corona, Dane, Matrix, Tioga, Tuolumne)
DEFAULT_FEDERATION = ("corona", "dane", "matrix", "tioga", "tuolumne")
PROFILES = {profile.name: profile for profile in PLATFORMS}

# User-supplied rates per local CPU core-hour. Counts are for exclusive whole nodes.
LC_CORE_HOUR_TARIFFS = {
    "tioga": CoreHourTariff(0.1203, 64),
    "tuolumne": CoreHourTariff(0.0079, 96),
    "corona": CoreHourTariff(0.0607, 48),
    "matrix": CoreHourTariff(0.0649, 112),
    "dane": CoreHourTariff(0.0057, 112),
}


def federation(
    work_dir, share=1.0, names=DEFAULT_FEDERATION, *, execution_tariffs=None
) -> dict[str, Platform]:
    """Build the selected named platforms in the requested order."""
    root = Path(work_dir)
    mapped = isinstance(share, Mapping)
    profiles = {}
    for name in names:
        if name not in PROFILES:
            raise ValueError(f"unknown platform {name!r}")
        if execution_tariffs is not None and name not in execution_tariffs:
            raise ValueError(f"missing execution tariff for {name!r}")
        profiles[name] = PROFILES[name](
            root / name,
            share.get(name, 1.0) if mapped else share,
            execution_tariff=None if execution_tariffs is None else execution_tariffs[name],
        )
    return profiles
