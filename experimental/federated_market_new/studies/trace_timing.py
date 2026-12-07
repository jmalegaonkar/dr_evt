"""Replay the three recorded LC arrival streams through the completion auction."""

import argparse
from collections import Counter
from concurrent.futures import ProcessPoolExecutor
from pathlib import Path
from tempfile import TemporaryDirectory

from federated_market.platforms import federation

from ..completion import CompletionAuction, draw_patience
from ..market import DISPATCH_MODES
from ..queues.snapshot import KnownDurationSite
from ..replay.optional import replay_optional
from ..replay.recorded import DAY, TRACE_DIR, TRACE_STEMS, load_workload
from .reporting import write_table


def source_routes(jobs, base, background, share, seeds):
    """Admit every bidder to its recorded site on arrival, without a federation wait."""
    cutoff = jobs[-1].submit_s + 1800
    with TemporaryDirectory() as work:
        profiles = federation(work, names=TRACE_STEMS, share=share)
        sites = {
            k: KnownDurationSite(p, background.get(k, ())) for k, p in profiles.items()
        }
        for job in jobs:
            site = sites[job.source]
            if not site.profile.fits(job):
                raise ValueError(
                    f"recorded source cannot admit {job.job_id} on this share"
                )
            site.advance_to(job.submit_s)
            site.admit(job.submit_s, [job])
        outcomes = {
            r.job_id: r for site in sites.values() for r in site.outcomes(cutoff)
        }
    records = []
    for seed in range(seeds):
        truth = CompletionAuction(base, draw_patience((j.user for j in jobs), seed))
        for day in (1, 2, 3):
            cohort = [(j, outcomes[j.job_id]) for j in jobs if j.submit_s // DAY == day]
            _, metrics = day_observations(cohort, truth)
            records.append(dict(seed=seed, september_day=day + 5, **metrics))
    return records


def day_observations(cohort, truth):
    observation = []
    tariff = 0.0
    destinations = Counter()
    for j, r in cohort:
        if r.platform is None:
            observation.append((None, None, 0.0))
            continue
        elapsed = r.finish_s - j.submit_s
        if not j.submit_s <= r.admitted_s <= r.start_s < r.finish_s:
            raise RuntimeError("invalid native execution times")
        net = truth.true_value(j, elapsed) - r.charge
        observation.append((r.platform, elapsed, net))
        destinations[r.platform] += 1
        tariff += r.charge
    done = sum(destinations.values())
    metrics = dict(
        submitted=len(cohort),
        completed=done,
        unplaced=len(cohort) - done,
        net_total=sum(u for _, _, u in observation),
        turnaround_total_s=sum(t or 0 for _, t, _ in observation),
        tariff_total=tariff,
        negative_net=sum(u < -1e-9 for _, _, u in observation),
        **{k: destinations[k] for k in TRACE_STEMS},
    )
    return observation, metrics


def summarize(jobs, base, sims, seeds, out):
    measurements, contrasts = [], []
    for seed in range(seeds):
        truth = CompletionAuction(base, draw_patience((j.user for j in jobs), seed))
        outcomes = {}
        for (mode, draw, rule), (rows, counts) in sims.items():
            if draw is not None and draw != seed:
                continue
            info = "population" if draw is None else "individual"
            days = {}
            for day in (1, 2, 3):
                cohort = [
                    (j, r)
                    for j, r in zip(jobs, rows, strict=True)
                    if j.submit_s // DAY == day
                ]
                days[day], metrics = day_observations(cohort, truth)
                measurements.append(
                    dict(
                        seed=seed,
                        september_day=day + 5,
                        dispatch=mode,
                        patience=info,
                        prefix_rule=rule,
                        **metrics,
                        solver_calls=counts[day, "calls"],
                        all_expired_calls=counts[day, "all_expired_calls"],
                        heuristic_calls=counts[day, "heuristic"],
                    )
                )
            outcomes[mode, info, rule] = days
        joint = ("window-joint", "individual", "live")
        pairs = [
            ((m, "individual", "live"), (m, "population", "live"))
            for m in DISPATCH_MODES
        ]
        pairs += [
            (joint, (m, "individual", "live")) for m in DISPATCH_MODES if m != joint[0]
        ]
        pairs += [
            (joint, ("window-joint", "individual", "strict")),
            (
                ("window-joint", "population", "live"),
                ("window-joint", "population", "strict"),
            ),
        ]
        for a, b in pairs:
            for day in (1, 2, 3):
                obs = list(zip(outcomes[a][day], outcomes[b][day], strict=True))
                both = [(x, y) for x, y in obs if x[0] and y[0]]
                contrasts.append(
                    dict(
                        seed=seed,
                        september_day=day + 5,
                        arm="/".join(a),
                        baseline="/".join(b),
                        jobs=len(obs),
                        net_delta=sum(x[2] - y[2] for x, y in obs),
                        common=len(both),
                        rerouted=sum(x[0] != y[0] for x, y in both),
                        common_time_delta_s=sum(x[1] - y[1] for x, y in both),
                        common_net_delta=sum(x[2] - y[2] for x, y in both),
                        only_arm=sum(bool(x[0]) and not y[0] for x, y in obs),
                        only_baseline=sum(bool(y[0]) and not x[0] for x, y in obs),
                    )
                )
    out.mkdir(parents=True, exist_ok=True)
    measurements.sort(
        key=lambda r: (
            r["seed"],
            r["dispatch"],
            r["patience"],
            r["prefix_rule"],
            r["september_day"],
        )
    )
    write_table(out / "runs.csv", measurements)
    write_table(out / "paired.csv", contrasts)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--trace-dir", type=Path, default=TRACE_DIR)
    parser.add_argument("--seeds", type=int, default=8)
    parser.add_argument("--workers", type=int, default=4)
    parser.add_argument("--share", type=float, default=0.5)
    parser.add_argument(
        "--background",
        action="store_true",
        help="replay other started attempts in their recorded site's queue",
    )
    parser.add_argument("--out", type=Path, required=True)
    args = parser.parse_args()
    if args.seeds < 1 or args.workers < 1 or not 0 < args.share <= 1:
        parser.error("positive seeds, workers and share <= 1 required")
    jobs, base, background = load_workload(args.trace_dir)
    tasks = [
        (
            jobs,
            base,
            background if args.background else {},
            mode,
            seed,
            rule,
            args.share,
        )
        for seed in [None, *range(args.seeds)]
        for mode in DISPATCH_MODES
        for rule in (("live", "strict") if mode != "arrival" else ("live",))
    ]
    with ProcessPoolExecutor(args.workers) as pool:
        sims = {}
        for key, results in pool.map(replay_optional, tasks):
            sims[key] = results
            print(
                *key,
                "completed incl warm-up",
                sum(r.platform is not None for r in results[0]),
                flush=True,
            )
    summarize(jobs, base, sims, args.seeds, args.out)
    fixed = source_routes(
        jobs, base, background if args.background else {}, args.share, args.seeds
    )
    write_table(args.out / "source_routes.csv", fixed)


if __name__ == "__main__":
    main()
