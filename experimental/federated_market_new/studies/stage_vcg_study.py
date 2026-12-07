"""Compare posted and fixed-stage pivot bills on the same recorded arrivals."""

import argparse
from concurrent.futures import ProcessPoolExecutor, as_completed
from dataclasses import replace
from math import fsum, isclose
from pathlib import Path

from ..completion import CompletionAuction, draw_patience
from ..replay.guaranteed import replay_guaranteed
from ..replay.recorded import DAY, TRACE_DIR, load_workload
from ..replay.optional import replay_optional
from .reporting import write_table


def compare(jobs, base, background, seed, service, stage_cost="tariff"):
    mode = "window-matching"
    include_tariff = stage_cost == "tariff"
    if service == "guaranteed":
        args = jobs, base, background, mode, seed, 0.5
        a = replay_guaranteed(*args, include_tariff=include_tariff)
        b = replay_guaranteed(*args, stage_vcg=True, include_tariff=include_tariff)
        if a.local_wait != b.local_wait:
            raise RuntimeError("pricing changed local wait times")
        posted, priced = a.rows, b.rows
    else:
        task = jobs, base, background, mode, seed, "live", 0.5
        _, (a, _) = replay_optional(task, include_tariff=include_tariff)
        _, (b, _) = replay_optional(task, stage_vcg=True, include_tariff=include_tariff)
        posted = [row for row in a if row.submit_s >= DAY]
        priced = [row for row in b if row.submit_s >= DAY]

    cohort = [job for job in jobs if job.submit_s >= DAY]
    auction = CompletionAuction(base, draw_patience((j.user for j in cohort), seed))
    tariffs, bills, values = [], [], []
    for job, p, v in zip(cohort, posted, priced, strict=True):
        if job.job_id != p.job_id or replace(v, charge=p.charge) != p:
            raise RuntimeError("pricing changed the schedule")
        if v.platform is None:
            if p.charge is not None or v.charge is not None:
                raise RuntimeError("unplaced job billed")
            continue
        tariffs.append(p.charge)
        bills.append(v.charge)
        values.append(auction.true_value(job, v.finish_s - job.submit_s))
    deltas = [v - p for v, p in zip(bills, tariffs, strict=True)]
    if service == "optional" and include_tariff and any(d < -1e-9 for d in deltas):
        raise RuntimeError("optional stage charged below tariff")
    revenue = fsum(bills)
    posted_total = fsum(tariffs)
    posted_net = fsum(v - p for v, p in zip(values, tariffs, strict=True))
    priced_net = fsum(v - p for v, p in zip(values, bills, strict=True))
    if not isclose(revenue - posted_total, posted_net - priced_net, abs_tol=1e-8):
        raise RuntimeError("transfer does not reconcile")
    metrics = dict(
        service=service,
        seed=seed,
        enrolled=len(cohort),
        completed=len(bills),
        above_tariff=sum(d > 1e-9 for d in deltas),
        below_tariff=sum(d < -1e-9 for d in deltas),
        negative_bills=sum(p < -1e-9 for p in bills),
        posted_revenue=posted_total,
        vcg_revenue=revenue,
        posted_user_surplus=posted_net,
        vcg_user_surplus=priced_net,
    )
    if not include_tariff:
        metrics["positive_bills"] = sum(p > 1e-9 for p in bills)
    return metrics


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--trace-dir", type=Path, default=TRACE_DIR)
    parser.add_argument("--seeds", type=int, default=8)
    parser.add_argument("--workers", type=int, default=4)
    parser.add_argument("--stage-cost", choices=("tariff", "zero"), default="tariff")
    parser.add_argument(
        "--service", choices=("optional", "guaranteed"), action="append"
    )
    parser.add_argument("--out", type=Path, required=True, help="output CSV")
    args = parser.parse_args()
    if min(args.seeds, args.workers) < 1:
        parser.error("seeds and workers must be positive")
    jobs, base, background = load_workload(args.trace_dir)
    with ProcessPoolExecutor(args.workers) as pool:
        tasks = [
            pool.submit(compare, jobs, base, background, seed, service, args.stage_cost)
            for seed in range(args.seeds)
            for service in (args.service or ("optional", "guaranteed"))
        ]
        rows = []
        for task in as_completed(tasks):
            row = task.result()
            rows.append(row)
            print(row["service"], row["seed"], row["completed"], flush=True)
    rows.sort(key=lambda row: (row["service"], row["seed"]))
    args.out.parent.mkdir(exist_ok=True, parents=True)
    write_table(args.out, rows)


if __name__ == "__main__":
    main()
