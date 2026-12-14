"""Compare urgency flags, posted premiums and bids for physically feasible queue routes."""

import argparse
from collections import defaultdict
from dataclasses import dataclass
from math import floor, inf, sqrt
from pathlib import Path
from random import Random
from statistics import fmean, stdev

from scipy.stats import t

from ..early_access import early_auction, priority_class
from ..replay.early_finishes import QueuedWindow
from .reporting import write_table

SIZE = 8
FAMILIES = ("equal", "stable_groups", "shifting_groups", "mixed_patience")
EPS = 1e-9


@dataclass(frozen=True)
class Demand:
    late_values: tuple
    gains: tuple


def demand(family, split, seed, draw, window):
    """Private types vary independently of the public queues and FIFO order."""
    rng = Random(f"queue-competition/{split}/{seed}/{draw}")
    half_lives = [30] * SIZE
    if family == "mixed_patience":
        half_lives = rng.choices((3, 10, 120, inf), k=SIZE)
        bases = [rng.uniform(8, 80) for _ in range(SIZE)]
    else:
        shift = 10 if family == "shifting_groups" and rng.random() < 0.5 else 0
        if family == "equal":
            gains = [6] * SIZE
        else:
            gains = [2 + shift] * (SIZE // 2) + [10 + shift] * (SIZE // 2)
        rng.shuffle(gains)
        decay_gap = 2 ** (-window.early_s / 1800) - 2 ** (-window.late_s / 1800)
        bases = [gain / decay_gap for gain in gains]
    early = [a * 2 ** (-window.early_s / (60 * h)) for a, h in zip(bases, half_lives)]
    late = [a * 2 ** (-window.late_s / (60 * h)) for a, h in zip(bases, half_lives)]
    return Demand(tuple(late), tuple(e - l for e, l in zip(early, late)))


def fit_price(training, count):
    """Select the best cent-denominated premium on independent training windows."""
    # A group's allocation changes only as the premium passes one of its own values.
    changes = defaultdict(float)
    for market in training:
        gains = market.gains
        previous = sum(gains[:count])  # all opt in at zero
        for cents in sorted({floor(100 * v) + 1 for v in gains}):
            premium = cents / 100
            flags = [v >= premium for v in gains]
            award = priority_class(flags, count, premium)
            current = sum(gains[i] for i in award.early)
            changes[premium] += current - previous
            previous = current
    best_price = best_gain = cumulative = 0.0
    for premium, change in sorted(changes.items()):
        cumulative += change
        if cumulative > best_gain + EPS:
            best_gain, best_price = cumulative, premium
    return best_price


def posted_responses(flags, gains, count, price):
    """Apply strict, unilateral utility improvements in FIFO order until stable."""
    flags = list(flags)
    visited = set()
    while tuple(flags) not in visited:
        visited.add(tuple(flags))
        changed = False
        for i, value in enumerate(gains):
            before = priority_class(flags, count, price).incremental_utility(i, value)
            flags[i] = not flags[i]
            after = priority_class(flags, count, price).incremental_utility(i, value)
            if after > before + EPS:
                changed = True
            else:
                flags[i] = not flags[i]
        if not changed:
            return tuple(flags)
    raise RuntimeError("posted responses cycled")


def measure(window, market, rule, reports, price):
    gains = market.gains
    count = window.early_count
    auction = rule == "auction"
    premium = price if rule.startswith("posted") else 0.0

    def clear(messages):
        if auction:
            return early_auction(messages, count)
        return priority_class(messages, count, premium)

    award = clear(reports)
    actual = window.outcomes[award.early]
    gross = [
        late + (gain if elapsed == window.early_s else 0.0)
        for late, gain, elapsed in zip(
            market.late_values, gains, actual.turnaround_s, strict=True
        )
    ]
    best_gains, peer_delays = [], []
    for i, value in enumerate(gains):
        before = award.incremental_utility(i, value)
        best_gain, delay = 0.0, 0.0
        # Any winning monetary report has the same bill against fixed rivals.
        alternatives = (0.0, max(gains) + 1) if auction else (not reports[i],)
        for message in alternatives:
            altered = list(reports)
            altered[i] = message
            alternative = clear(altered)
            delta = alternative.incremental_utility(i, value) - before
            if delta > best_gain + EPS:
                best_gain = delta
                other_turn = window.outcomes[alternative.early].turnaround_s
                delay = (
                    sum(
                        max(0, new - old)
                        for j, (new, old) in enumerate(
                            zip(other_turn, actual.turnaround_s)
                        )
                        if j != i
                    )
                    / 60
                )
        best_gains.append(best_gain)
        peer_delays.append(delay)

    bill = window.tariff + fmean(award.premiums)
    return dict(
        gross=fmean(gross),
        bill=bill,
        utility=fmean(gross) - bill,
        turnaround_min=fmean(actual.turnaround_s) / 60,
        local_probe_wait_min=fmean(actual.local_wait_s) / 60,
        added_local_wait_min=(fmean(actual.local_wait_s) - fmean(window.local_only))
        / 60,
        profitable_fraction=fmean(g > EPS for g in best_gains),
        best_gain=fmean(best_gains),
        peer_delay_per_target_min=fmean(peer_delays),
        above_tariff_fraction=fmean(p > EPS for p in award.premiums),
        sent_to_a=fmean(name == "A" for name in actual.destinations),
    )


def study(train_seeds, test_seeds, draws):
    arms, prices, paired = [], [], []
    for local_width in (1, 4, 8):
        window = QueuedWindow(SIZE, local_width)
        count = window.early_count
        for family in FAMILIES:
            training = [
                demand(family, "train", s, d, window)
                for s in range(train_seeds)
                for d in range(draws)
            ]
            price = fit_price(training, count)
            prices.append(
                dict(
                    family=family,
                    earlier_finishes=count,
                    price=price,
                    training_windows=len(training),
                    verified_routes=len(window.outcomes),
                )
            )
            deltas = defaultdict(list)
            for seed in range(test_seeds):
                metrics = defaultdict(list)
                for draw in range(draws):
                    market = demand(family, "test", seed, draw, window)
                    flags = tuple(v >= price for v in market.gains)
                    stable = posted_responses(flags, market.gains, count, price)
                    policies = (
                        ("free_candid", flags),
                        ("free_all_urgent", [True] * SIZE),
                        ("posted_cutoff", flags),
                        ("posted_response", stable),
                        ("auction", market.gains),
                    )
                    for rule, reports in policies:
                        row = measure(window, market, rule, reports, price)
                        if rule in ("free_all_urgent", "posted_response", "auction"):
                            if row["profitable_fraction"]:
                                raise RuntimeError(f"profitable deviation in {rule}")
                        metrics[rule].append(row)
                means = {}
                for rule, rows in metrics.items():
                    means[rule] = {k: fmean(r[k] for r in rows) for k in rows[0]}
                    arms.append(
                        dict(
                            family=family,
                            earlier_finishes=count,
                            seed=seed,
                            rule=rule,
                            windows=draws,
                            jobs=draws * SIZE,
                            **means[rule],
                        )
                    )
                for control in ("posted_response", "free_all_urgent"):
                    deltas[control].append(
                        means["auction"]["gross"] - means[control]["gross"]
                    )
            for control, differences in deltas.items():
                avg = fmean(differences)
                margin = (
                    t.ppf(0.975, test_seeds - 1) * stdev(differences) / sqrt(test_seeds)
                )
                paired.append(
                    dict(
                        family=family,
                        earlier_finishes=count,
                        after="auction",
                        before=control,
                        test_seeds=test_seeds,
                        gross_delta=avg,
                        ci_low=avg - margin,
                        ci_high=avg + margin,
                    )
                )
    return arms, prices, paired


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--train-seeds", type=int, default=8)
    parser.add_argument("--test-seeds", type=int, default=16)
    parser.add_argument("--windows-per-seed", type=int, default=32)
    parser.add_argument("--out", type=Path, required=True)
    args = parser.parse_args()
    if min(args.train_seeds, args.windows_per_seed) < 1 or args.test_seeds < 2:
        parser.error("use positive counts and at least two independent test seeds")
    tables = study(args.train_seeds, args.test_seeds, args.windows_per_seed)
    args.out.mkdir(parents=True, exist_ok=True)
    for name, rows in zip(("arms", "prices", "paired"), tables, strict=True):
        write_table(args.out / f"{name}.csv", rows)


if __name__ == "__main__":
    main()
