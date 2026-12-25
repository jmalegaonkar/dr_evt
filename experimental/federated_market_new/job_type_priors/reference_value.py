"""Private value at zero wait on a job's reference machine."""

from dataclasses import dataclass
from math import exp, isfinite, log
from random import Random

from .model import ResourceDemand


# Calibrate the draw to the smallest and largest platform costs per core-hour.
MIN_VALUE_PER_CORE_HOUR = 0.25 * 0.0032
MAX_VALUE_PER_CORE_HOUR = 10 * 0.1426


@dataclass(frozen=True)
class ReferenceValueRate:
    """One job's private rate in credits per reference core-hour."""

    per_core_hour: float
    reference_cores_per_node: int

    def __post_init__(self) -> None:
        if not isfinite(self.per_core_hour) or self.per_core_hour < 0:
            raise ValueError("value per core-hour must be finite and nonnegative")
        cores = self.reference_cores_per_node
        if type(cores) is not int or cores < 1:
            raise ValueError("reference cores per node must be a positive integer")

    @classmethod
    def sample_for_job(
        cls, job_id: str, *, reference_cores_per_node: int, seed: int = 0
    ) -> "ReferenceValueRate":
        """Draw a reproducible log-uniform rate using a source-qualified job ID."""
        if not job_id:
            raise ValueError("sampling a reference value requires a job ID")
        rng = Random(f"reference-value-per-core-hour/{seed}/{job_id}")
        log_rate = rng.uniform(
            log(MIN_VALUE_PER_CORE_HOUR), log(MAX_VALUE_PER_CORE_HOUR)
        )
        return cls(exp(log_rate), reference_cores_per_node)

    @property
    def a_star(self) -> float:
        """Value per reference node-hour in the utility equation."""
        return self.per_core_hour * self.reference_cores_per_node

    def zero_wait_reference_value(self, demand: ResourceDemand) -> float:
        """Gross credits for completion after one reference runtime with zero wait."""
        return self.a_star * demand.reference_node_hours

    def completion_value(
        self, demand: ResourceDemand, *, turnaround_s: float, patience_s: float
    ) -> float:
        """Discount the reference-run value by extra elapsed time in patience intervals."""
        if not isfinite(turnaround_s) or turnaround_s < 0 or not patience_s > 0:
            raise ValueError("turnaround must be finite and nonnegative and patience positive")
        return self.zero_wait_reference_value(demand) * exp(
            (demand.reference_runtime_s - turnaround_s) / patience_s
        )
