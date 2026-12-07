"""Compare joint placements under both patience reports on both queue histories."""

import argparse
from collections import Counter, defaultdict
from concurrent.futures import ProcessPoolExecutor, as_completed
from dataclasses import dataclass
from pathlib import Path

from ..completion import CompletionAuction, draw_patience
from ..replay.guaranteed import replay_guaranteed
from ..replay.recorded import DAY, TRACE_DIR, load_workload
from ..queues.native import execution_seconds
from .reporting import MINUTES_BY_RATE, write_table


class WindowQuotes:
    """Reuse identical native forecasts across reports within one fixed clearing."""

    def __init__(self, site):
        self.site = site
        self.profile = site.profile
        self.starts = {}

    def quote_starts(self, now, jobs):
        key = tuple(j.job_id for j in jobs)
        if key not in self.starts:
            self.starts[key] = self.site.quote_starts(now, jobs)
        return self.starts[key]


@dataclass
class Decisions:
    outcomes: dict
    alternate: dict
    windows: dict
    offers: dict


def replay(jobs, base, background, seed, draws):
    # On population history, evaluate each individual draw. On each individual
    # history, evaluate the population rule. Only the replay's original choice commits.
    probes = {}
    users = {j.user for j in jobs}
    for draw in (range(draws) if seed is None else [None]):
        types = {} if draw is None else draw_patience(users, draw)
        probes[draw] = CompletionAuction(base, types, individual=draw is not None)
    alternate = {draw: {} for draw in probes}
    windows, offers = {}, {}

    def observe(batch, sites, now):
        measured = [j for j in batch if j.submit_s >= DAY]
        if not measured:
            return
        views = [WindowQuotes(s) for s in sites]
        for draw, probe in probes.items():
            placement = probe.joint(batch, views, now, guaranteed=True)
            alternate[draw].update(
                {j.job_id: placement[j.job_id].profile.name for j in measured}
            )
        for job in measured:
            windows[job.job_id] = (now, len(batch))
        if len(batch) == 1 and seed in (None, 0):
            job = batch[0]
            offers[job.job_id] = {
                s.profile.name: (
                    s.quote_starts(now, batch)[0] - job.submit_s,
                    execution_seconds(job, s.profile),
                    s.profile.cost(job),
                )
                for s in views
                if s.profile.fits(job)
            }

    s = replay_guaranteed(
        jobs, base, background, "window-joint", seed, 0.5, observe=observe
    )
    outcomes = {r.job_id: r for r in s.rows}
    if windows.keys() != outcomes.keys() or any(
        v.keys() != windows.keys() for v in alternate.values()
    ):
        raise RuntimeError("missing a fixed-state decision")
    return Decisions(outcomes, alternate, windows, offers)


def classify(original, final, reports_only, queues_only):
    if original == final:
        return "same destination"
    if reports_only == final and queues_only == final:
        return "either change"
    if reports_only == final:
        return "reports only"
    if queues_only == final:
        return "queues only"
    return "combined change only"


def example(job, base, individual, population, baseline, personal, category, half_life):
    """Select contrasting singleton decisions with strict, readable score margins."""
    key = job.job_id
    old, new = baseline.outcomes[key].platform, personal.outcomes[key].platform
    prices = {}
    forecasts = {}
    scores = {}
    for history, record in (("population", baseline), ("individual", personal)):
        forecasts[history] = {
            k: wait + duration for k, (wait, duration, _) in record.offers[key].items()
        }
        prices = {k: charge for k, (_, _, charge) in record.offers[key].items()}
        for report, auction in (("individual", individual), ("population", population)):
            scores[history, report] = {
                k: auction.reported_value(job, elapsed) - prices[k]
                for k, elapsed in forecasts[history].items()
            }
    # Use the original queue for the two price/time examples. For queue feedback,
    # require that changing the history reverses both rankings between these sites.
    old_scores = scores["population", "population"]
    if old_scores[old] - old_scores[new] < 0.01:
        return None
    elapsed = forecasts["population"]
    if (
        category == "reports only"
        and scores["population", "individual"][new]
        - scores["population", "individual"][old]
        >= 0.01
    ):
        if (
            half_life == 120
            and prices[new] > prices[old]
            and elapsed[old] - elapsed[new] >= 600
        ):
            label = "pay for earlier completion"
        elif (
            half_life == float("inf")
            and prices[new] < prices[old]
            and elapsed[new] - elapsed[old] >= 600
        ):
            label = "accept delay for lower price"
        else:
            return None
    elif category == "queues only" and all(
        scores["individual", report][new] - scores["individual", report][old] >= 0.01
        and scores["population", report][old] - scores["population", report][new]
        >= 0.01
        for report in ("population", "individual")
    ):
        label = "queue history reverses ranking"
    else:
        return None
    records = []
    for history, record in (("population", baseline), ("individual", personal)):
        for k, (wait, runtime, charge) in record.offers[key].items():
            r = record.outcomes[key]
            records.append(
                dict(
                    example=label,
                    seed=0,
                    half_life_min=half_life,
                    nodes=job.num_nodes,
                    base_value=base[key],
                    history=history,
                    site=k,
                    forecast_submit_to_start_s=wait,
                    run_s=runtime,
                    charge=charge,
                    population_score=scores[history, "population"][k],
                    individual_score=scores[history, "individual"][k],
                    assigned=int(k == r.platform),
                    realized_turn_s=r.finish_s - r.submit_s if k == r.platform else "",
                )
            )
    return label, records


def summarize(jobs, base, replays, draws, out):
    baseline = replays[None]
    jobs = [j for j in jobs if j.submit_s >= DAY]
    flows, examples = defaultdict(Counter), {}
    population = CompletionAuction(base, {}, individual=False)
    for seed in range(draws):
        personal = replays[seed]
        if baseline.windows != personal.windows:
            raise RuntimeError("paired clearings differ in time or batch size")
        types = draw_patience((j.user for j in jobs), seed)
        truth = CompletionAuction(base, types)
        for j in jobs:
            key = j.job_id
            a, b = baseline.outcomes[key], personal.outcomes[key]
            reports_only = baseline.alternate[seed][key]
            queues_only = personal.alternate[None][key]
            category = classify(a.platform, b.platform, reports_only, queues_only)
            half_life = MINUTES_BY_RATE[types[j.user]]
            singleton = baseline.windows[key][1] == 1
            charge = b.charge - a.charge
            turn = b.finish_s - a.finish_s
            gross = truth.true_value(j, b.finish_s - j.submit_s) - truth.true_value(
                j, a.finish_s - j.submit_s
            )
            c = flows[seed, half_life, a.platform, b.platform, category]
            c.update(
                jobs=1,
                singleton=int(singleton),
                earlier=int(turn < 0),
                later=int(turn > 0),
                gained=int(gross - charge > 1e-9),
                lost=int(charge - gross > 1e-9),
                turn_delta_s=turn,
                charge_delta=charge,
                net_delta=gross - charge,
            )
            if (
                seed == 0
                and singleton
                and a.platform != b.platform
                and len(examples) < 3
            ):
                result = example(
                    j, base, truth, population, baseline, personal, category, half_life
                )
                if result:
                    label, rows = result
                    examples.setdefault(label, rows)
    out.mkdir(parents=True, exist_ok=True)
    rows = [
        dict(
            seed=seed,
            half_life_min=half,
            population_site=old,
            individual_site=new,
            counterfactual=category,
            **c,
        )
        for (seed, half, old, new, category), c in sorted(flows.items())
    ]
    write_table(out / "switches.csv", rows)
    if examples:
        write_table(
            out / "switch_examples.csv",
            [r for group in examples.values() for r in group],
        )


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--trace-dir", type=Path, default=TRACE_DIR)
    parser.add_argument("--seeds", type=int, default=8)
    parser.add_argument("--workers", type=int, default=4)
    parser.add_argument("--out", type=Path, required=True)
    args = parser.parse_args()
    if min(args.seeds, args.workers) < 1:
        parser.error("seeds and workers must be positive")
    jobs, base, background = load_workload(args.trace_dir)
    with ProcessPoolExecutor(args.workers) as pool:
        futures = {
            pool.submit(replay, jobs, base, background, seed, args.seeds): seed
            for seed in [None, *range(args.seeds)]
        }
        replays = {}
        for f in as_completed(futures):
            seed = futures[f]
            replays[seed] = f.result()
            print(f"{len(replays)}/{len(futures)} joint histories finished", flush=True)
    summarize(jobs, base, replays, args.seeds, args.out)


if __name__ == "__main__":
    main()
