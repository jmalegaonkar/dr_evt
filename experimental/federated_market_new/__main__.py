"""Run one federation job stream and print its queue and execution timestamps."""

import argparse
import csv
import sys
from dataclasses import astuple, fields
from functools import partial
from math import isfinite
from tempfile import TemporaryDirectory

from federated_market.jobs import read_jobs
from federated_market.platforms import PROFILES, federation

from .completion import CompletionAuction, draw_patience
from .market import DISPATCH_MODES, Outcome, Site, clear, run
from .placement import net_utility, place


def argument_parser():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("jobs", help="job stream in federated_market CSV format")
    parser.add_argument(
        "--platform",
        choices=PROFILES,
        action="append",
        required=True,
        help="repeat for each participating site",
    )
    parser.add_argument(
        "--share", type=float, default=1.0, help="fraction of each site's nodes"
    )
    parser.add_argument(
        "--prefix", type=int, default=32, help="jobs considered per clearing"
    )
    parser.add_argument(
        "--dispatch",
        choices=DISPATCH_MODES,
        default="window-joint",
    )
    parser.add_argument(
        "--objective",
        choices=("static", "turnaround", "utility", "completion"),
        default="static",
    )
    parser.add_argument(
        "--payment",
        choices=("posted", "stage-vcg"),
        default="posted",
        help="total bill for queue admission (stage-vcg requires completion matching)",
    )
    parser.add_argument(
        "--stage-cost",
        choices=("tariff", "zero"),
        default="tariff",
        help="public cost used by stage VCG; zero maximizes gross completion value",
    )
    parser.add_argument(
        "--guaranteed",
        action="store_true",
        help="require placement of every compatible job in the selected completion batch",
    )
    parser.add_argument(
        "--patience-seed",
        type=int,
        default=0,
        help="seed for a fixed patience draw per user in the completion model",
    )
    parser.add_argument(
        "--population-patience",
        action="store_true",
        help="score completion using the population curve and evaluate using each user's draw",
    )
    parser.add_argument(
        "--until",
        type=int,
        required=True,
        metavar="SECONDS",
        help="last time at which admissions may clear",
    )
    return parser


def validate_options(args, parser):
    if len(set(args.platform)) != len(args.platform):
        parser.error("each platform must appear once")
    if args.payment == "stage-vcg" and args.dispatch != "window-matching":
        parser.error("--payment stage-vcg requires --dispatch window-matching")
    if args.stage_cost == "zero" and args.payment != "stage-vcg":
        parser.error("--stage-cost zero requires --payment stage-vcg")
    if (
        args.dispatch == "window-matching"
        or args.population_patience
        or args.guaranteed
    ) and args.objective != "completion":
        parser.error(
            "window-matching, population-patience and guaranteed require --objective completion"
        )


def read_completion_auction(path, jobs, seed, *, individual):
    with open(path, newline="", encoding="utf-8") as stream:
        reader = csv.DictReader(stream)
        if "base_value" not in (reader.fieldnames or ()):
            raise ValueError(
                "completion utility requires a base_value column in total credits"
            )
        base = {row["job_id"]: float(row["base_value"]) for row in reader}
    return CompletionAuction(
        base,
        draw_patience((j.user for j in jobs), seed),
        individual=individual,
    )


def read_wait_decay(path):
    with open(path, newline="", encoding="utf-8") as stream:
        decay = {
            row["job_id"]: float(row.get("lambda_per_hour") or 0)
            for row in csv.DictReader(stream)
        }
    if any(value < 0 or not isfinite(value) for value in decay.values()):
        raise ValueError("lambda_per_hour must be finite and nonnegative")
    return decay


def write_outcomes(outcomes, jobs, profiles, objective, auction, decay):
    """Write native timestamps and the realized utility on the requested clock."""
    writer = csv.writer(sys.stdout, lineterminator="\n")
    header = [field.name for field in fields(Outcome)]
    if objective == "static":
        writer.writerow(header)
        writer.writerows(astuple(row) for row in outcomes)
        return
    writer.writerow(header + ["turnaround_s", "net_utility"])
    by_id = {job.job_id: job for job in jobs}
    for row in outcomes:
        extra = (None, None)
        if row.platform is not None:
            job = by_id[row.job_id]
            elapsed = row.finish_s - row.submit_s
            if objective == "completion":
                net = auction.true_value(job, elapsed) - row.charge
            else:
                net = net_utility(
                    job,
                    profiles[row.platform],
                    decay[row.job_id],
                    row.start_s - row.admitted_s,
                )
            extra = (elapsed, net)
        writer.writerow(astuple(row) + extra)


def main():
    parser = argument_parser()
    args = parser.parse_args()
    validate_options(args, parser)
    try:
        with TemporaryDirectory() as tmp:
            profiles = federation(tmp, share=args.share, names=args.platform)
            sites = [Site(profile) for profile in profiles.values()]
            jobs = read_jobs(args.jobs)
            auction = None
            decay = {}
            choose = clear
            if args.objective == "completion":
                auction = read_completion_auction(
                    args.jobs,
                    jobs,
                    args.patience_seed,
                    individual=not args.population_patience,
                )
                choose = (
                    partial(
                        auction.match,
                        guaranteed=args.guaranteed,
                        stage_vcg=args.payment == "stage-vcg",
                        include_tariff=args.stage_cost == "tariff",
                    )
                    if args.dispatch == "window-matching"
                    else partial(auction.joint, guaranteed=args.guaranteed)
                )
            elif args.objective != "static":
                decay = read_wait_decay(args.jobs)
                choose = partial(place, objective=args.objective, decay=decay)
            outcomes = run(
                jobs,
                sites,
                until_s=args.until,
                prefix=args.prefix,
                dispatch=args.dispatch,
                choose=choose,
            )
    except ValueError as error:
        parser.error(str(error))
    write_outcomes(outcomes, jobs, profiles, args.objective, auction, decay)


if __name__ == "__main__":
    main()
