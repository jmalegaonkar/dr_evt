"""Command-line entry point for the guaranteed study study."""

from .replay.guaranteed import Schedule, replay_guaranteed as simulate
from .studies.guaranteed_study import main, metrics, paired, summarize
from .studies.reporting import p95

__all__ = ["Schedule", "main", "metrics", "p95", "paired", "simulate", "summarize"]


if __name__ == "__main__":
    main()
