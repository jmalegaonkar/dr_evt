"""CSV tables, patience labels and summary statistics used in the study reports."""

import csv
from math import ceil
from random import Random
from statistics import mean

from ..completion import DECAY_RATES, HALF_LIFE_MINUTES

MINUTES_BY_RATE = dict(zip(DECAY_RATES, HALF_LIFE_MINUTES, strict=True))


def write_table(path, rows):
    with path.open("w", newline="", encoding="utf-8") as stream:
        writer = csv.DictWriter(stream, fieldnames=rows[0], lineterminator="\n")
        writer.writeheader()
        writer.writerows(rows)


def p95(values):
    return sorted(values)[ceil(0.95 * len(values)) - 1]


def bootstrap_interval(differences):
    rng = Random(314159)
    means = sorted(
        mean(rng.choices(differences, k=len(differences))) for _ in range(2000)
    )
    return f"{mean(differences):+.4f} [{means[49]:+.4f}, {means[1949]:+.4f}]"
