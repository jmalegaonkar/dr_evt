"""Joint destination search for a window of jobs."""

from itertools import product
from math import prod

EXACT_LIMIT = 4096


def best_assignment(choices, score, defer, *, initial=None):
    """Search all small assignments, or improve a feasible seed by single-job moves."""
    if prod(map(len, choices)) <= EXACT_LIMIT:
        return max(product(*choices), key=score)
    # Improve a feasible assignment one destination at a time.
    assignment = list(initial) if initial is not None else [defer] * len(choices)
    current = score(assignment)
    while True:
        previous = current
        for i, options in enumerate(choices):
            best = assignment[i]
            for k in options:
                assignment[i] = k
                candidate = score(assignment)
                if candidate > current:
                    best, current = k, candidate
            assignment[i] = best
        if current == previous:
            return assignment
