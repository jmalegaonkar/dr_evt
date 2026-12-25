"""Prepare a contiguous 1,000-job stream and compare realized utility and bidder regret."""

import argparse
import csv
from concurrent.futures import ProcessPoolExecutor, as_completed
from itertools import groupby
from math import ceil, isclose
from pathlib import Path
from random import Random
from shutil import copyfile
from statistics import fmean, median
from tempfile import TemporaryDirectory

from ..market import CLEARING_SECONDS
from ..replay.posted_rate_population import POPULATION
from .forecast_dispatcher_regret import evaluate_targets as dispatcher_deviations
from .forecast_utility_deviations import evaluate_targets as matching_deviations
from .forecast_utility_matching import replay as replay_utility
from .platform_bid_ranges import RESULTS, replay_declared
from .reporting import write_table
from .shared_range_comparison import compare, load_shared_jobs
from .three_curve_dispatch import load_profiles


COHORT = POPULATION.parent / "shared_range_1000"
OUTPUT = RESULTS.parent / "shared_range_1000"


def prepare():
    with (POPULATION / "jobs.csv").open(newline="") as stream:
        parent = list(csv.DictReader(stream))
    ticks = [ceil(int(row["replay_submit_s"]) / CLEARING_SECONDS) for row in parent]
    boundaries = {0, len(ticks)}
    boundaries.update(i for i in range(1, len(ticks)) if ticks[i] != ticks[i - 1])
    count = 1000
    starts = sorted(i for i in boundaries if i + count in boundaries)
    start = Random(0).choice(starts)
    with (RESULTS / "shared_range.csv").open(newline="") as stream:
        declarations = {r["job_id"]: r for r in csv.DictReader(stream)}
    selected = []
    for row in parent[start:start + count]:
        saved = declarations[row["job_id"]]
        if row["replay_submit_s"] != saved["submit_s"]:
            raise ValueError(f"{row['job_id']}: inconsistent arrival time")
        rates = {k: v for k, v in saved.items() if k.startswith("bid_per_core_hour_")}
        selected.append(dict(row, curve="exponential", **rates,
                             eligible_platforms=saved["eligible_platforms"]))
    COHORT.mkdir(parents=True, exist_ok=True)
    with TemporaryDirectory(dir=COHORT) as temp:
        staged = Path(temp)
        write_table(staged / "jobs.csv", selected)
        copyfile(POPULATION / "capacity.csv", staged / "capacity.csv")
        for name in ("jobs.csv", "capacity.csv"):
            (staged / name).replace(COHORT / name)
    print(f"Saved {count} consecutive arrivals, starting at parent job {start + 1}.", flush=True)


def evaluate_chunk(keys, work):
    inputs = dict(population=COHORT, bids_path=COHORT / "jobs.csv")
    dispatcher = dispatcher_deviations(keys, baseline_path=work / "dispatcher.csv", **inputs)
    matching = matching_deviations(keys, baseline_path=work / "matching.csv",
                                   best_only=False, **inputs)
    return dispatcher, matching


def paired_rows(baseline, matching, dispatcher_devs, matching_devs):
    dispatch_by_job = {r["job_id"]: r for r in dispatcher_devs}
    matching_by_job = {r["job_id"]: r for r in matching_devs}
    rows = []
    for base, match in zip(baseline, matching, strict=True):
        key = base["job_id"]
        if key != match["job_id"] or not base["all_floor_reports_tested"]:
            raise ValueError("mismatched jobs or incomplete raw-bid regret")
        disp, dev = dispatch_by_job[key], matching_by_job[key]

        def record(placement, billing, site, finish, gross, bill, utility, best, regret, witness):
            if not isclose(gross - bill, utility, abs_tol=1e-8):
                raise ValueError(f"{key}: inconsistent completion value for {placement}/{billing}")
            if not isclose(best - utility, regret, abs_tol=1e-8) or regret < -1e-8:
                raise ValueError(f"{key}: inconsistent regret for {placement}/{billing}")
            if bool(site) != base["completed"]:
                raise ValueError(f"{key}: truthful admission differs between rules")
            best_site, best_finish, best_bill = witness
            rows.append(dict(job_id=key, placement=placement, billing=billing,
                             truthful_platform=site, truthful_finish_s=finish,
                             turnaround_min=(finish - base["submit_s"]) / 60 if site else None,
                             truthful_gross_value=gross, truthful_payment=bill, truthful_utility=utility,
                             best_tested_platform=best_site, best_tested_finish_s=best_finish,
                             best_tested_payment=best_bill, best_tested_utility=best,
                             regret_credits=regret))

        for billing in ("posted", "own_bid"):
            utility = base[f"forecast_arrival_utility_{billing}"]
            if not isclose(utility, disp[f"truthful_{billing}_utility"], abs_tol=1e-8):
                raise ValueError(f"{key}: dispatcher baseline differs")
            record("forecast_dispatcher", billing, base["forecast_arrival_platform"],
                   base["forecast_arrival_finish_s"], base["forecast_arrival_gross_value"],
                   base[f"forecast_arrival_{billing}_bill"],
                   utility, disp["best_utility"], disp[f"regret_{billing}"],
                   (disp["best_site_at_floor"], disp["best_finish_s"], disp["best_payment"]))
        utility, regret = base["auction_utility_own_bid"], base["menu_regret_credits"]
        def report_site(report, original):
            if report == "withdraw":
                return None
            return original if report == "truthful" else report

        record("greedy_bid", "own_bid", base["auction_platform"], base["auction_finish_s"],
               base["auction_gross_value"], base["auction_own_bid_bill"],
               utility, utility + regret, regret,
               (report_site(base["menu_best_report"], base["auction_platform"]),
                base["menu_best_finish_s"], base["menu_best_payment"]))
        if not isclose(match["utility"], dev["truthful_utility"], abs_tol=1e-8):
            raise ValueError(f"{key}: utility matching baseline differs")
        record("greedy_forecast_utility", "own_bid", match["platform"], match["finish_s"],
               match["gross_value"], match["payment"], match["utility"], dev["best_utility"],
               dev["utility_matching_menu_regret"],
               (report_site(dev["best_report"], match["platform"]),
                dev["best_finish_s"], dev["best_payment"]))
    return rows


def summarize(rows):
    def rule(row):
        return row["placement"], row["billing"]

    summary = []
    for (placement, billing), group in groupby(sorted(rows, key=rule), key=rule):
        group = list(group)
        regrets = [row["regret_credits"] for row in group]
        turns = [row["turnaround_min"] for row in group if row["truthful_platform"]]
        summary.append(dict(
            placement=placement, billing=billing, arrivals=len(group), completed=len(turns),
            mean_truthful_gross_value=fmean(r["truthful_gross_value"] for r in group),
            mean_truthful_utility=fmean(r["truthful_utility"] for r in group),
            mean_regret=fmean(regrets), median_regret=median(regrets),
            jobs_gaining=sum(r > 1e-8 for r in regrets), mean_turnaround_min=fmean(turns),
        ))
    return summary


def run_study():
    profiles = load_profiles(COHORT / "capacity.csv")
    jobs, _, prefs = load_shared_jobs(COHORT, COHORT / "jobs.csv", profiles)
    keys = [j.job_id for j in jobs]
    if len(keys) != 1000 or len(set(keys)) != len(keys):
        raise ValueError("expected exactly 1,000 distinct cohort jobs")
    declarations = {key: pref.rates for key, pref in prefs.items()}
    auction = replay_declared(jobs, profiles, declarations)
    baseline = compare(jobs, auction, prefs, profiles, sample_size=len(jobs))
    matching = replay_utility(jobs, prefs, profiles, objective="utility", best_only=False)
    OUTPUT.mkdir(parents=True, exist_ok=True)
    with TemporaryDirectory(dir=OUTPUT) as temp:
        work = Path(temp)
        write_table(work / "dispatcher.csv", baseline)
        write_table(work / "matching.csv", matching)
        dispatcher_devs, matching_devs = [], []
        with ProcessPoolExecutor(max_workers=4) as pool:
            batches = [pool.submit(evaluate_chunk, keys[i:i + 50], work)
                       for i in range(0, len(keys), 50)]
            for done in as_completed(batches):
                disp, match = done.result()
                dispatcher_devs.extend(disp)
                matching_devs.extend(match)
                print(f"Checked {len(dispatcher_devs)}/{len(keys)} jobs.", flush=True)
        rows = paired_rows(baseline, matching, dispatcher_devs, matching_devs)
        write_table(work / "per_job.csv", rows)
        write_table(work / "summary.csv", summarize(rows))
        for name in ("per_job.csv", "summary.csv"):
            (work / name).replace(OUTPUT / name)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("action", choices=("prepare", "run"))
    if parser.parse_args().action == "prepare":
        prepare()
    else:
        run_study()
