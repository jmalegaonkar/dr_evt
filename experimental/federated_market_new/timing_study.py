"""Command-line entry point for the timing study study."""

from .market import DISPATCH_MODES as MODES
from .replay.synthetic import timing_workload
from .studies.reporting import MINUTES_BY_RATE
from .studies.timing_study import main, replay, replay_fifo

__all__ = [
    "MINUTES_BY_RATE",
    "MODES",
    "main",
    "replay",
    "replay_fifo",
    "timing_workload",
]


if __name__ == "__main__":
    main()
