"""Summarize the delay-price runs: paired comparisons and charge accuracy.

comparisons.csv pairs two dispatchers on the same stream and urgency draw and
reports the percentage change in total cost. The across-stream interval treats
each stream's mean as one observation. charges.csv sets the delay charged
against the delay caused for the jobs sampled by delay_price_check, for each
dispatcher whose placements were checked.
"""

import argparse
import csv
from math import sqrt
from pathlib import Path
from random import Random
from statistics import fmean, stdev

from .delay_price_check import PRICES
from .reporting import write_table

PAIRS = (
    ("average-free", "fastest"),
    ("average-queued", "average-free"),
    ("average-priced", "average-free"),
    ("average-priced", "fastest"),
    ("bids-free", "average-free"),
    ("bids-queued", "bids-free"),
    ("bids-priced", "bids-free"),
    ("bids-priced", "average-priced"),
    ("bids-priced-vcg", "bids-priced"),
    ("average-history", "average-free"),
    ("bids-history", "bids-free"),
    ("bids-history", "average-history"),
    ("average-foresight", "average-free"),
    ("bids-foresight", "bids-free"),
    ("bids-foresight", "average-foresight"),
)
T_975 = {4: 2.776, 5: 2.571, 9: 2.262}


def read(path):
    with path.open(newline="", encoding="utf-8") as stream:
        return list(csv.DictReader(stream))


def half_width(values):
    return T_975[len(values) - 1] * stdev(values) / sqrt(len(values))


def comparisons(study, rows):
    cost = {
        (r["stream"], float(r["spread"]), int(r["seed"]), r["arm"]): float(r["total_cost"])
        for r in rows
    }
    streams = sorted({key[0] for key in cost})
    out = []
    for spread in sorted({key[1] for key in cost}):
        arms = {key[3] for key in cost if key[1] == spread}
        for arm, base in PAIRS:
            if not {arm, base} <= arms:
                continue
            row, means = dict(study=study, spread=spread, arm=arm, base=base), []
            for s in streams:
                seeds = sorted(k[2] for k in cost if (k[0], k[1], k[3]) == (s, spread, arm))
                change = [
                    100 * (cost[s, spread, d, arm] / cost[s, spread, d, base] - 1) for d in seeds
                ]
                means.append(fmean(change))
                row[f"{s}_pct"] = means[-1]
                row[f"{s}_draws_won"] = f"{sum(c < 0 for c in change)} of {len(change)}"
            half = half_width(means)
            row |= dict(mean_pct=fmean(means), low=fmean(means) - half, high=fmean(means) + half)
            out.append(row)
    return out


def charges(study, rows):
    """Total the delay charged under each price against the delay caused."""
    out = []
    for stream in sorted({r["stream"] for r in rows}):
        here = [r for r in rows if r["stream"] == stream]
        caused = [float(r["caused_queued"]) + float(r["caused_later"]) for r in here]
        for price in PRICES:
            if price not in here[0]:
                continue
            paid = [float(r["priced_queued"]) + float(r[price]) for r in here]
            row = dict(
                study=study,
                stream=stream,
                price=price,
                jobs=len(here),
                charged_jobs=sum(p > 0 for p in paid),
                charged_node_hours=sum(paid),
                caused_node_hours=sum(caused),
                ratio="",
                low="",
                high="",
                caused_by_uncharged_pct="",
            )
            if sum(caused) > 0:
                rng, ratios = Random(1), []
                for _ in range(2000):
                    pick = rng.choices(range(len(here)), k=len(here))
                    total = sum(caused[i] for i in pick)
                    if total > 0:
                        ratios.append(sum(paid[i] for i in pick) / total)
                ratios.sort()
                free = sum(c for p, c in zip(paid, caused, strict=True) if p == 0)
                row |= dict(
                    ratio=sum(paid) / sum(caused),
                    low=ratios[int(0.025 * len(ratios))],
                    high=ratios[int(0.975 * len(ratios))],
                    caused_by_uncharged_pct=100 * free / sum(caused),
                )
            out.append(row)
    return out


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("results", type=Path)
    args = parser.parse_args()
    out = comparisons("main", read(args.results / "runs.csv"))
    for path in sorted(args.results.glob("*/runs.csv")):
        out += comparisons(path.parent.name, read(path))
    write_table(args.results / "comparisons.csv", out)
    checks = []
    for path in sorted(args.results.glob("check_*.csv")):
        checks += charges(path.stem.removeprefix("check_"), read(path))
    write_table(args.results / "charges.csv", checks)


if __name__ == "__main__":
    main()
