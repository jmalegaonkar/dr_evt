"""Command-line entry point for the trace timing study."""

from .queues.snapshot import KnownDurationSite
from .replay.optional import deadlines, replay_optional as simulate
from .replay.recorded import (
    DAY,
    TRACE_DIR,
    TRACE_STEMS as FILES,
    load_workload as workload,
)
from .studies.reporting import write_table
from .studies.trace_timing import main, source_routes, summarize

__all__ = [
    "DAY",
    "FILES",
    "KnownDurationSite",
    "TRACE_DIR",
    "deadlines",
    "main",
    "simulate",
    "source_routes",
    "summarize",
    "workload",
    "write_table",
]


if __name__ == "__main__":
    main()
