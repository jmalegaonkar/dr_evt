"""Measure native queue state at placement under the recorded reference auction."""

import argparse
import csv
from collections import Counter, defaultdict
from concurrent.futures import ProcessPoolExecutor
from functools import partial
from math import isclose
from pathlib import Path
from statistics import fmean

from ..completion import CompletionAuction, draw_patience
from ..platforms import federation
from ..replay.guaranteed import simulate_guaranteed
from ..replay.recorded import DAY, TRACE_DIR, TRACE_STEMS, load_workload
from .reporting import write_table

ARCHIVE = Path(__file__).resolve().parents[1] / "results/guaranteed/runs.csv"


class QueueAudit(CompletionAuction):
    def __init__(self, values, decay):
        super().__init__(values, decay)
        self.states = {}

    def match(self, batch, sites, now, **options):
        placements = super().match(batch, sites, now, **options)
        for job in batch:
            if job.submit_s < DAY or job.job_id not in placements:
                continue
            selected = placements[job.job_id]
            free = selected.sim.get_available_nodes()
            state = "empty_of_free_nodes" if free == 0 else "width_fits"
            if 0 < free < job.num_nodes:
                state = "some_free_insufficient"
            alternative = any(
                s is not selected
                and s.profile.fits(job)
                and s.quote_starts(now, [job])[0] == now
                for s in sites
            )
            self.states[job.job_id] = (
                state,
                selected.sim.get_active_job_count(),
                alternative,
            )
        return placements


def audit(seed, trace_dir):
    jobs, values, background = load_workload(trace_dir)
    auction = QueueAudit(values, draw_patience((j.user for j in jobs), seed))
    schedule = simulate_guaranteed(
        jobs,
        background,
        "window-matching",
        auction,
        federation(".", share=0.5, names=TRACE_STEMS),
        measure_from=DAY,
    )
    # The posted repricing control follows the same routes as stage VCG at fixed reports.
    with ARCHIVE.open(newline="") as f:
        prior = next(
            r
            for r in csv.DictReader(f)
            if r["seed"] == str(seed)
            and r["dispatch"] == "window-matching"
            and r["patience"] == "individual"
        )
    routes = Counter(r.platform for r in schedule.rows)
    if (
        any(routes[k] != int(prior[k]) for k in TRACE_STEMS)
        or not isclose(
            fmean(r.finish_s - r.submit_s for r in schedule.rows),
            float(prior["mean_turn_s"]),
        )
        or not isclose(
            sum(r.charge for r in schedule.rows), float(prior["tariff_total"])
        )
    ):
        raise RuntimeError("instrumented replay differs from the archived schedule")

    groups = defaultdict(list)
    for row in schedule.rows:
        state, waiting, other_ready = auction.states[row.job_id]
        delay = row.start_s - row.admitted_s
        for key in (state, "all"):
            groups[key].append((delay, waiting, other_ready))
    return [
        dict(
            seed=seed,
            selected_state=state,
            jobs=len(group),
            started_later=sum(d > 0 for d, _, _ in group),
            existing_waiters=sum(n > 0 for _, n, _ in group),
            started_later_with_ready_alternative=sum(d > 0 and a for d, _, a in group),
            mean_native_wait_min=fmean(d for d, _, _ in group) / 60,
        )
        for state, group in groups.items()
    ]


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--trace-dir", type=Path, default=TRACE_DIR)
    parser.add_argument("--seeds", type=int, choices=range(1, 9), default=8)
    parser.add_argument("--workers", type=int, default=3)
    parser.add_argument("--out", type=Path, required=True)
    args = parser.parse_args()
    rows = []
    with ProcessPoolExecutor(args.workers) as pool:
        for group in pool.map(
            partial(audit, trace_dir=args.trace_dir), range(args.seeds)
        ):
            rows.extend(group)
            print(f"Verified recorded draw {group[0]['seed']}", flush=True)
    args.out.parent.mkdir(parents=True, exist_ok=True)
    write_table(args.out, rows)


if __name__ == "__main__":
    main()
