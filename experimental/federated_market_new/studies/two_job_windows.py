"""Compare joint turnaround and time utility on native snapshots of two-job windows."""

import argparse
import csv
from itertools import groupby
from pathlib import Path
from statistics import fmean
from tempfile import TemporaryDirectory

import numpy as np

from ..job_type_priors import CompletionCurve
from ..market import CLEARING_SECONDS
from ..queues.native import Site
from ..replay.posted_rate_population import POPULATION
from ..replay.recorded import DAY
from ..replay.three_curve_population import read_samples
from .disclosure_snapshots import GroupMenu, contention
from .reporting import write_table
from .three_curve_dispatch import PACKAGE, load_profiles

REFERENCE = PACKAGE / "results" / "posted_rate_dispatch_10000" / "placements.csv"
RESULTS = PACKAGE / "results" / "two_job_windows"
TOL = 1e-12


class ReferenceSite(Site):
    """Keep the archived timeline live and admit hypothetical jobs only on copies."""

    def __init__(self, profile, folder):
        super().__init__(profile)
        self.checkpoint = str(folder / f"{profile.name}.checkpoint")

    def freeze(self):
        self.sim.save_checkpoint(self.checkpoint)

    def quote_starts(self, now, jobs):
        shadow = Site(self.profile)
        shadow.sim.load_checkpoint(self.checkpoint)
        shadow.advance_to(now)
        shadow.admit(now, jobs)
        # Include the pre-window backlog in the serial upper bound for draining.
        outcomes = shadow.outcomes(now + self._admitted_limits_s)
        return [r.start_s for r in outcomes]


def analyze_pair(samples, sites, close_s):
    jobs = [s.job for s in samples]
    for site in sites:
        site.freeze()
    menu = GroupMenu.forecast(jobs, sites, close_s)
    turns = menu.times
    scores = np.column_stack(
        [
            [s.typ.curve.retention(float(t), s.typ.patience_s) for t in turns[:, i]]
            for i, s in enumerate(samples)
        ]
    )
    hard = np.column_stack(
        [
            (s.typ.curve is CompletionCurve.CUTOFF) & (turns[:, i] < s.typ.patience_s)
            for i, s in enumerate(samples)
        ]
    )
    total_turn = turns.sum(axis=1)
    total_score = scores.sum(axis=1)
    total_bill = menu.cost.sum(axis=1)

    # GroupMenu enumerates routes in canonical platform order, the final tie-break.
    def choose(indices):
        return min(indices, key=lambda i: (total_bill[i], total_turn[i], i))

    fast = choose(np.flatnonzero(total_turn == total_turn.min()))
    max_score_plans = np.flatnonzero(total_score >= total_score.max() - TOL)
    utility = choose(max_score_plans)
    delay, exchange = contention(turns, menu.solo)
    achieves_ideals = scores >= scores.max(axis=0) - TOL
    window = dict(
        close_s=close_s,
        job_a=jobs[0].job_id,
        job_b=jobs[1].job_id,
        curve_a=samples[0].typ.curve.name.lower(),
        curve_b=samples[1].typ.curve.name.lower(),
        plans=len(turns),
        solo_a_s=int(menu.solo[0]),
        solo_b_s=int(menu.solo[1]),
        min_unavoidable_delay_s=delay,
        exchangeable_earliest=int(exchange == 3),
        incompatible_best_scores=int(not achieves_ideals.all(axis=1).any()),
        changed_plan=int(fast != utility),
        utility_gain=float(total_score[utility] - total_score[fast]),
        extra_turn_s=int(total_turn[utility] - total_turn[fast]),
        extra_bill=float(total_bill[utility] - total_bill[fast]),
        extra_hard_deadlines=int(hard[utility].sum() - hard[fast].sum()),
        max_hard_deadlines=int(hard.sum(axis=1).max()),
        min_total_turn_at_best_utility_s=int(total_turn[max_score_plans].min()),
    )
    routes = []
    for i, route in enumerate(menu.routes):
        row = dict(
            close_s=close_s,
            chosen_turnaround=int(i == fast),
            chosen_utility=int(i == utility),
        )
        for j, suffix in enumerate(("a", "b")):
            row.update(
                {
                    f"platform_{suffix}": sites[route[j]].profile.name,
                    f"turn_{suffix}_s": int(turns[i, j]),
                    f"utility_{suffix}": float(scores[i, j]),
                    f"bill_{suffix}": float(menu.cost[i, j]),
                }
            )
        routes.append(row)
    return window, routes


def replay(population, profiles, reference, folder):
    with reference.open(newline="", encoding="utf-8") as stream:
        records = [r for r in csv.DictReader(stream) if r["policy"] == "basic"]
    if [r["job_id"] for r in records] != [s.job.job_id for s in population]:
        raise ValueError("the reference ledger and saved population disagree")
    by_id = {r["job_id"]: r for r in records}
    by_site = {k: ReferenceSite(p, folder) for k, p in profiles.items()}
    sites = list(by_site.values())
    windows, routes = [], []

    def closing_time(s):
        return -(-s.job.submit_s // CLEARING_SECONDS) * CLEARING_SECONDS

    for now, arrivals in groupby(population, key=closing_time):
        group = list(arrivals)
        if len(group) == 2:
            window, alternatives = analyze_pair(group, sites, now)
            windows.append(window)
            routes.extend(alternatives)
        # Resume the archived timeline at original timestamps after the independent probe.
        for t, simultaneous in groupby(group, key=lambda s: s.job.submit_s):
            for site in sites:
                site.advance_to(t)
            for s in simultaneous:
                r = by_id[s.job.job_id]
                if int(r["admit_s"]) != t:
                    raise ValueError(
                        f"{s.job.job_id}: expected immediate baseline admission"
                    )
                by_site[r["platform"]].admit(t, [s.job])

    for site in sites:
        for outcome in site.outcomes(DAY):
            r = by_id[outcome.job_id]
            if (outcome.start_s, outcome.finish_s, outcome.charge) != (
                int(r["start_s"]),
                int(r["finish_s"]),
                float(r["bill_credits"]),
            ):
                raise RuntimeError(
                    f"{outcome.job_id}: probe changed the baseline history"
                )
    return windows, routes


def summarize(windows, routes):
    by_close = {w["close_s"]: w for w in windows}
    rows = []
    for rule in ("turnaround", "utility"):
        chosen = [r for r in routes if r[f"chosen_{rule}"]]
        if len(chosen) != len(windows):
            raise RuntimeError(f"{rule}: expected one plan per window")
        jobs = [(r, suffix) for r in chosen for suffix in ("a", "b")]
        hard = [
            (r, s) for r, s in jobs if by_close[r["close_s"]][f"curve_{s}"] == "cutoff"
        ]
        rows.append(
            dict(
                rule=rule,
                windows=len(chosen),
                jobs=len(jobs),
                mean_turn_min=fmean(r[f"turn_{s}_s"] for r, s in jobs) / 60,
                mean_utility=fmean(r[f"utility_{s}"] for r, s in jobs),
                mean_bill_credits=fmean(r[f"bill_{s}"] for r, s in jobs),
                hard_deadlines=len(hard),
                hard_deadlines_met=sum(r[f"utility_{s}"] == 1.0 for r, s in hard),
            )
        )
    return rows


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--population", type=Path, default=POPULATION)
    parser.add_argument("--reference", type=Path, default=REFERENCE)
    parser.add_argument("--out", type=Path, default=RESULTS)
    args = parser.parse_args()
    samples = read_samples(args.population / "jobs.csv", time_only=True)
    profiles = load_profiles(args.population / "capacity.csv")
    with TemporaryDirectory() as tmp:
        windows, routes = replay(samples, profiles, args.reference, Path(tmp))
    args.out.mkdir(parents=True, exist_ok=True)
    write_table(args.out / "windows.csv", windows)
    write_table(args.out / "routes.csv", routes)
    write_table(args.out / "summary.csv", summarize(windows, routes))


if __name__ == "__main__":
    main()
