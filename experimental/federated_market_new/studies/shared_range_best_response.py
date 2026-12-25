"""Exact ex-post job-level regret for the implemented first-price queue auction."""

import csv
from collections import defaultdict
from dataclasses import dataclass
from math import inf, isclose, nextafter
from pathlib import Path
from tempfile import TemporaryDirectory

from ..market import CLEARING_SECONDS
from ..platforms import execution_seconds
from ..queues.native import Outcome
from ..replay.posted_rate_population import POPULATION
from .platform_bid_ranges import RESULTS
from .reporting import write_table
from .shared_range_comparison import load_shared_jobs
from .shared_range_regret import CounterfactualQueue, queue_orders
from .three_curve_dispatch import load_profiles


@dataclass(frozen=True)
class ReportOutcome:
    report: str
    platform: str | None
    rate: float | None
    finish: int | None
    payment: float
    utility: float


def candidate_rates(bids, target, site, floor):
    """Cheapest binary64 bid in each ordering region, including FIFO ties."""
    rates = {floor}
    for i, row in enumerate(bids):
        rival = row[site]
        if i != target and rival is not None and rival >= floor:
            rates.add(rival)
            rates.add(nextafter(rival, inf))
    return sorted(rates)


def floor_menu_winner(row, pref, job, profiles):
    """Recover a witness for the published lower bound before searching other rates."""
    report = row["menu_best_report"]
    name = row["auction_platform"] if report == "truthful" else report
    if report == "withdraw" or not name:
        return ReportOutcome(report, None, None, None, 0.0, 0.0)
    profile = profiles[name]
    rate = job.price(name) if report == "truthful" else profile.execution_tariff.per_core_hour
    cores = job.num_nodes * profile.execution_tariff.cores_per_node
    payment = rate * cores * execution_seconds(job, profile) / 3600
    finish = int(row["menu_best_finish_s"])
    return ReportOutcome(report, name, rate, finish, payment,
                         pref.gross(name, finish - job.submit_s) - payment)


def best_response(group, bids, i, tick, profiles, queues, pref, best, truthful):
    """Check the cheapest rate for each distinct attainable destination queue order."""
    job = group[i]
    for k, (name, profile) in enumerate(profiles.items()):
        if name not in pref.rates:
            continue
        floor = profile.execution_tariff.per_core_hour
        runtime = execution_seconds(job, profile)
        cores = job.num_nodes * profile.execution_tariff.cores_per_node
        earliest_value = pref.gross(name, tick - job.submit_s + runtime)
        if earliest_value - floor * cores * runtime / 3600 <= best.utility:
            continue
        rates = candidate_rates(bids, i, k, floor)
        seen_orders = set()
        for rate in rates:
            payment = rate * cores * runtime / 3600
            if earliest_value - payment <= best.utility:
                break
            report = [None] * len(profiles)
            report[k] = rate
            matched = queue_orders(bids[:i] + [report] + bids[i+1:], len(profiles))
            order = tuple(group[h].job_id for h in matched[k])
            if order in seen_orders:
                continue
            seen_orders.add(order)
            # The initial witness is either this single-site bid or a truthful
            # vector with the same winning edge; deleting losing bids is neutral.
            if name == best.platform and rate == best.rate:
                continue
            queue = queues[name]
            if order == tuple(queue.orders[tick]):
                finish = truthful.finish_s
            else:
                finish = queue.finish(job.job_id, tick, order)
            utility = pref.gross(name, finish - job.submit_s) - payment
            if utility > best.utility:
                best = ReportOutcome("single_site", name, rate, finish, payment, utility)
    return best


def calculate(jobs, archived, prefs, rows, profiles):
    windows = defaultdict(list)
    tick = 0
    passes, outcomes, published = {}, {}, {}
    for job, saved, row in zip(jobs, archived, rows, strict=True):
        key = job.job_id
        if key != row["job_id"] or row["all_floor_reports_tested"] != "True":
            raise ValueError("expected the matching full-cohort floor-deviation study")
        tick = max(tick, -(-job.submit_s // CLEARING_SECONDS) * CLEARING_SECONDS)
        if len(windows[tick]) == 32:
            tick += CLEARING_SECONDS
        windows[tick].append(job)
        name = row["auction_platform"] or None
        if name != (saved["platform"] or None):
            raise ValueError(f"{key}: inconsistent published auction destination")
        finish = int(row["auction_finish_s"]) if name else None
        outcomes[key] = Outcome(key, job.submit_s, platform=name, finish_s=finish)
        if name:
            if int(saved["admitted_s"]) != tick:
                raise ValueError(f"{key}: inconsistent clearing tick")
            passes[key] = int(saved["matching_pass"])
        published[key] = row

    results = []
    with TemporaryDirectory() as temp:
        queues = {k: CounterfactualQueue(p, windows, outcomes, passes, temp)
                  for k, p in profiles.items()}
        for tick, group in windows.items():
            bids = [[j.price(k) for k in profiles] for j in group]
            for i, job in enumerate(group):
                row, pref = published[job.job_id], prefs[job.job_id]
                truth = float(row["auction_utility_own_bid"])
                lower = float(row["menu_regret_credits"])
                best = floor_menu_winner(row, pref, job, profiles)
                if not isclose(best.utility - truth, lower, rel_tol=1e-11, abs_tol=1e-8):
                    raise RuntimeError(f"{job.job_id}: floor result does not reproduce")
                if truth > best.utility:
                    actual = outcomes[job.job_id]
                    best = ReportOutcome("truthful", actual.platform, job.price(actual.platform),
                                         actual.finish_s, float(row["auction_own_bid_bill"]), truth)
                if best.utility < 0:
                    best = ReportOutcome("withdraw", None, None, None, 0.0, 0.0)
                best = best_response(group, bids, i, tick, profiles, queues, pref,
                                     best, outcomes[job.job_id])
                regret = best.utility - truth
                upper = float(row["auction_regret_upper_bound"])
                if regret < lower - 1e-8 or regret > upper + 1e-8:
                    raise RuntimeError(f"{job.job_id}: regret outside the published bounds")
                results.append(dict(
                    job_id=job.job_id, truthful_utility_credits=truth,
                    floor_menu_regret_credits=lower, best_report=best.report,
                    best_platform=best.platform, best_rate_per_core_hour=best.rate,
                    best_finish_s=best.finish, best_payment_credits=best.payment,
                    best_utility_credits=best.utility, regret_credits=max(0.0, regret),
                ))
    return results


def main():
    profiles = load_profiles(POPULATION / "capacity.csv")
    jobs, archived, prefs = load_shared_jobs(POPULATION, RESULTS / "shared_range.csv", profiles)
    with (RESULTS.parent / "shared_range_comparison.csv").open(newline="") as stream:
        rows = list(csv.DictReader(stream))
    results = calculate(jobs, archived, prefs, rows, profiles)
    target = RESULTS.parent / "shared_range_best_response.csv"
    with TemporaryDirectory(dir=target.parent) as temp:
        staged = Path(temp) / target.name
        write_table(staged, results)
        staged.replace(target)
    print(f"Computed best responses for {len(results)} jobs.", flush=True)


if __name__ == "__main__":
    main()
