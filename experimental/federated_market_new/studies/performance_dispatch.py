"""Multi-cluster dispatcher ranking used for the placement baseline."""

import math
from fractions import Fraction

from ..platforms import execution_seconds


def estimate_release_wait(window, required_nodes):
    """Return the first projected release with sufficient capacity."""
    available = window.available_nodes
    if available >= required_nodes:
        return 0.0
    for release in window.releases:
        available += release.nodes_released
        if available >= required_nodes:
            return max(0.0, release.time - window.current_time)
    return math.inf


def estimate_wait(window, required_nodes, runtime, prediction_horizon):
    """Estimate wait from immediate EASY fit or queued resource-time."""
    has_waiting_head = window.shadow_time > window.current_time
    can_start_now = window.available_nodes >= required_nodes
    can_backfill_now = can_start_now and (
        not has_waiting_head or window.current_time + runtime < window.shadow_time
    )
    if can_backfill_now:
        return 0.0
    if not has_waiting_head:
        return estimate_release_wait(window, required_nodes)
    return window.shadow_time - window.current_time + prediction_horizon


def dispatcher_wait(job, site, duration):
    """Forecast one arrival's wait from the current native dispatcher snapshot."""
    return estimate_wait(
        site.sim.get_backfill_window(),
        job.num_nodes,
        duration,
        site.sim.get_prediction_horizon(1.0),
    )


def execution_performance(
    workload, system, index, duration=0.0, max_time_limit=math.inf
):
    """Return the fastest predicted compatible mode that meets the runtime cap."""
    performance = workload["performance"][index]
    requirement = workload["sys_requirement"]
    if requirement == "CPU-only":
        value = performance["CPU"]
        return ("CPU", value) if value is not None else None
    if requirement == "GPU-only":
        value = performance["GPU"] if system["gpu_enabled"] else None
        return ("GPU", value) if value is not None else None
    if not system["gpu_enabled"]:
        value = performance["CPU"]
        return ("CPU", value) if value is not None else None
    candidates = [
        (mode, performance[mode])
        for mode in ("CPU", "GPU")
        if performance[mode] is not None
        and duration / performance[mode]["ground_truth"] <= max_time_limit
    ]
    return max(candidates, key=lambda item: item[1]["predicted"], default=None)


def adjusted_time_limit(predicted_limit, actual_duration, maximum_limit):
    """Double a predicted limit until it admits the known runtime or hits the cap."""
    limit = min(predicted_limit, maximum_limit)
    doublings = 0
    while limit < actual_duration and limit < maximum_limit:
        limit = min(limit * 2, maximum_limit)
        doublings += 1
    return limit, doublings


def choose_system(
    job,
    workload,
    systems,
    windows,
    horizons,
    max_time_limit=math.inf,
    dispatch_policy="turnaround",
    wall_time_policy="adapted-limit",
):
    """Choose a feasible system using turnaround or paper Algorithm 2."""
    if dispatch_policy not in {"turnaround", "IPDPS24"}:
        raise ValueError(f"unknown dispatch policy: {dispatch_policy}")
    if wall_time_policy not in {"adapted-limit", "actual-duration"}:
        raise ValueError(f"unknown wall-time policy: {wall_time_policy}")
    candidates = []
    for index, (system, window, horizon) in enumerate(zip(systems, windows, horizons)):
        if job["num_nodes"] > system["capacity"]:
            continue
        execution = execution_performance(
            workload, system, index, job["duration"], max_time_limit
        )
        if execution is None:
            continue
        mode, performance = execution
        predicted_speedup = performance["predicted"]
        ground_truth_speedup = performance["ground_truth"]
        predicted_duration = job["duration"] / predicted_speedup
        actual_duration = job["duration"] / ground_truth_speedup
        if actual_duration > max_time_limit:
            continue
        predicted_limit = job["limit_time"] / predicted_speedup
        actual_limit = job["limit_time"] / ground_truth_speedup
        if wall_time_policy == "actual-duration":
            submitted_limit, doublings = actual_duration, 0
        else:
            submitted_limit, doublings = adjusted_time_limit(
                predicted_limit, actual_duration, max_time_limit
            )
        submitted_limit = math.ceil(submitted_limit)
        if submitted_limit > max_time_limit:
            continue
        wait = estimate_wait(window, job["num_nodes"], submitted_limit, horizon)
        if math.isfinite(wait) or dispatch_policy == "IPDPS24":
            candidates.append(
                {
                    "index": index,
                    "system_id": system["system_id"],
                    "execution_mode": mode,
                    "ground_truth_relative_performance": ground_truth_speedup,
                    "predicted_relative_performance": predicted_speedup,
                    "estimated_wait": wait,
                    "estimated_duration": predicted_duration,
                    "actual_duration": actual_duration,
                    "predicted_time_limit": predicted_limit,
                    "actual_time_limit": actual_limit,
                    "submitted_time_limit": submitted_limit,
                    "time_limit_doublings": doublings,
                    "predicted_turnaround": wait + predicted_duration,
                    "available_now": window.available_nodes >= job["num_nodes"],
                }
            )
    if dispatch_policy == "IPDPS24":
        available = [
            candidate for candidate in candidates if candidate["available_now"]
        ]
        pool = available or candidates
        return max(
            pool,
            key=lambda item: (
                item["predicted_relative_performance"],
                -item["index"],
            ),
            default=None,
        )
    return min(
        candidates,
        key=lambda item: (
            item["predicted_turnaround"],
            item["estimated_wait"],
            item["index"],
        ),
        default=None,
    )


def dispatch_by_turnaround(batch, sites, now):
    """Route one arrival to the compatible site with the lowest estimated turnaround."""
    (job,) = batch
    compatible = [site for site in sites if site.profile.fits(job)]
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
    choice = choose_system(
        {"num_nodes": job.num_nodes, "duration": duration, "limit_time": job.limit_s},
        {"sys_requirement": mode + "-only", "performance": perf},
        systems,
        [s.sim.get_backfill_window() for s in compatible],
        [s.sim.get_prediction_horizon(1.0) for s in compatible],
        wall_time_policy="actual-duration",
    )
    return {} if choice is None else {job.job_id: compatible[choice["index"]]}
