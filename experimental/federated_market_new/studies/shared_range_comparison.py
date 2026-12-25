"""Compare the archived shared-range auction with forecast routing and unilateral shading."""

import argparse
import csv
from collections import defaultdict
from dataclasses import dataclass, replace
from math import ceil, isclose, isfinite
from pathlib import Path
from statistics import fmean, median
from tempfile import TemporaryDirectory

from ..job_type_priors import ReferenceValueRate, ResourceDemand
from ..market import CLEARING_SECONDS, run
from ..platforms import execution_seconds
from ..queues.native import Site
from ..replay.posted_rate_population import POPULATION
from ..replay.three_curve_population import read_samples
from .performance_dispatch import dispatch_by_turnaround, dispatcher_wait
from .platform_bid_ranges import RESULTS as AUCTION_RESULTS, first_price_pass
from .reporting import p95, write_table
from .shared_range_regret import add_bidder_regret
from .three_curve_dispatch import load_profiles


@dataclass(frozen=True)
class Preferences:
    reference: ResourceDemand
    reference_cores: int
    patience_s: float
    rates: dict[str, float]

    def gross(self, name, turnaround_s):
        rate = ReferenceValueRate(self.rates[name], self.reference_cores)
        return rate.completion_value(
            self.reference, turnaround_s=turnaround_s, patience_s=self.patience_s
        )


def load_shared_jobs(population, archive, profiles):
    """Join the exact published declarations to the original replay jobs in FIFO order."""
    samples = read_samples(population / "jobs.csv", time_only=True)
    with archive.open(newline="", encoding="utf-8") as stream:
        archived = list(csv.DictReader(stream))
    jobs, preferences = [], {}
    for sample, row in zip(samples, archived, strict=True):
        job = sample.job
        submit_s = row["submit_s"] if "submit_s" in row else row["replay_submit_s"]
        if (job.job_id, job.submit_s) != (row["job_id"], int(submit_s)):
            raise ValueError("the auction archive does not match this population")
        eligible, rates = {}, {}
        for name, profile in profiles.items():
            field = row[f"bid_per_core_hour_{name}"]
            if bool(field) != profile.fits(job):
                raise ValueError(f"{job.job_id}: incompatible archived platform {name}")
            if field:
                rates[name] = float(field)
                if rates[name] >= profile.execution_tariff.per_core_hour:
                    eligible[name] = rates[name]
        if len(eligible) != int(row["eligible_platforms"]):
            raise ValueError(f"{job.job_id}: platform floors disagree with the archive")
        jobs.append(replace(job, bid=eligible))
        source = profiles[job.source]
        if job.reference_speed != source.speed["cpu"]:
            raise ValueError(f"{job.job_id}: unexpected source CPU speed")
        preferences[job.job_id] = Preferences(
            ResourceDemand(job.num_nodes, job.runtime_s), source.execution_tariff.cores_per_node,
            sample.typ.patience_s, rates,
        )
    return jobs, archived, preferences


def choose_forecast(batch, sites, now):
    job, = batch
    eligible = [s for s in sites if job.price(s.profile.name) is not None]
    return dispatch_by_turnaround(batch, eligible, now)


def record_auction_forecasts(batch, sites, now, gaps):
    """Compare each winner's site with its fastest eligible forecast before this pass."""
    winners = first_price_pass(batch, sites)
    jobs = {j.job_id: j for j in batch}
    for winner in winners:
        j = jobs[winner.job_id]
        times = {}
        for site in sites:
            name = site.profile.name
            if j.price(name) is not None:
                runtime = execution_seconds(j, site.profile)
                times[name] = dispatcher_wait(j, site, runtime) + runtime
        chosen = times[winner.platform]
        gaps[j.job_id] = (chosen - min(times.values())) / 60 if isfinite(chosen) else None
    return winners


def core_hours(job, profile):
    cores = job.num_nodes * profile.execution_tariff.cores_per_node
    return cores * execution_seconds(job, profile) / 3600


def compare(jobs, archived, preferences, profiles, sample_size):
    # Each prefix clears at its tick, even if all arrivals coincide at the end.
    cutoff = (ceil(max(j.submit_s for j in jobs) / CLEARING_SECONDS)
              + ceil(len(jobs) / 32)) * CLEARING_SECONDS

    def simulate(mode, choose):
        return run(jobs, [Site(p) for p in profiles.values()], until_s=cutoff,
                   dispatch=mode, choose=choose, reject_permanently=lambda j: not j.bid)

    gaps = {}
    auction = simulate("window-matching", lambda batch, sites, now:
                       record_auction_forecasts(batch, sites, now, gaps))
    immediate = simulate("arrival", choose_forecast)
    windowed = simulate("window-sequential", choose_forecast)
    by_id = {r.job_id: r for r in auction}
    windows = defaultdict(list)
    tick = 0
    passes = {}
    rows = []
    for j, saved, a, d, w in zip(jobs, archived, auction, immediate, windowed, strict=True):
        if not j.job_id == a.job_id == d.job_id == w.job_id == saved["job_id"]:
            raise RuntimeError("unpaired replay outcomes")
        if a.platform != (saved["platform"] or None):
            raise RuntimeError(f"{j.job_id}: auction destination differs from the archive")
        placed = bool(j.bid)
        tick = max(tick, ceil(j.submit_s / CLEARING_SECONDS) * CLEARING_SECONDS)
        if len(windows[tick]) == 32:
            tick += CLEARING_SECONDS
        windows[tick].append(j)
        pref = preferences[j.job_id]
        row = dict(job_id=j.job_id, completed=placed, submit_s=j.submit_s, source=j.source,
                   reference_runtime_s=j.runtime_s, reference_cores_per_node=pref.reference_cores,
                   patience_s=pref.patience_s, lambda_j=j.runtime_s / pref.patience_s)
        if placed:
            passes[j.job_id] = int(saved["matching_pass"])
            if tick != a.admitted_s or tick != int(saved["admitted_s"]):
                raise RuntimeError(f"{j.job_id}: auction window differs from the archive")
            if w.admitted_s != a.admitted_s or d.admitted_s != j.submit_s:
                raise RuntimeError(f"{j.job_id}: forecast replay missed the admission tick")
        row["auction_minus_archived_finish_s"] = (
            a.finish_s - int(saved["finish_s"]) if placed else None
        )
        for label, r in (("auction", a), ("forecast_arrival", d), ("forecast_window", w)):
            if placed != (r.platform is not None) or (placed and r.platform not in j.bid):
                raise RuntimeError(f"{j.job_id}: {label} eligibility differs")
            row[f"{label}_platform"] = r.platform
            row[f"{label}_finish_s"] = r.finish_s
            row[f"{label}_wait_s"] = r.start_s - j.submit_s if placed else None
            row[f"{label}_runtime_s"] = r.finish_s - r.start_s if placed else None
            row[f"{label}_turn_min"] = (r.finish_s - j.submit_s) / 60 if placed else None
            posted_bill = own_bid_bill = gross = 0.0
            if placed:
                profile = profiles[r.platform]
                if r.finish_s - r.start_s != execution_seconds(j, profile):
                    raise RuntimeError(f"{j.job_id}: unexpected native runtime")
                hours = core_hours(j, profile)
                posted_bill = hours * profile.execution_tariff.per_core_hour
                own_bid_bill = hours * j.price(r.platform)
                gross = pref.gross(r.platform, r.finish_s - j.submit_s)
                if not isclose(r.charge, own_bid_bill if label == "auction" else posted_bill):
                    raise RuntimeError(f"{j.job_id}: unexpected charge")
            row[f"{label}_posted_bill"] = posted_bill
            row[f"{label}_own_bid_bill"] = own_bid_bill
            row[f"{label}_gross_value"] = gross
            row[f"{label}_utility_posted"] = gross - posted_bill
            row[f"{label}_utility_own_bid"] = gross - own_bid_bill
        row["auction_forecast_gap_min"] = gaps.get(j.job_id)
        rows.append(row)

    add_bidder_regret(rows, windows, by_id, passes, preferences, profiles, sample_size)
    return rows


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--population", type=Path, default=POPULATION)
    parser.add_argument("--shared", type=Path, default=AUCTION_RESULTS / "shared_range.csv")
    parser.add_argument("--deviation-jobs", type=int, default=10000,
                        help="jobs to replay for all single-site floor bids (seed 0)")
    parser.add_argument(
        "--out", type=Path, default=AUCTION_RESULTS.parent / "shared_range_comparison.csv"
    )
    args = parser.parse_args()
    profiles = load_profiles(args.population / "capacity.csv")
    jobs, archived, preferences = load_shared_jobs(args.population, args.shared, profiles)
    rows = compare(jobs, archived, preferences, profiles, args.deviation_jobs)
    args.out.parent.mkdir(parents=True, exist_ok=True)
    with TemporaryDirectory(dir=args.out.parent) as folder:
        staged = Path(folder) / args.out.name
        write_table(staged, rows)
        staged.replace(args.out)
    placed = [r for r in rows if r["completed"]]
    for label in ("auction", "forecast_arrival", "forecast_window"):
        times = [r[f"{label}_turn_min"] / 60 for r in placed]
        print(label, "completed", len(times), "turnaround hours (mean, median, p95)",
              fmean(times), median(times), p95(times))


if __name__ == "__main__":
    main()
