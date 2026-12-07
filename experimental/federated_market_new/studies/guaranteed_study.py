"""Place every enrolled job on the recorded LC streams and compare paired outcomes."""

import argparse
from collections import Counter, defaultdict
from concurrent.futures import ProcessPoolExecutor, as_completed
from pathlib import Path

from ..completion import CompletionAuction, draw_patience
from ..market import DISPATCH_MODES
from ..replay.guaranteed import replay_guaranteed
from ..replay.recorded import DAY, TRACE_DIR, TRACE_STEMS, load_workload
from .performance_dispatch import dispatch_by_turnaround
from .reporting import MINUTES_BY_RATE, p95, write_table


def metrics(observations, local_wait, local_alone, calls, approx):
    elapsed = [r.finish_s - r.submit_s for r, _ in observations]
    n = len(elapsed)
    if len(local_wait) != len(local_alone):
        raise RuntimeError("background cohorts differ")
    return dict(
        completed=n,
        mean_net=sum(net for _, net in observations) / n,
        negative_net=sum(net < -1e-9 for _, net in observations),
        tariff_total=sum(r.charge for r, _ in observations),
        mean_turn_s=sum(elapsed) / n,
        p95_turn_s=p95(elapsed),
        local_jobs=len(local_wait),
        mean_local_wait_s=sum(local_wait) / len(local_wait),
        p95_local_wait_s=p95(local_wait),
        extra_local_wait_s=(sum(local_wait) - sum(local_alone)) / len(local_wait),
        calls=calls,
        heuristic_calls=approx,
        **{k: sum(r.platform == k for r, _ in observations) for k in TRACE_STEMS},
    )


def paired(jobs, a, b, types):
    buckets = defaultdict(Counter)
    for j, (x, ux), (y, uy) in zip(jobs, a, b, strict=True):
        if x.job_id != j.job_id or y.job_id != j.job_id:
            raise RuntimeError("paired jobs differ")
        for name in ("all", MINUTES_BY_RATE[types[j.user]]):
            c = buckets[name]
            c.update(
                jobs=1,
                rerouted=int(x.platform != y.platform),
                earlier=int(x.finish_s < y.finish_s),
                later=int(x.finish_s > y.finish_s),
                gained=int(ux > uy + 1e-9),
                lost=int(uy > ux + 1e-9),
                turn_delta_s=x.finish_s - y.finish_s,
                charge_delta=x.charge - y.charge,
                net_delta=ux - uy,
                baseline_net=uy,
            )
    return buckets


def summarize(jobs, base, schedules, seeds, out, *, contrasts=None):
    jobs = [j for j in jobs if j.submit_s >= DAY]
    if contrasts is None:
        joint = "window-joint", "individual"
        contrasts = [((m, "individual"), (m, "population")) for m in DISPATCH_MODES]
        contrasts.extend(
            (joint, (m, "individual")) for m in DISPATCH_MODES if m != joint[0]
        )
        contrasts.append((joint, ("source", "source")))
    local_alone = schedules["local-only", None].local_wait
    runs, comparisons = [], []
    pooled_obs, pooled_wait, pooled_counts = (
        defaultdict(list),
        defaultdict(list),
        defaultdict(Counter),
    )
    for seed in range(seeds):
        types = draw_patience((j.user for j in jobs), seed)
        truth = CompletionAuction(base, types)
        obs = {}
        for mode, draw in schedules:
            if mode == "local-only" or (draw is not None and draw != seed):
                continue
            info = "individual" if draw is not None else "population"
            if mode == "source":
                info = "source"
            elif mode == "dispatcher":
                info = "none"
            key = mode, info
            s = schedules[mode, draw]
            outcomes = [
                (r, truth.true_value(j, r.finish_s - j.submit_s) - r.charge)
                for j, r in zip(jobs, s.rows, strict=True)
            ]
            obs[key] = outcomes
            data = metrics(outcomes, s.local_wait, local_alone, s.calls, s.approx)
            runs.append(dict(seed=seed, dispatch=mode, patience=info, **data))
            pooled_obs[key].extend(outcomes)
            pooled_wait[key].extend(s.local_wait)
            pooled_counts[key].update(calls=s.calls, approx=s.approx)
        for arm, baseline in contrasts:
            for half_life, tally in paired(
                jobs, obs[arm], obs[baseline], types
            ).items():
                comparisons.append(
                    dict(
                        seed=seed,
                        arm="/".join(arm),
                        baseline="/".join(baseline),
                        half_life_min=half_life,
                        **tally,
                    )
                )
    for key, outcomes in pooled_obs.items():
        c = pooled_counts[key]
        data = metrics(
            outcomes, pooled_wait[key], local_alone * seeds, c["calls"], c["approx"]
        )
        runs.append(dict(seed="pooled", dispatch=key[0], patience=key[1], **data))
    out.mkdir(parents=True, exist_ok=True)
    write_table(out / "runs.csv", runs)
    write_table(out / "paired.csv", comparisons)
    write_table(
        out / "local_only.csv",
        [
            dict(
                jobs=len(local_alone),
                mean_wait_s=sum(local_alone) / len(local_alone),
                p95_wait_s=p95(local_alone),
            )
        ],
    )


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--trace-dir", type=Path, default=TRACE_DIR)
    parser.add_argument("--workers", type=int, default=4)
    parser.add_argument("--seeds", type=int, default=8)
    parser.add_argument("--out", type=Path, required=True)
    parser.add_argument(
        "--dispatcher",
        action="store_true",
        help="compare the turnaround dispatcher with immediate personalized and source routing",
    )
    args = parser.parse_args()
    if min(args.seeds, args.workers) < 1:
        parser.error("seeds and workers must be positive")
    jobs, base, background = load_workload(args.trace_dir)
    tasks = [("source", None), ("local-only", None)]
    contrasts = None
    if args.dispatcher:
        tasks.append(("dispatcher", None))
        tasks.extend(("arrival", seed) for seed in range(args.seeds))
        contrasts = [
            (("dispatcher", "none"), ("source", "source")),
            (("arrival", "individual"), ("dispatcher", "none")),
        ]
    else:
        tasks += [
            (m, seed) for seed in [None, *range(args.seeds)] for m in DISPATCH_MODES
        ]
    with ProcessPoolExecutor(args.workers) as pool:
        futures = {
            pool.submit(
                replay_guaranteed,
                jobs,
                base,
                background,
                "arrival" if m == "dispatcher" else m,
                seed,
                0.5,
                arrival_rule=dispatch_by_turnaround if m == "dispatcher" else None,
            ): (m, seed)
            for m, seed in tasks
        }
        schedules = {}
        for future in as_completed(futures):
            key = futures[future]
            s = future.result()
            schedules[key] = s
            print(
                f"{len(schedules)}/{len(tasks)} {key}: {len(s.rows)} enrolled, "
                f"{len(s.local_wait)} local completed",
                flush=True,
            )
    summarize(
        jobs,
        base,
        {k: schedules[k] for k in tasks},
        args.seeds,
        args.out,
        contrasts=contrasts,
    )


if __name__ == "__main__":
    main()
