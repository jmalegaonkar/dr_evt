"""Command-line entry point for the stage vcg study study."""

from .studies.stage_vcg_study import compare, main

__all__ = ["compare", "main"]


if __name__ == "__main__":
    main()
