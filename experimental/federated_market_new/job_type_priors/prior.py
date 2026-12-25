"""Build a population from traces and draw each job's private preferences."""

from collections.abc import Callable
from dataclasses import dataclass
from math import isclose
from pathlib import Path
from random import Random

from .distributions import (
    EmpiricalDemand,
    IndependentValueAndPatience,
    ScaledBeta,
    load_trace_demands,
)
from .model import CompletionCurve, JobType, ResourceDemand

def build_population(
    trace_path: str | Path,
    count: int,
    *,
    rate_range: tuple[float, float],
    patience_range_s: tuple[float, float],
    seed: int = 0,
) -> list[JobType]:
    """Build a linear-decay population, drawing equal numbers from each trace."""
    if count < 0:
        raise ValueError("job count must be nonnegative")
    traces = load_trace_demands(Path(trace_path))
    rng = Random(seed)

    # Give every file the same quota, then deal out any leftover jobs.
    per_trace, leftover = divmod(count, len(traces))
    quotas = [per_trace] * len(traces)
    for index in rng.sample(range(len(traces)), leftover):
        quotas[index] += 1

    jobs = []
    for trace, quota in zip(traces, quotas, strict=True):
        prior = JobTypePrior.simplified(
            trace, rate_range=rate_range, patience_range_s=patience_range_s
        )
        for _ in range(quota):
            jobs.append(prior.sample(rng))

    if len(traces) > 1:
        rng.shuffle(jobs)
    return jobs


CpuProbability = Callable[[CompletionCurve, ResourceDemand], float]
ValueAndPatience = Callable[
    [Random, CompletionCurve, ResourceDemand, bool], tuple[float, float]
]


@dataclass(frozen=True)
class JobTypePrior:
    """Sample demand, curve, hardware, then the private value and patience.

    Curve probabilities are in linear, exponential, and cutoff order. A custom
    value-and-patience sampler receives the curve, demand, and GPU requirement.
    Its first result is a rate per reference node-hour by default.
    """

    demand: EmpiricalDemand
    value_and_patience: ValueAndPatience
    curve_probabilities: tuple[float, float, float] = (1.0, 0.0, 0.0)
    cpu_probability: float | CpuProbability = 0.5
    value_is_rate: bool = True

    @classmethod
    def simplified(
        cls,
        demand: EmpiricalDemand,
        *,
        rate_range: tuple[float, float],
        patience_range_s: tuple[float, float],
    ) -> "JobTypePrior":
        """Every job loses value linearly. Rate and patience are uniform draws."""
        preferences = IndependentValueAndPatience(
            value=ScaledBeta(*rate_range),
            patience_s=ScaledBeta(*patience_range_s),
        )
        return cls(demand, preferences)

    def sample(self, rng: Random) -> JobType:
        """Draw a trace row, a curve, a hardware requirement, then preferences."""
        return self.sample_for_demand(self.demand.sample(rng), rng)

    def sample_for_demand(self, demand: ResourceDemand, rng: Random) -> JobType:
        """Keep a recorded arrival and its resource demand fixed in a replay."""
        curve = rng.choices(list(CompletionCurve), weights=self.curve_probabilities)[0]
        requires_gpu = self._draw_gpu_requirement(rng, curve, demand)
        value, patience_s = self.value_and_patience(rng, curve, demand, requires_gpu)

        # A rate of $0.50 per node-hour gives a job needing 8 node-hours a $4 value.
        if self.value_is_rate:
            value = value * demand.reference_node_hours
        return JobType(
            demand=demand,
            requires_gpu=requires_gpu,
            baseline_value=value,
            patience_s=patience_s,
            curve=curve,
        )

    def _draw_gpu_requirement(
        self, rng: Random, curve: CompletionCurve, demand: ResourceDemand
    ) -> bool:
        """Use a fair coin in the simplified model or the configured CPU chance."""
        cpu_probability = self.cpu_probability
        if callable(cpu_probability):
            cpu_probability = cpu_probability(curve, demand)
            self._validate_cpu_probability(cpu_probability)
        return rng.random() >= cpu_probability

    def __post_init__(self) -> None:
        probabilities = tuple(self.curve_probabilities)
        if len(probabilities) != len(CompletionCurve):
            raise ValueError("provide one probability for each of the three curves")
        if any(not 0 <= p <= 1 for p in probabilities) or not isclose(
            sum(probabilities), 1.0
        ):
            raise ValueError("curve probabilities must be in [0, 1] and sum to one")
        object.__setattr__(self, "curve_probabilities", probabilities)
        if not callable(self.cpu_probability):
            self._validate_cpu_probability(self.cpu_probability)

    @staticmethod
    def _validate_cpu_probability(probability: float) -> None:
        if not 0 <= probability <= 1:
            raise ValueError("CPU probability must be in [0, 1]")
