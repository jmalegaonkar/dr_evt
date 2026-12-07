"""Command-line entry point for the compare study."""

from .replay.synthetic import PILOT_PROFILES as PROFILES, bid_workload as workload
from .studies.compare import main, mentor_dispatch, simulate
from .studies.reporting import bootstrap_interval as interval

__all__ = ["PROFILES", "interval", "main", "mentor_dispatch", "simulate", "workload"]


if __name__ == "__main__":
    main()
