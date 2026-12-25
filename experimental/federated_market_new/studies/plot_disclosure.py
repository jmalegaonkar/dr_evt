"""Plot job prevalence and paired disclosure gains on the frozen queue histories."""

import argparse
import csv
from collections import Counter, defaultdict
from pathlib import Path
from statistics import fmean

from .disclosure_snapshots import BINS
from .five_platform_information import MODELS


def read(path):
    with path.open(newline="") as stream:
        return list(csv.DictReader(stream))


def plot(directory):
    import matplotlib

    matplotlib.use("Agg")
    import matplotlib.pyplot as plt
    import numpy as np

    groups = read(directory / "snapshot_groups.csv")
    scores = read(directory / "snapshot_scores.csv")
    prevalence, tradable = Counter(), Counter()
    for row in groups:
        b, n = row["delay_bin"], int(row["jobs"])
        prevalence[b] += n
        tradable[b] += n * int(row["can_trade"])
    counts = defaultdict(Counter)
    seeds = sorted({int(r["seed"]) for r in scores})
    for r in scores:
        c = counts[r["rates"], int(r["seed"]), r["policy"], r["delay_bin"]]
        for key in ("jobs", "gross", "net"):
            c[key] += float(r[key])

    fig = plt.figure(figsize=(10.5, 9.2), layout="constrained")
    grid = fig.add_gridspec(3, 2, height_ratios=(0.85, 1, 1))
    x = np.arange(len(BINS))
    labels = ["0", "(0, 1]", "(1, 5]", "(5, 30]", ">30"]
    total = sum(prevalence.values())
    top = fig.add_subplot(grid[0, :])
    heights = np.array([100 * prevalence[b] / total for b in BINS])
    switch = np.array([100 * tradable[b] / total for b in BINS])
    top.bar(
        x,
        switch,
        0.56,
        color="#386e82",
        label="Group can change who gets a solo-best finish",
    )
    top.bar(
        x, heights - switch, 0.56, bottom=switch, color="#bac8d0", label="Other groups"
    )
    for i, h in enumerate(heights):
        top.text(i, h + 1.6, f"{prevalence[BINS[i]]:,} jobs", ha="center", fontsize=9)
    top.set(
        ylim=(0, max(heights) * 1.19),
        ylabel="Share of jobs (%)",
        xticks=x,
        xticklabels=labels,
    )
    top.set_title(
        "How often do the queues force someone to finish later?",
        loc="left",
        fontweight="bold",
    )
    top.legend(loc="upper right", frameon=False, fontsize=9)
    styles = (
        ("rates", "Rate vector", "#a84c19", "s"),
        ("patience", "Patience", "#215b94", "o"),
        ("both", "Both", "#23745b", "D"),
    )
    panels = []
    for row, model in enumerate(MODELS, 1):
        for col, (metric, title) in enumerate(
            (("gross", "Gross completion value"), ("net", "Value less posted tariff"))
        ):
            ax = fig.add_subplot(grid[row, col])
            panels.append(ax)
            ax.axhline(0, linewidth=0.9, color="#64717a")
            for offset, (policy, label, color, marker) in zip((-0.14, 0, 0.14), styles):
                means, lows, highs = [], [], []
                for b in BINS:
                    if not prevalence[b]:
                        means.append(np.nan)
                        lows.append(np.nan)
                        highs.append(np.nan)
                        continue
                    values = []
                    for seed in seeds:
                        arm, base = (
                            counts[model, seed, p, b] for p in (policy, "public")
                        )
                        values.append((arm[metric] - base[metric]) / base["jobs"])
                    means.append(fmean(values))
                    lows.append(min(values))
                    highs.append(max(values))
                ax.vlines(
                    x + offset, lows, highs, color=color, alpha=0.65, linewidth=1.1
                )
                ax.scatter(
                    x + offset,
                    means,
                    marker=marker,
                    color=color,
                    s=30,
                    label=label,
                    zorder=4,
                )
            rates = (
                "Per-platform node-hour rates"
                if model == "native"
                else "Speed-normalized rates"
            )
            ax.set_title(
                f"{rates}\n{title}", loc="left", fontsize=10, fontweight="bold"
            )
            ax.set(xticks=x, xticklabels=labels, xlim=(-0.45, len(BINS) - 0.55))
            if col == 0:
                ax.set_ylabel("Gain vs public (credits/job)")
            if row == 2:
                ax.set_xlabel("Smallest unavoidable worst delay (min)")
    handles, legend_labels = panels[0].get_legend_handles_labels()
    fig.legend(
        handles,
        legend_labels,
        loc="outside lower center",
        ncol=3,
        frameon=False,
        title="Information disclosed",
        fontsize=9,
    )
    for ax in [top, *panels]:
        ax.spines[["top", "right"]].set_visible(False)
        ax.grid(axis="y", color="#e2e7eb", linewidth=0.7)
        ax.set_axisbelow(True)
    fig.suptitle(
        "Disclosure on identical five-platform queue snapshots",
        fontsize=15,
        fontweight="bold",
    )
    fig.savefig(directory / "contention.pdf")
    fig.savefig(directory / "contention.png", dpi=170)
    plt.close(fig)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("directory", type=Path)
    plot(parser.parse_args().directory)
