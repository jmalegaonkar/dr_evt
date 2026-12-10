"""Change one job's report and score its realized outcome under two billing rules."""

import argparse
from collections import ChainMap, defaultdict
from concurrent.futures import ProcessPoolExecutor
from dataclasses import dataclass, replace
from math import ceil, exp, fsum
from pathlib import Path
from random import Random
from statistics import mean, median

import dr_evt

from ..completion import CompletionAuction, DECAY_RATES, draw_patience
from ..market import CLEARING_SECONDS, run
from ..platforms import execution_seconds, federation
from ..queues.snapshot import KnownDurationSite
from ..replay.guaranteed import PREFIX
from ..replay.recorded import DAY, TRACE_DIR, TRACE_STEMS, load_workload
from .reporting import MINUTES_BY_RATE, write_table

EPSILON = 1e-9  # A sub-nanocredit difference counts as a tie.
SAMPLE_SEED = 203


@dataclass(frozen=True)
class Report:
    family: str
    scale: float
    decay: float


def reports(true_decay):
    yield Report("truth", 1.0, true_decay)
    for decay in DECAY_RATES:
        if decay != true_decay:
            yield Report("patience", 1.0, decay)
    for scale in (0.5, 2.0):
        yield Report("value", scale, true_decay)


class ReportedAuction(CompletionAuction):
    """Restrict an alternative report to one submission, even for repeat users."""

    def __init__(self, base, decay, target=None, report=None):
        super().__init__(base, decay)
        self.target = target
        self.report = report
        self.preferences = None

    def reported_value(self, job, elapsed_s):
        if job.job_id != self.target:
            return super().reported_value(job, elapsed_s)
        return (
            self.report.scale
            * self.base_value[job.job_id]
            * exp(-self.report.decay * elapsed_s / 3600)
        )

    def _net_forecasts(self, jobs, site, now, *, include_tariff=True):
        scores = super()._net_forecasts(jobs, site, now, include_tariff=include_tariff)
        if self.preferences is not None:
            for job, score in zip(jobs, scores, strict=True):
                current = self.preferences.get(job.job_id)
                if current is None or score > current[0]:
                    self.preferences[job.job_id] = (score, site.profile.name)
        return scores

    def clear(self, batch, sites, now):
        return self.match(batch, sites, now, guaranteed=True, stage_vcg=True)


@dataclass(frozen=True)
class TargetOutcome:
    site: str
    pass_no: int
    start: int
    finish: int
    posted: float
    vcg: float


@dataclass
class TruthfulStream:
    decisions: dict
    window_by_job: dict
    stratum_by_job: dict
    outcomes: dict
    forecasts: "ForecastCache"


class ForecastCache:
    """Reuse only forecasts with an identical native admission history."""

    def __init__(self, reference=None):
        self.histories = ChainMap({}, reference.histories if reference else {})
        self.starts = ChainMap({}, reference.starts if reference else {})
        self.next_history = reference.next_history if reference else 1

    def advance_history(self, site, history, now, jobs):
        key = (site, history, now, tuple(j.job_id for j in jobs))
        index = self.histories.get(key)
        if index is None:
            index = self.next_history
            self.histories[key] = index
            self.next_history += 1
        return index


class ReplaySite(KnownDurationSite):
    """Cache singleton forecasts across counterfactuals sharing queue commitments."""

    def __init__(self, profile, background, forecasts):
        super().__init__(profile, background)
        self.forecasts = forecasts
        self.history = 0

    def admit(self, now, jobs):
        super().admit(now, jobs)
        self.history = self.forecasts.advance_history(
            self.profile.name, self.history, now, jobs
        )

    def quote_starts(self, now, jobs):
        (job,) = jobs
        p = self.profile
        # Native singleton requests contain only time, width, declared limit and runtime.
        key = (
            p.name,
            self.history,
            now,
            job.num_nodes,
            p.run_time(job),
            execution_seconds(job, p),
        )
        start = self.forecasts.starts.get(key)
        if start is None:
            (start,) = super().quote_starts(now, jobs)
            self.forecasts.starts[key] = start
        return [start]


def replay_inputs(jobs, background, forecasts=None):
    sites = [
        (
            KnownDurationSite(profile, background[name])
            if forecasts is None
            else ReplaySite(profile, background[name], forecasts)
        )
        for name, profile in federation(".", share=0.5, names=TRACE_STEMS).items()
    ]
    last = max(j.submit_s for stream in [jobs, *background.values()] for j in stream)
    cutoff = last + (1 + ceil(len(jobs) / PREFIX)) * CLEARING_SECONDS
    return sites, dict(until_s=cutoff, prefix=PREFIX, dispatch="window-matching")


def truthful_stream(jobs, base, background, decay):
    forecasts = ForecastCache()
    sites, params = replay_inputs(jobs, background, forecasts)
    profiles = {s.profile.name: s.profile for s in sites}
    auction = ReportedAuction(base, decay)
    decisions = defaultdict(list)
    window_by_job, stratum_by_job, stages = {}, {}, {}

    def choose(batch, sites, now):
        first_pass = now not in decisions
        auction.preferences = {} if first_pass else None
        winners = auction.clear(batch, sites, now)
        if first_pass:
            choices = [auction.preferences[j.job_id][1] for j in batch]
            shared = len(set(choices)) < len(choices)
            for job in batch:
                window_by_job[job.job_id] = now
                stratum_by_job[job.job_id] = "shared" if shared else "unshared"
        decisions[now].append(winners)
        stages.update((w.job_id, len(decisions[now])) for w in winners)
        return winners

    rows = run(jobs, sites, choose=choose, **params)
    outcomes = {
        j.job_id: TargetOutcome(
            r.platform,
            stages[j.job_id],
            r.start_s,
            r.finish_s,
            profiles[r.platform].cost(j),
            r.charge,
        )
        for j, r in zip(jobs, rows, strict=True)
    }
    return TruthfulStream(decisions, window_by_job, stratum_by_job, outcomes, forecasts)


class TargetSettled(Exception):
    """The nonpreemptive target has a known final outcome."""

    def __init__(self, outcome):
        self.outcome = outcome


def replay_report(
    jobs,
    base,
    background,
    decay,
    truth,
    target,
    report,
    *,
    full=False,
    forecasts=None,
    trajectories=None,
):
    """Recompute the affected schedule through the target's actual native start."""
    auction = ReportedAuction(base, decay, target.job_id, report)
    target_window = truth.window_by_job[target.job_id]
    if not full and forecasts is None:
        forecasts = ForecastCache(truth.forecasts)
    sites, params = replay_inputs(jobs, background, forecasts)
    by_name = {s.profile.name: s for s in sites}
    previous_time, pass_no = None, 0

    def placements(winners):
        return tuple((w.job_id, w.platform) for w in winners)

    old = truth.outcomes[target.job_id]
    if trajectories is None:
        trajectories = {}
    reference = truth.decisions[target_window][: old.pass_no]
    trajectories[tuple(placements(stage) for stage in reference)] = old
    prefix = []
    selected = key = None
    target_pass = target_bill = None

    def choose(batch, sites, now):
        nonlocal previous_time, pass_no, selected, key
        nonlocal target_pass, target_bill
        pass_no = pass_no + 1 if now == previous_time else 1
        previous_time = now
        if now < target_window and not full:
            return truth.decisions[now][pass_no - 1]
        if selected is not None and not full:
            if key is None:
                key = next(
                    key
                    for j, _, key in reversed(selected.admissions)
                    if j.job_id == target.job_id
                )
            (status,) = selected.sim.get_job_statuses([key])
            if status.state in (dr_evt.JobState.RUNNING, dr_evt.JobState.COMPLETED):
                start = int(status.start_time)
                p = selected.profile
                raise TargetSettled(
                    TargetOutcome(
                        p.name,
                        target_pass,
                        start,
                        start + execution_seconds(target, p),
                        p.cost(target),
                        target_bill,
                    )
                )
        winners = auction.clear(batch, sites, now)
        if now == target_window and selected is None:
            prefix.append(placements(winners))
        for winner in winners:
            if winner.job_id == target.job_id:
                selected = by_name[winner.platform]
                target_pass, target_bill = pass_no, winner.charge
                # No later placement can see this report once the target wins.
                previous = trajectories.get(tuple(prefix))
                if previous is not None and not full:
                    raise TargetSettled(replace(previous, vcg=target_bill))
        return winners

    try:
        rows = run(jobs, sites, choose=choose, **params)
        row = next(row for row in rows if row.job_id == target.job_id)
        outcome = TargetOutcome(
            row.platform,
            target_pass,
            row.start_s,
            row.finish_s,
            selected.profile.cost(target),
            row.charge,
        )
    except TargetSettled as done:
        outcome = done.outcome
    trajectories[tuple(prefix)] = outcome
    return outcome


def evaluate(target, truth, outcomes, billing, family, evaluate_value):
    """Pick the best tested report in hindsight; exact timing and both bills are kept."""
    base = evaluate_value(target, truth.finish - target.submit_s) - getattr(
        truth, billing
    )
    best_gain, best, picked = 0.0, truth, None
    for report, outcome in outcomes:
        if family != "any" and family != report.family:
            continue
        value = evaluate_value(target, outcome.finish - target.submit_s)
        gain = value - getattr(outcome, billing) - base
        if gain > best_gain + EPSILON:
            best_gain, best, picked = gain, outcome, report
    return dict(
        gain=best_gain,
        winner=picked.family if picked else "truth",
        report_value_scale=picked.scale if picked else 1.0,
        report_half_life_min=MINUTES_BY_RATE[picked.decay] if picked else "",
        route_change=best.site != truth.site,
        start_delta=best.start - truth.start,
        finish_delta=best.finish - truth.finish,
        pass_delta=best.pass_no - truth.pass_no,
        bill_delta=getattr(best, billing) - getattr(truth, billing),
        bill_after=getattr(best, billing),
    )


def summarize(samples, population):
    keys = ("billing", "family", "stratum")
    groups = defaultdict(list)
    for sample in samples:
        groups[tuple(sample[k] for k in keys)].append(sample)
    result = []
    for (billing, family, stratum), rows in sorted(groups.items()):
        gains = [r for r in rows if r["gain"] > EPSILON]
        result.append(
            dict(
                billing=billing,
                family=family,
                stratum=stratum,
                population=population[stratum],
                sampled=len(rows),
                benefit=len(gains),
                mean_gain=mean(r["gain"] for r in rows),
                median_benefiting_gain=(
                    median(r["gain"] for r in gains) if gains else 0.0
                ),
                max_gain=max(r["gain"] for r in rows),
                route_changed=sum(r["route_change"] for r in gains),
                bill_only=sum(
                    not r["route_change"] and r["finish_delta"] == 0 for r in gains
                ),
                earlier_finish=sum(r["finish_delta"] < 0 for r in gains),
                same_finish=sum(r["finish_delta"] == 0 for r in gains),
                later_finish=sum(r["finish_delta"] > 0 for r in gains),
                median_finish_delta_min=(
                    median(r["finish_delta"] / 60 for r in gains) if gains else 0.0
                ),
                cheaper=sum(r["bill_delta"] < -EPSILON for r in gains),
                later_pass=sum(r["pass_delta"] > 0 for r in gains),
            )
        )
    return result


def sample_targets(jobs, truth, seed, per_stratum):
    """Return each stratum's population and its reproducible measured-job sample."""
    eligible = defaultdict(list)
    for job in jobs:
        if job.submit_s >= DAY:
            eligible[truth.stratum_by_job[job.job_id]].append(job)
    if not eligible:
        raise ValueError("no enrolled jobs after the warm-up day")
    for stratum in sorted(eligible):
        rng = Random(f"unilateral-reports/{SAMPLE_SEED}/{seed}/{stratum}")
        targets = rng.sample(
            eligible[stratum], k=min(len(eligible[stratum]), per_stratum)
        )
        yield stratum, len(eligible[stratum]), targets


def study(task):
    jobs, base, background, seed, per_stratum = task
    decay = draw_patience((j.user for j in jobs), seed)
    true_value = CompletionAuction(base, decay).true_value
    truth = truthful_stream(jobs, base, background, decay)
    population = {}
    checked = False
    samples, individuals = [], []
    for stratum, size, targets in sample_targets(jobs, truth, seed, per_stratum):
        population[stratum] = size
        print(
            seed,
            stratum,
            "eligible",
            population[stratum],
            "sampled",
            len(targets),
            flush=True,
        )
        for i, target in enumerate(targets, 1):
            old = truth.outcomes[target.job_id]
            alternatives = []
            forecasts = ForecastCache(truth.forecasts)
            trajectories = {}
            for report in reports(decay[target.user]):
                if report.family == "truth":
                    continue
                outcome = replay_report(
                    jobs,
                    base,
                    background,
                    decay,
                    truth,
                    target,
                    report,
                    forecasts=forecasts,
                    trajectories=trajectories,
                )
                if not checked and (outcome.site, outcome.finish) != (
                    old.site,
                    old.finish,
                ):
                    exact = replay_report(
                        jobs, base, background, decay, truth, target, report, full=True
                    )
                    if outcome != exact:
                        raise RuntimeError(
                            "stopped replay differs from full-stream replay"
                        )
                    checked = True
                alternatives.append((report, outcome))
            for billing in ("posted", "vcg"):
                for family in ("any", "patience", "value"):
                    score = evaluate(
                        target, old, alternatives, billing, family, true_value
                    )
                    samples.append(
                        dict(stratum=stratum, billing=billing, family=family, **score)
                    )
                    if family == "any":
                        individuals.append(
                            dict(
                                seed=seed,
                                stratum=stratum,
                                sample=i,
                                billing=billing,
                                **score,
                                true_half_life_min=MINUTES_BY_RATE[decay[target.user]],
                                truthful_pass=old.pass_no,
                                selected_pass=old.pass_no + score["pass_delta"],
                            )
                        )
            if i % 8 == 0:
                print(seed, stratum, "finished", i, flush=True)
    if not checked:
        exact = replay_report(
            jobs, base, background, decay, truth, target, report, full=True
        )
        if outcome != exact:
            raise RuntimeError("stopped replay differs from full-stream replay")
    measured = [truth.outcomes[j.job_id] for j in jobs if j.submit_s >= DAY]
    audit = dict(
        seed=seed,
        jobs=len(measured),
        posted=fsum(r.posted for r in measured),
        vcg=fsum(r.vcg for r in measured),
        changed_full_replay_checked=checked,
    )
    return (
        [dict(seed=seed, **r) for r in summarize(samples, population)],
        individuals,
        audit,
    )


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--trace-dir", type=Path, default=TRACE_DIR)
    parser.add_argument("--out", type=Path, required=True)
    parser.add_argument("--seeds", type=int, default=2)
    parser.add_argument("--per-stratum", type=int, default=32)
    parser.add_argument("--workers", type=int, default=2)
    args = parser.parse_args()
    if min(args.seeds, args.per_stratum, args.workers) < 1:
        parser.error("seeds, per-stratum and workers must all be positive")
    workload = load_workload(args.trace_dir)
    tasks = [(*workload, seed, args.per_stratum) for seed in range(args.seeds)]
    with ProcessPoolExecutor(args.workers) as pool:
        rows = list(pool.map(study, tasks))
    args.out.mkdir(parents=True, exist_ok=True)
    for column, name in enumerate(("summary", "paired", "truthful")):
        table = (
            [r for result in rows for r in result[column]]
            if column < 2
            else [result[column] for result in rows]
        )
        write_table(args.out / f"{name}.csv", table)


if __name__ == "__main__":
    main()
