"""Realized unilateral deviation gains on the 1,000-job welfare replays."""

import csv
from collections import defaultdict
from concurrent.futures import ProcessPoolExecutor, as_completed
from dataclasses import dataclass, replace
from functools import lru_cache
from pathlib import Path
from statistics import fmean, median
from tempfile import TemporaryDirectory

from ..platforms import execution_seconds
from .reporting import write_table
from .welfare_placement import (
    EXACT, OPTIONAL, POPULATIONS, RESULTS, RULES, billing_rules, clearing_ticks, payment,
    population, simulate, truthful_reports,
)


@lru_cache(maxsize=6)
def inputs(kind, public=False):
    jobs, prefs, profiles = population(kind)
    if public:
        jobs = truthful_reports(jobs, prefs, "welfare_exact_public")
    with (RESULTS / "placements.csv").open(newline="") as stream:
        baseline = {(r["job_id"], r["rule"], r["billing"]): r
                    for r in csv.DictReader(stream) if r["population"] == kind}
    return jobs, prefs, profiles, clearing_ticks(jobs), baseline


@dataclass(frozen=True)
class Alternative:
    report: str
    site: str | None
    finish: int | None
    bill: float
    utility: float


def target_deviations(kind, rule, index):
    public = rule == "welfare_exact_public"
    jobs, prefs, profiles, ticks, baseline = inputs(kind, public)
    job = jobs[index]
    key, pref = job.job_id, prefs[job.job_id]
    truth, best = {}, {}
    for billing in billing_rules(rule):
        row = baseline[key, rule, billing]
        truth[billing] = Alternative("truthful", row["platform"] or None,
                                     int(row["finish_s"]) if row["platform"] else None,
                                     float(row["bill"]), float(row["utility"]))
        best[billing] = max(truth[billing], Alternative("withdraw", None, None, 0., 0.),
                            key=lambda alternative: alternative.utility)
    records = []
    admission = job.submit_s if rule == "arrival_time" else ticks[key]
    earliest = {k: admission - job.submit_s + execution_seconds(job, profiles[k])
                for k in pref.rates}
    costs = {k: profiles[k].cost(job) for k in pref.rates}
    upper = {k: pref.gross(k, earliest[k]) - costs[k] for k in pref.rates}
    sites = sorted(upper, key=upper.get, reverse=True)
    menus = ["floor", "extended"] if rule in EXACT else ["floor"]
    tested = set()
    replays = 0
    for menu in menus:
        for k in sites:
            if all(upper[k] <= b.utility for b in best.values()):
                continue
            floor = profiles[k].execution_tariff.per_core_hour
            offers = ([("floor", floor)] if menu == "floor" else
                      [("single_truth", pref.rates[k]), ("single_double", pref.rates[k] * 2)])
            for report_name, rate in offers:
                if (not public and rate < floor) or (k, rate) in tested or job.bid == {k: rate}:
                    continue
                tested.add((k, rate))
                # A nonpositive edge even at the earliest finish cannot win
                # any optional pass at this timestamp.
                if rule in OPTIONAL and pref.gross(k, earliest[k]) * rate / pref.rates[k] < costs[k] - 1e-10:
                    continue
                report = replace(job, bid={k: rate})
                original = next(iter(truth.values()))
                if rule in {"arrival_time", "welfare_fifo"} and original.site == k:
                    # One job at a time and the same destination: native queue
                    # history and every later routing decision are identical.
                    finish = original.finish
                    charges = {b: costs[k] if b == "posted" else rate / floor * costs[k]
                               for b in best}
                else:
                    jobs[index] = report
                    try:
                        outcomes, _ = simulate(jobs, prefs, profiles, ticks, rule, price_target=key)
                    finally:
                        jobs[index] = job
                    replays += 1
                    out = outcomes[index]
                    if out.job_id != key or out.platform not in {None, k}:
                        raise ValueError("unexpected outcome after a single-site report")
                    if out.platform is None:
                        if rule not in OPTIONAL:
                            raise ValueError("mandatory service dropped an eligible bid")
                        continue
                    if out.admitted_s != admission:
                        raise ValueError("changed job escaped its assigned window")
                    finish = out.finish_s
                    charges = {b: payment(b, report, out, profiles) for b in best}
                gross = pref.gross(k, finish - job.submit_s)
                for b, bill in charges.items():
                    util = gross - bill
                    if util > best[b].utility:
                        best[b] = Alternative(report_name, k, finish, bill, util)
        for b, winner in best.items():
            base = truth[b]
            records.append(dict(population=kind, rule=rule, billing=b, job_id=key, menu=menu,
                                truthful_utility=base.utility, best_report=winner.report,
                                best_platform=winner.site, best_finish_s=winner.finish,
                                best_payment=winner.bill, best_utility=winner.utility,
                                regret=winner.utility-base.utility))
    return records, replays


def chunk(kind, rule, first, last):
    records, num_replays = [], 0
    for index in range(first, last):
        rows, count = target_deviations(kind, rule, index)
        records.extend(rows)
        num_replays += count
    return records, num_replays


def evaluate_rules(rules=RULES):
    rows, replays = [], 0
    with ProcessPoolExecutor(max_workers=4) as pool:
        tasks = [pool.submit(chunk, kind, rule, i, i+50)
                 for kind in POPULATIONS for rule in rules for i in range(0, 1000, 50)]
        for count, done in enumerate(as_completed(tasks), 1):
            records, num = done.result()
            rows.extend(records)
            replays += num
            if count % 20 == 0:
                print(f"Finished {count}/{len(tasks)} batches, {replays} counterfactual replays.", flush=True)
    print(f"Completed {replays} full-stream counterfactual replays.", flush=True)
    return rows


def save_results(rows):
    rows.sort(key=lambda r: (r["population"], r["rule"], r["billing"], r["menu"], r["job_id"]))
    groups = defaultdict(list)
    for r in rows:
        groups[r["population"], r["rule"], r["billing"], r["menu"]].append(r)
    summary = []
    for (kind, rule, billing, menu), group in groups.items():
        if len(group) != 1000 or len({r["job_id"] for r in group}) != 1000:
            raise ValueError("incomplete bidder cohort")
        gains = [r["regret"] for r in group]
        summary.append(dict(population=kind, rule=rule, billing=billing, menu=menu,
                            jobs=len(gains), mean_regret=fmean(gains), median_regret=median(gains),
                            jobs_gaining=sum(g > 1e-8 for g in gains)))
    with TemporaryDirectory(dir=RESULTS) as tmp:
        write_table(Path(tmp) / "deviations.csv", rows)
        write_table(Path(tmp) / "regret.csv", summary)
        for name in ("deviations.csv", "regret.csv"):
            (Path(tmp) / name).replace(RESULTS / name)


if __name__ == "__main__":
    save_results(evaluate_rules())
