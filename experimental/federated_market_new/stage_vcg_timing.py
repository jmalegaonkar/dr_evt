"""Command-line entry point for the stage vcg timing study."""

from .studies.stage_vcg_timing import main, summarize

__all__ = ["main", "summarize"]


if __name__ == "__main__":
    main()
