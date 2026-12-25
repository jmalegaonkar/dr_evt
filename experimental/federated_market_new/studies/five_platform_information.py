"""Replay four levels of user disclosure with the same exact queue-placement rule."""

import argparse
from collections import Counter
from concurrent.futures import ProcessPoolExecutor, as_completed
from functools import lru_cache, partial
from math import ceil, exp, isclose
from pathlib import Path
from statistics import fmean

from ..bids import job_value
from ..completion import DECAY_RATES, RateCompletionAuction, draw_patience
from ..market import CLEARING_SECONDS, run
from ..platforms import execution_seconds, federation
from ..queues.snapshot import KnownDurationSite
from ..replay.five_platforms import DURATION_S, PAIRINGS, SHARE, WARMUP_S, load_slice
from ..replay.recorded import TRACE_DIR
from .forecast_objective import choose_arrival
from .reporting import p95, write_table

POLICIES = ("public", "rates", "patience", "both")
MODELS = ("native", "speed-normalized")
PREFIX = 32
GROUP = 3


@lru_cache(maxsize=4)
def prepared(trace_dir, pairing, model, seed):
    return load_slice(trace_dir, pairing, model, rate_seed=seed)


def mean_rate(job, profile, model):
    return 8.0 if model == "native" else 8.0 * profile.job_speed(job)


class DisclosureAuction(RateCompletionAuction):
    """Integrate over each independent, undisclosed component of the bidder type."""

    def __init__(self, decay, model, policy):
        super().__init__(decay)
        self.model = model
        self.knows_rates = policy in ("rates", "both")
        self.knows_patience = policy in ("patience", "both")

    def value_on_site(self, job, profile, elapsed_s):
        if self.knows_rates:
            base = job_value(job, profile)
        else:
            rate = mean_rate(job, profile, self.model)
            base = rate * job.num_nodes * job.limit_s / profile.job_speed(job) / 3600
        if self.knows_patience:
            retention = exp(-self.user_decay[job.user] * elapsed_s / 3600)
        else:
            retention = fmean(exp(-d * elapsed_s / 3600) for d in DECAY_RATES)
        return base * retention


def simulate(work, choose, *, sequential=False, profiles=None):
    if profiles is None:
        profiles = federation(".", share=SHARE)
    sites = [KnownDurationSite(p, work.local[k]) for k, p in profiles.items()]
    cutoff = DURATION_S + (1 + ceil(len(work.bidders) / PREFIX)) * CLEARING_SECONDS
    rows = run(
        work.bidders,
        sites,
        until_s=cutoff,
        prefix=PREFIX,
        group_size=GROUP,
        dispatch="window-sequential" if sequential else "window-joint",
        choose=choose,
    )
    expected = Counter(j.job_id for j in work.bidders)
    expected.update(j.job_id for jobs in work.local.values() for j in jobs)
    actual = Counter(j.job_id for s in sites for j, _, _ in s.admissions)
    if expected != actual or any(n != 1 for n in actual.values()):
        raise AssertionError("lost, duplicated or unexpected native admission")
    local = {}
    for s in sites:
        name = s.profile.name
        outcomes = s.background_outcomes
        if len(outcomes) != len(work.local[name]):
            raise AssertionError("local queue failed to drain")
        if any(
            r.platform != name or r.admitted_s != r.submit_s or r.start_s < r.admitted_s
            for r in outcomes
        ):
            raise AssertionError("invalid local admission")
        waits = [
            (r.start_s - r.submit_s) / 60 for r in outcomes if r.submit_s >= WARMUP_S
        ]
        local[name] = dict(
            local_jobs=len(waits),
            mean_wait_min=fmean(waits) if waits else None,
            p95_wait_min=p95(waits) if waits else None,
        )
    for j, r in zip(work.bidders, rows, strict=True):
        p = profiles[r.platform]
        if (
            r.job_id != j.job_id
            or not p.fits(j)
            or j.price(p.name) is None
            or not j.submit_s == r.submit_s <= r.admitted_s <= r.start_s
            or r.finish_s - r.start_s != execution_seconds(j, p)
            or r.charge != p.cost(j)
        ):
            raise AssertionError("invalid enrolled outcome or posted bill")
    return rows, local


def fastest(batch, sites, now):
    return choose_arrival(
        batch, sites, now, forecast="native", objective="turnaround", auction=None
    )


def evaluate(work, rows, profiles, seed):
    truth = RateCompletionAuction(draw_patience((j.user for j in work.bidders), seed))
    gross, bills, turns = [], [], []
    for j, r in zip(work.bidders, rows, strict=True):
        if j.job_id != r.job_id:
            raise AssertionError("preference draw changed the physical job stream")
        if j.submit_s >= WARMUP_S:
            elapsed = r.finish_s - j.submit_s
            gross.append(truth.value_on_site(j, profiles[r.platform], elapsed))
            bills.append(r.charge)
            turns.append(elapsed / 60)
    return dict(
        jobs=len(gross),
        gross=fmean(gross),
        bill=fmean(bills),
        net=fmean(v - b for v, b in zip(gross, bills)),
        turn_min=fmean(turns),
        p95_turn_min=p95(turns),
    )


def replay_task(trace_dir, pairing, models, seeds, policy):
    work = prepared(trace_dir, pairing, models[0], seeds[0])
    if policy == "fastest":
        rows, local = simulate(work, fastest, sequential=True)
    else:
        decay = draw_patience((j.user for j in work.bidders), seeds[0])
        auction = DisclosureAuction(decay, models[0], policy)
        rows, local = simulate(work, partial(auction.joint, guaranteed=True))
        if auction.approximate_clearings:
            raise AssertionError("heuristic allocation in an exact experiment")
    results, local_rows = [], []
    profiles = federation(".", share=SHARE)
    for model in models:
        for seed in seeds:
            key = dict(pairing=pairing, rates=model, seed=seed, policy=policy)
            truth = prepared(trace_dir, pairing, model, seed)
            result = evaluate(truth, rows, profiles, seed)
            if not isclose(result["gross"] - result["bill"], result["net"]):
                raise AssertionError("credit accounting mismatch")
            results.append(dict(**key, **result))
            local_rows.extend(
                dict(**key, site=name, **stats) for name, stats in local.items()
            )
    return results, local_rows


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--traces", type=Path, default=TRACE_DIR)
    parser.add_argument("--out", type=Path, required=True)
    parser.add_argument("--workers", type=int, default=6)
    parser.add_argument("--seeds", type=int, nargs="+", default=[0, 1, 2, 3])
    args = parser.parse_args()
    if len(set(args.seeds)) != len(args.seeds):
        parser.error("seeds must be distinct")
    args.out.mkdir(parents=True, exist_ok=True)
    results, local = [], []
    with ProcessPoolExecutor(args.workers) as pool:
        tasks = {}
        for pairing in PAIRINGS:
            for model in MODELS:
                for policy in POLICIES:
                    draws = (
                        [args.seeds]
                        if policy == "public"
                        else [[s] for s in args.seeds]
                    )
                    for seeds in draws:
                        f = pool.submit(
                            replay_task, args.traces, pairing, [model], seeds, policy
                        )
                        tasks[f] = (pairing, model, policy, seeds)
            f = pool.submit(
                replay_task, args.traces, pairing, MODELS, args.seeds, "fastest"
            )
            tasks[f] = (pairing, "both models", "fastest", args.seeds)
        for n, f in enumerate(as_completed(tasks), 1):
            rows, sites = f.result()
            results.extend(rows)
            local.extend(sites)
            print(f"{n}/{len(tasks)}", *tasks[f], flush=True)
    for name, rows in (("replays", results), ("local_wait", local)):
        write_table(
            args.out / f"{name}.csv", sorted(rows, key=lambda r: tuple(r.values())[:5])
        )


if __name__ == "__main__":
    main()
