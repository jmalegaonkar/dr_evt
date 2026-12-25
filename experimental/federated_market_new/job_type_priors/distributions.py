"""Read job sizes and runtimes from traces, and sample user preferences."""

from dataclasses import dataclass
from math import exp, isfinite, log
from pathlib import Path
from random import Random

from ..platforms import PROFILES
from ..replay.traces import read_lc
from .model import CompletionCurve, ResourceDemand


def platform_value_ranges(costs: dict[str, float], *, shared: bool):
    """Log-uniform support per platform, in credits per allocated core-hour."""
    if not costs or any(not isfinite(cost) or cost <= 0 for cost in costs.values()):
        raise ValueError("platform costs must be finite and positive")
    if shared:
        bounds = (0.5 * min(costs.values()), 10 * max(costs.values()))
        return dict.fromkeys(costs, bounds)
    return {name: (0.5 * cost, 10 * cost) for name, cost in costs.items()}


def sample_platform_value(job_id, platform, bounds, *, seed):
    """Use the same log-uniform percentile for a job and site in both experiments."""
    lower, upper = bounds
    rng = Random(f"truthful-platform-rate/{seed}/{job_id}/{platform}")
    return exp(rng.uniform(log(lower), log(upper)))


@dataclass(frozen=True)
class EmpiricalDemand:
    """Resample paired node counts and runtimes with replacement."""

    observations: tuple[ResourceDemand, ...]

    def __post_init__(self) -> None:
        observations = tuple(self.observations)
        if not observations:
            raise ValueError("at least one resource observation is required")
        object.__setattr__(self, "observations", observations)

    @classmethod
    def from_lc_trace(
        cls, path: str | Path, *, source_speed: float = 1.0
    ) -> "EmpiricalDemand":
        """Use completed runs and express their runtimes on the reference machine."""
        path = Path(path)
        observations = []
        for row in read_lc("reference", path, completed_only=True):
            if row.nodes is None or row.nodes <= 0:
                continue
            if row.runtime is None or row.runtime <= 0:
                continue
            reference_runtime_s = row.runtime * source_speed
            demand = ResourceDemand(row.nodes, reference_runtime_s, path.name)
            observations.append(demand)
        if not observations:
            raise ValueError(f"{path}: no completed jobs with positive nodes and time")
        return cls(tuple(observations))

    def sample(self, rng: Random) -> ResourceDemand:
        return rng.choice(self.observations)


def load_trace_demands(path: Path) -> list[EmpiricalDemand]:
    """Keep a separate sampling pool for each LC CSV in the trace directory."""
    if not path.is_dir():
        return [EmpiricalDemand.from_lc_trace(path)]

    pools = []
    for trace in sorted(path.glob("*.csv")):
        platform_name = trace.stem.split("_", 1)[0]
        if platform_name == "tuo":
            platform_name = "tuolumne"
        if platform_name not in PROFILES:
            raise ValueError(f"{trace}: unknown source platform for runtime conversion")
        source_speed = PROFILES[platform_name].speed["cpu"]
        pools.append(EmpiricalDemand.from_lc_trace(trace, source_speed=source_speed))
    if not pools:
        raise ValueError(f"{path}: no LC trace CSV files")
    return pools


@dataclass(frozen=True)
class ScaledBeta:
    """Sample uniformly between two bounds by default (beta shapes both 1)."""

    lower: float
    upper: float
    alpha: float = 1.0
    beta: float = 1.0

    def __post_init__(self) -> None:
        if not all(isfinite(bound) for bound in (self.lower, self.upper)):
            raise ValueError("beta bounds must be finite")
        if self.upper < self.lower or not isfinite(self.upper - self.lower):
            raise ValueError("beta bounds must define an ordered, finite interval")
        if any(not isfinite(shape) or shape <= 0 for shape in (self.alpha, self.beta)):
            raise ValueError("beta shape parameters must be finite and positive")

    def sample(self, rng: Random) -> float:
        draw = rng.betavariate(self.alpha, self.beta)
        return self.lower + (self.upper - self.lower) * draw


@dataclass(frozen=True)
class IndependentValueAndPatience:
    """Draw a value and a patience time independently for each job."""

    value: ScaledBeta
    patience_s: ScaledBeta

    def __post_init__(self) -> None:
        if self.value.lower < 0:
            raise ValueError("value support must be nonnegative")
        if self.patience_s.lower <= 0:
            raise ValueError("patience support must be positive")

    def __call__(
        self,
        rng: Random,
        _curve: CompletionCurve,
        _demand: ResourceDemand,
        _requires_gpu: bool,
    ) -> tuple[float, float]:
        value = self.value.sample(rng)
        patience_s = self.patience_s.sample(rng)
        return value, patience_s
