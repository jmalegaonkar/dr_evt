"""Replay the three routing rules with a bounded penalty for live node utilization."""

import csv
from functools import partial
from math import isclose, isfinite
from pathlib import Path
from statistics import fmean
from tempfile import TemporaryDirectory

from ..bids import Decision
from ..market import CLEARING_SECONDS, run
from ..matching import greedy_bid_matching
from ..platforms import execution_seconds
from ..queues.native import Site
from .forecast_utility_matching import quote
from .performance_dispatch import dispatcher_wait
from .queue_timing import machine_means
from .reporting import write_table
from .shared_range_cohort import COHORT, OUTPUT
from .shared_range_comparison import core_hours, load_shared_jobs
from .three_curve_dispatch import load_profiles
from .welfare_placement import clearing_ticks


def busy_fraction(site, signal):
    """Read the current scheduler snapshot of the federated share."""
    if signal == "queue_present" and site.sim.get_active_job_count() == 0:
        return 0.0
    return 1.0 - site.sim.get_available_nodes() / site.profile.exposed_nodes


def wait_fraction(wait, runtime):
    """Fraction of local turnaround spent waiting, including a blocked forecast."""
    return wait / (wait + runtime) if isfinite(wait) else 1.0


def choose_forecast(batch, sites, now, *, weight, signal):
    job, = batch
    candidates = []
    for index, site in enumerate(sites):
        p = site.profile
        if job.price(p.name) is None or not p.fits(job):
            continue
        runtime = execution_seconds(job, p)
        wait = dispatcher_wait(job, site, runtime)
        if isfinite(wait):
            penalty = weight * busy_fraction(site, signal)
            if signal == "job_wait":
                penalty *= wait_fraction(wait, runtime)
            adjusted = (wait + runtime) * (1 + penalty)
            candidates.append((adjusted, wait, index))
    if not candidates:
        return {}
    _, _, index = min(candidates)
    return {job.job_id: sites[index]}


def choose_matching(batch, sites, now, *, weight, signal, rule, prefs):
    penalties = [weight * busy_fraction(s, signal) for s in sites]
    scores = []
    for job in batch:
        row = []
        for site, penalty in zip(sites, penalties, strict=True):
            rate = job.price(site.profile.name)
            if rate is None:
                row.append(None)
                continue
            score = rate
            if rule == "greedy_forecast_utility":
                offer = quote(job, site, now, prefs[job.job_id])
                score = offer.score(rate, "utility")
                if signal == "job_wait":
                    wait = offer.turnaround_s - (now - job.submit_s) - offer.runtime_s
                    penalty *= wait_fraction(wait, offer.runtime_s)
            elif signal == "job_wait":
                runtime = execution_seconds(job, site.profile)
                penalty *= wait_fraction(dispatcher_wait(job, site, runtime), runtime)
            row.append(score - penalty * abs(score))
        scores.append(row)
    decisions = []
    for i, k in greedy_bid_matching(scores):
        job, p = batch[i], sites[k].profile
        decisions.append(Decision(job.job_id, p.name, job.price(p.name) * core_hours(job, p)))
    return decisions


def main():
    profiles = load_profiles(COHORT / "capacity.csv")
    jobs, _, prefs = load_shared_jobs(COHORT, COHORT / "jobs.csv", profiles)
    ticks = clearing_ticks(jobs)
    first, last = jobs[0].submit_s, jobs[-1].submit_s
    cutoff = max(ticks.values()) + CLEARING_SECONDS
    with (OUTPUT / "per_job.csv").open(newline="") as f:
        archive = {(r["job_id"], r["placement"], r["billing"]): r for r in csv.DictReader(f)}
    summaries, machines = [], []
    for rule in ("forecast_dispatcher", "greedy_bid", "greedy_forecast_utility"):
        for weight, signal in ((0., "busy"), (.10, "busy"), (.25, "busy"),
                               (.25, "queue_present"), (.25, "job_wait")):
            settings = dict(rule=rule, weight=weight, signal=signal)
            if rule == "forecast_dispatcher":
                mode = "arrival"
                choose = partial(choose_forecast, weight=weight, signal=signal)
            else:
                mode = "window-matching"
                choose = partial(choose_matching, **settings, prefs=prefs)
            outcomes = run(jobs, [Site(p) for p in profiles.values()], until_s=cutoff,
                           dispatch=mode, choose=choose, reject_permanently=lambda j: not j.bid)
            records = {}
            gross_total = cost_total = own_bid_total = 0.
            switched = 0
            for job, out in zip(jobs, outcomes, strict=True):
                k = out.platform
                if job.job_id != out.job_id or bool(job.bid) != bool(k):
                    raise ValueError("lost or unpaired job")
                if not k:
                    continue
                p = profiles[k]
                turn = out.finish_s - job.submit_s
                gross = prefs[job.job_id].gross(k, turn)
                cost = p.cost(job)
                own_bid = job.price(k) * core_hours(job, p)
                billing = "posted" if mode == "arrival" else "own_bid"
                if not isclose(out.charge, cost if mode == "arrival" else own_bid):
                    raise ValueError("placement adjustment changed the billing formula")
                ref = archive[job.job_id, rule, billing]
                if weight == 0 and (ref["truthful_platform"] != k
                                    or int(ref["truthful_finish_s"]) != out.finish_s
                                    or not isclose(float(ref["truthful_gross_value"]), gross)):
                    raise ValueError("zero weight failed to reproduce the original replay")
                switched += ref["truthful_platform"] != k
                gross_total += gross
                cost_total += cost
                own_bid_total += own_bid
                records[job.job_id] = dict(platform=k, nodes=job.num_nodes, admit_s=out.admitted_s,
                                           start_s=out.start_s, finish_s=out.finish_s, turn_s=turn)
            local = machine_means(records, profiles, first, last)
            machines.extend(dict(**settings, **row) for row in local)
            used = sum(r["busy_node_seconds"] for r in local)
            capacity = sum(p.exposed_nodes for p in profiles.values()) * (last - first)
            for billing in (("posted", "own_bid") if mode == "arrival" else ("own_bid",)):
                bill_total = cost_total if billing == "posted" else own_bid_total
                summaries.append(dict(
                    **settings, billing=billing, arrivals=len(jobs), completed=len(records),
                    switched=switched, mean_turn_min=fmean(r["turn_s"] for r in records.values()) / 60,
                    mean_gross=gross_total / len(jobs), mean_welfare=(gross_total - cost_total) / len(jobs),
                    mean_utility=(gross_total - bill_total) / len(jobs), utilization_pct=100 * used / capacity,
                    mean_jobs_queued=sum(r["mean_queue"] for r in local),
                ))
    dest = OUTPUT / "utilization_placement"
    dest.mkdir(exist_ok=True, parents=True)
    with TemporaryDirectory(dir=dest) as tmp:
        for name, rows in (("summary.csv", summaries), ("machines.csv", machines)):
            write_table(Path(tmp) / name, rows)
        for name in ("summary.csv", "machines.csv"):
            (Path(tmp) / name).replace(dest / name)


if __name__ == "__main__":
    main()
