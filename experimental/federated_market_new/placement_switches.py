"""Command-line entry point for the placement switches study."""

from .studies.placement_switches import classify, main, replay, summarize

__all__ = ["classify", "main", "replay", "summarize"]


if __name__ == "__main__":
    main()
