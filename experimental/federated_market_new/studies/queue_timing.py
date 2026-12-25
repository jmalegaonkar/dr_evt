"""Admission timing, platform occupancy and local queues for the original four setups."""

import csv
from collections import defaultdict
from pathlib import Path
from statistics import fmean
from tempfile import TemporaryDirectory

from ..market import CLEARING_SECONDS, run
from ..platforms import execution_seconds
from ..queues.native import Site
from .forecast_utility_matching import ForecastMatching
from .platform_bid_ranges import first_price_pass
from .reporting import write_table
from .shared_range_cohort import COHORT, OUTPUT
from .shared_range_comparison import choose_forecast, load_shared_jobs
from .three_curve_dispatch import load_profiles
from .welfare_placement import clearing_ticks


class ObservedSite(Site):
    def __init__(self, profile):
        super().__init__(profile)
        self.queue_at_admission = {}

    def admit(self, now, jobs):
        job, = jobs  # All measured rules admit at most one job per site in each call.
        self.queue_at_admission[job.job_id] = self.sim.get_active_job_count()
        super().admit(now, jobs)


def replay(jobs, profiles, dispatch, choose, cutoff):
    sites = [ObservedSite(p) for p in profiles.values()]
    outcomes = run(jobs, sites, until_s=cutoff, dispatch=dispatch, choose=choose,
                   reject_permanently=lambda j: not j.bid)
    by_id = {r.job_id: r for r in outcomes}
    records = []
    for site in sites:
        # A strict start-order inversion certifies that a job bypassed an
        # earlier local admission. Simultaneous starts are never counted.
        latest_prior_start = -1
        for j, admitted, _ in site.admissions:
            r = by_id[j.job_id]
            if r.finish_s - r.start_s != execution_seconds(j, site.profile):
                raise ValueError(f"{j.job_id}: inconsistent native run")
            records.append(dict(job_id=j.job_id, platform=r.platform, nodes=j.num_nodes,
                                submit_s=j.submit_s, admit_s=admitted, start_s=r.start_s,
                                finish_s=r.finish_s, queue_before=site.queue_at_admission[j.job_id],
                                bypassed_earlier_job=r.start_s < latest_prior_start))
            latest_prior_start = max(latest_prior_start, r.start_s)
    return {r["job_id"]: r for r in records}


def machine_means(records, profiles, first, last):
    """Integrate the exact running and queued intervals on a common wall clock."""
    def overlap(start, end):
        return max(0, min(end, last) - max(start, first))

    rows = []
    for name, p in profiles.items():
        local = [r for r in records.values() if r["platform"] == name]
        busy = sum(r["nodes"] * overlap(r["start_s"], r["finish_s"]) for r in local)
        queue = sum(overlap(r["admit_s"], r["start_s"]) for r in local)
        rows.append(dict(platform=name, nodes=p.exposed_nodes, placed=len(local),
                         window_start_s=first, window_end_s=last,
                         busy_node_seconds=busy, queued_job_seconds=queue,
                         utilization_pct=100 * busy / ((last - first) * p.exposed_nodes),
                         mean_queue=queue / (last - first)))
    return rows


def one_job_later(jobs, profiles, original, ticks, cutoff):
    """Delay only the target's local submission. Rivals keep their sites and times."""
    routes = defaultdict(list)
    for j in jobs:
        if j.job_id in original:
            routes[original[j.job_id]["platform"]].append(j)
    rows = []
    for name, group in routes.items():
        def schedule(key=None):
            def time(job):
                return ticks[key] if job.job_id == key else job.submit_s

            site = Site(profiles[name])
            for job in sorted(group, key=time):  # FIFO input order for tied timestamps.
                now = time(job)
                site.advance_to(now)
                site.admit(now, [job])
            return {r.job_id: r.start_s for r in site.outcomes(cutoff)}

        control = schedule()
        for job in group:
            key = job.job_id
            before = original[key]
            if control[key] != before["start_s"]:
                raise ValueError(f"{key}: pinned native queue did not reproduce the original")
            delayed = control[key] if ticks[key] == job.submit_s else schedule(key)[key]
            rows.append(dict(**before, next_tick_s=ticks[key], delayed_start_s=delayed,
                             start_change_s=delayed - control[key],
                             started_before_tick=control[key] < ticks[key]))
    return rows


def main():
    profiles = load_profiles(COHORT / "capacity.csv")
    jobs, _, prefs = load_shared_jobs(COHORT, COHORT / "jobs.csv", profiles)
    ticks = clearing_ticks(jobs)
    first, last = min(j.submit_s for j in jobs), max(j.submit_s for j in jobs)
    cutoff = max(ticks.values()) + CLEARING_SECONDS
    forecasts = replay(jobs, profiles, "arrival", choose_forecast, cutoff)

    def pinned(batch, sites, now):
        job, = batch
        site = next(s for s in sites if s.profile.name == forecasts[job.job_id]["platform"])
        return {job.job_id: site}

    schedules = {
        "forecast_arrival": forecasts,
        "bid_greedy": replay(jobs, profiles, "window-matching",
                             lambda batch, sites, now: first_price_pass(batch, sites), cutoff),
        "utility_greedy": replay(jobs, profiles, "window-matching",
                                 ForecastMatching(prefs, "utility", False, audit=False).choose, cutoff),
        "forecast_window": replay(jobs, profiles, "window-sequential", choose_forecast, cutoff),
        "forecast_window_pinned": replay(jobs, profiles, "window-sequential", pinned, cutoff),
    }
    aliases = {"forecast_dispatcher": "forecast_arrival", "greedy_bid": "bid_greedy",
               "greedy_forecast_utility": "utility_greedy"}
    with (OUTPUT / "per_job.csv").open(newline="") as f:
        for row in csv.DictReader(f):
            result = schedules[aliases[row["placement"]]].get(row["job_id"])
            if row["truthful_platform"]:
                if (result["platform"], result["finish_s"]) != (
                        row["truthful_platform"], int(row["truthful_finish_s"])):
                    raise ValueError("archived destination or finish mismatch")
            elif result:
                raise ValueError("archived admission mismatch")
    eligible = {j.job_id for j in jobs if j.bid}
    machine_rows, time_rows, outcome_rows = [], [], []
    for rule, records in schedules.items():
        if records.keys() != eligible:
            raise ValueError("schedules must admit the same jobs")
        machine_rows.extend(dict(rule=rule, **row)
                            for row in machine_means(records, profiles, first, last))
        rows = list(records.values())
        for r in rows:
            expected = r["submit_s"] if rule == "forecast_arrival" else ticks[r["job_id"]]
            if expected != r["admit_s"]:
                raise ValueError("unexpected admission time")
            outcome_rows.append(dict(rule=rule, **r))
        dispatch_delay = [r["admit_s"] - r["submit_s"] for r in rows]
        time_rows.append(dict(rule=rule, completed=len(rows),
                              mean_dispatch_s=fmean(dispatch_delay), max_dispatch_s=max(dispatch_delay),
                              mean_local_wait_min=fmean(r["start_s"] - r["admit_s"] for r in rows) / 60,
                              mean_run_min=fmean(r["finish_s"] - r["start_s"] for r in rows) / 60,
                              mean_turn_min=fmean(r["finish_s"] - r["submit_s"] for r in rows) / 60,
                              bypassed_earlier_job=sum(r["bypassed_earlier_job"] for r in rows),
                              changed_site_vs_arrival=sum(r["platform"] != forecasts[r["job_id"]]["platform"]
                                                          for r in rows)))
    out = OUTPUT / "queue_timing"
    out.mkdir(parents=True, exist_ok=True)
    tables = {"machines.csv": machine_rows, "timing.csv": time_rows, "jobs.csv": outcome_rows,
              "single_job_delay.csv": one_job_later(jobs, profiles, forecasts, ticks, cutoff)}
    with TemporaryDirectory(dir=out) as tmp:
        for name, rows in tables.items():
            write_table(Path(tmp) / name, rows)
        for name in tables:
            (Path(tmp) / name).replace(out / name)


if __name__ == "__main__":
    main()
