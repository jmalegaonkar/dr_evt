"""Paired DR_EVT pilot with four evenly spaced or clustered arrivals per three minutes."""

import argparse
import csv
from collections import defaultdict
from dataclasses import dataclass
from fractions import Fraction
from functools import partial
from importlib import import_module
from statistics import mean
from tempfile import TemporaryDirectory

from federated_market.platforms import federation

from ..market import Site, run
from ..placement import net_utility, place
from ..queues.native import execution_seconds
from ..replay.synthetic import PILOT_PROFILES, bid_workload
from .reporting import bootstrap_interval

MODES = ("arrival", "window-one", "window-sequential", "window-joint")
OBJECTIVES = ("turnaround", "utility")


@dataclass
class Sample:
    turnaround_s: float
    utility: float
    submission_utility: float
    federation_wait_s: float
    placements: tuple
    utility_by_job: tuple
    largest_group: int


def mentor_dispatch(batch, sites, now):
    """Call the existing dispatcher's ranking on this pilot's known-duration jobs."""
    (job,) = batch
    compatible = [
        s for s in sites if s.profile.fits(job) and (job.price(s.profile.name) or 0) > 0
    ]
    if not compatible:
        return {}
    mode = "GPU" if "gpu" in job.requires else "CPU"
    perf, systems = [], []
    duration = job.runtime_s or job.limit_s
    for site in compatible:
        p = site.profile
        speed = Fraction(duration, execution_seconds(job, p))
        perf.append({mode: {"predicted": speed, "ground_truth": speed}})
        systems.append(
            {
                "system_id": p.name,
                "capacity": p.exposed_nodes,
                "gpu_enabled": "gpu" in p.hardware,
            }
        )
    module = import_module("multi-cluster.grpc_performance_dispatch")
    choice = module.choose_system(
        {"num_nodes": job.num_nodes, "duration": duration, "limit_time": job.limit_s},
        {"sys_requirement": mode + "-only", "performance": perf},
        systems,
        [s.sim.get_backfill_window() for s in compatible],
        [s.sim.get_prediction_horizon(1.0) for s in compatible],
        wall_time_policy="actual-duration",
    )
    return {} if choice is None else {job.job_id: compatible[choice["index"]]}


def simulate(jobs, decay, dispatch, objective):
    with TemporaryDirectory() as tmp:
        shares = {p.name: 8 / p.total_nodes for p in PILOT_PROFILES}
        profiles = federation(tmp, share=shares, names=shares)
        mode = {"window-one": "window-joint", "mentor": "arrival"}.get(
            dispatch, dispatch
        )
        policy = (
            mentor_dispatch
            if dispatch == "mentor"
            else partial(place, objective=objective, decay=decay)
        )
        largest_group = 0

        def choose(group, sites, now):
            nonlocal largest_group
            largest_group = max(largest_group, len(group))
            return policy(group, sites, now)

        rows = run(
            jobs,
            [Site(p) for p in profiles.values()],
            until_s=jobs[-1].submit_s + 7200,
            dispatch=mode,
            prefix=1 if dispatch == "window-one" else 32,
            choose=choose,
        )
    if len(rows) != len(jobs) or any(row.platform is None for row in rows):
        raise RuntimeError("comparison requires all policies to finish the same cohort")
    native, submission = [], []
    for job, row in zip(jobs, rows, strict=True):
        assert job.job_id == row.job_id
        profile = profiles[row.platform]
        native.append(
            net_utility(job, profile, decay[job.job_id], row.start_s - row.admitted_s)
        )
        submission.append(
            net_utility(job, profile, decay[job.job_id], row.start_s - row.submit_s)
        )
    return Sample(
        mean(r.finish_s - r.submit_s for r in rows),
        mean(native),
        mean(submission),
        mean(r.admitted_s - r.submit_s for r in rows),
        tuple(r.platform for r in rows),
        tuple(native),
        largest_group,
    )


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--seeds", type=int, default=24)
    parser.add_argument("--runs-csv", help="optional per-stream metrics")
    args = parser.parse_args()
    if args.seeds < 1:
        parser.error("--seeds must be positive")
    samples = defaultdict(list)
    for seed in range(args.seeds):
        for shape in ("spread", "burst"):
            jobs, decay = bid_workload(seed, shape)
            samples[shape, "mentor", "turnaround"].append(
                simulate(jobs, decay, "mentor", "turnaround")
            )
            for mode in MODES:
                for objective in OBJECTIVES:
                    samples[shape, mode, objective].append(
                        simulate(jobs, decay, mode, objective)
                    )

    print(
        "arrivals,dispatch,objective,turnaround_s,net_utility,submission_net_utility,federation_wait_s"
    )
    metrics = ("turnaround_s", "utility", "submission_utility", "federation_wait_s")
    for key, group in samples.items():
        print(
            ",".join(
                (*key, *(f"{mean(getattr(s, m) for s in group):.5f}" for m in metrics))
            )
        )
    if args.runs_csv:
        with open(args.runs_csv, "w", newline="", encoding="utf-8") as stream:
            writer = csv.writer(stream, lineterminator="\n")
            writer.writerow(
                (
                    "arrivals",
                    "dispatch",
                    "objective",
                    "seed",
                    "jobs",
                    "largest_group",
                    *metrics,
                )
            )
            for key, group in samples.items():
                for seed, s in enumerate(group):
                    writer.writerow(
                        (
                            *key,
                            seed,
                            len(s.placements),
                            s.largest_group,
                            *(getattr(s, m) for m in metrics),
                        )
                    )

    for shape in ("spread", "burst"):
        for objective in OBJECTIVES:
            mode = "window-joint"
            baselines = ["window-sequential", "arrival", "window-one"]
            if objective == "turnaround":
                baselines.append("mentor")
            for baseline in baselines:
                paired = list(
                    zip(
                        samples[shape, mode, objective],
                        samples[shape, baseline, objective],
                        strict=True,
                    )
                )
                print(
                    shape,
                    objective,
                    mode,
                    "minus",
                    baseline,
                    "turnaround_s",
                    bootstrap_interval(
                        [a.turnaround_s - b.turnaround_s for a, b in paired]
                    ),
                    "utility",
                    bootstrap_interval([a.utility - b.utility for a, b in paired]),
                )
        paired = list(
            zip(
                samples[shape, "window-joint", "utility"],
                samples[shape, "window-joint", "turnaround"],
                strict=True,
            )
        )
        changed = mean(
            a != b
            for u, t in paired
            for a, b in zip(u.placements, t.placements, strict=True)
        )
        gains = [
            a - b
            for u, t in paired
            for a, b in zip(u.utility_by_job, t.utility_by_job, strict=True)
        ]
        print(
            shape,
            "joint utility minus turnaround",
            "turnaround_s",
            bootstrap_interval([u.turnaround_s - t.turnaround_s for u, t in paired]),
            "utility",
            bootstrap_interval([u.utility - t.utility for u, t in paired]),
            "changed_route",
            f"{changed:.2%}",
            "users_gaining",
            f"{mean(g > 1e-9 for g in gains):.2%}",
            "users_losing",
            f"{mean(g < -1e-9 for g in gains):.2%}",
        )


if __name__ == "__main__":
    main()
