"""A job's resource demand and private completion value."""

from dataclasses import dataclass, field
from enum import Enum
from math import exp, isfinite


class CompletionCurve(Enum):
    """The three ways a job's value can depend on elapsed completion time."""

    LINEAR = 1
    EXPONENTIAL = 2
    CUTOFF = 3

    def retention(self, completion_s: float, patience_s: float) -> float:
        """Return the fraction of instantaneous value retained at completion."""
        if not isfinite(completion_s) or completion_s < 0:
            raise ValueError("completion time must be finite and nonnegative")
        if not isfinite(patience_s) or patience_s <= 0:
            raise ValueError("patience must be finite and positive")
        if self is CompletionCurve.LINEAR:
            return max(0.0, 1.0 - completion_s / patience_s)
        if self is CompletionCurve.EXPONENTIAL:
            return exp(-completion_s / patience_s)
        # A job with a hard cutoff keeps its full value until the deadline.
        return 1.0 if completion_s < patience_s else 0.0


@dataclass(frozen=True)
class ResourceDemand:
    """Node count and runtime expressed on a common reference machine."""

    num_nodes: int
    reference_runtime_s: float
    source_trace: str = field(default="", compare=False)

    def __post_init__(self) -> None:
        if type(self.num_nodes) is not int or self.num_nodes < 1:
            raise ValueError("node count must be a positive integer")
        if not isfinite(self.reference_runtime_s) or self.reference_runtime_s <= 0:
            raise ValueError("reference runtime must be finite and positive")

    @property
    def reference_node_hours(self) -> float:
        return self.num_nodes * (self.reference_runtime_s / 3600)


@dataclass(frozen=True)
class JobType:
    """A sampled type with a total baseline value and patience in seconds."""

    demand: ResourceDemand
    requires_gpu: bool
    baseline_value: float
    patience_s: float
    curve: CompletionCurve

    def __post_init__(self) -> None:
        if not isfinite(self.baseline_value) or self.baseline_value < 0:
            raise ValueError("baseline value must be finite and nonnegative")
        if not isfinite(self.patience_s) or self.patience_s <= 0:
            raise ValueError("patience must be finite and positive")

    def hardware_compatible(self, *, has_gpu: bool) -> bool:
        """CPU jobs can run on either machine type. GPU jobs require a GPU."""
        return has_gpu or not self.requires_gpu

    def completion_value(self, completion_s: float, *, has_gpu: bool) -> float:
        """Return gross value on a machine at the given elapsed completion time."""
        retention = self.curve.retention(completion_s, self.patience_s)
        if not self.hardware_compatible(has_gpu=has_gpu):
            return 0.0
        return self.baseline_value * retention

    def utility(
        self,
        *,
        has_gpu: bool,
        wait_s: float,
        runtime_s: float,
        price_per_node_hour: float,
    ) -> float:
        """Subtract the charge for actual local runtime from completion value."""
        if not self.hardware_compatible(has_gpu=has_gpu):
            raise ValueError("cannot assign a GPU job to a CPU-only machine")
        if not isfinite(wait_s) or wait_s < 0:
            raise ValueError("wait time must be finite and nonnegative")
        if not isfinite(runtime_s) or runtime_s <= 0:
            raise ValueError("local runtime must be finite and positive")
        if not isfinite(price_per_node_hour):
            raise ValueError("price per node-hour must be finite")
        value = self.completion_value(wait_s + runtime_s, has_gpu=has_gpu)
        local_node_hours = self.demand.num_nodes * (runtime_s / 3600)
        return value - price_per_node_hour * local_node_hours
