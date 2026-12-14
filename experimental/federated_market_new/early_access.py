"""Compare queue routes offering two forecast completion times per job."""

from dataclasses import dataclass
from math import isfinite


@dataclass(frozen=True)
class Award:
    early: frozenset
    premiums: tuple

    def incremental_utility(self, job, value_gain):
        """Utility relative to the same job's later completion at the base tariff."""
        return (value_gain if job in self.early else 0.0) - self.premiums[job]


def _award(order, early_count, prices):
    if not 0 <= early_count <= len(order):
        raise ValueError("invalid number of early completions")
    early = frozenset(order[:early_count])
    premiums = tuple(
        price if i in early and early_count < len(order) else 0.0
        for i, price in enumerate(prices)
    )
    return Award(early, premiums)


def priority_class(flags, early_count, price):
    """Serve opt-ins first in FIFO order. Charge expedited winners the posted premium."""
    if price < 0 or not isfinite(price):
        raise ValueError("premium must be finite and nonnegative")
    order = sorted(range(len(flags)), key=lambda i: not flags[i])
    return _award(order, early_count, [price if flag else 0.0 for flag in flags])


def early_auction(bids, early_count):
    """Unit-demand multi-unit Vickrey auction for a native-feasible early finish."""
    if any(b < 0 or not isfinite(b) for b in bids):
        raise ValueError("incremental bids must be finite and nonnegative")
    order = sorted(range(len(bids)), key=lambda i: -bids[i])
    cutoff = bids[order[early_count]] if 0 <= early_count < len(order) else 0.0
    return _award(order, early_count, [cutoff] * len(bids))
