"""Search small native queues for groups where free entry order cannot undo a removal.

A group S enters one machine in order pi, behind work that is already running
or queued. Removing a job j is harmless when some order of S minus j starts
every other group member, and every queued job, no later than pi did. When no
such order exists, step values give j a negative externality under group VCG
with free entry order (docs/2026-12-23_full_model_vcg.md).
"""

import argparse
import random
from itertools import permutations
from pathlib import Path

import dr_evt

EMPTY_TRACE = Path(__file__).parents[1] / "queues" / "empty_trace.csv"


def starts(nodes, running, queued, group, policy):
    """Start times of the queued jobs, then the group, on a fresh native queue."""
    params = dr_evt.SimParams()
    params.infile = str(EMPTY_TRACE)
    params.total_nodes = nodes
    params.trace_format = "simple"
    params.timestamp_format = "epoch"
    params.run_time_mode = dr_evt.RunTimeMode.ACTUAL
    params.backfill_policy = getattr(dr_evt.BackfillPolicy, policy)
    params.priority_policy = dr_evt.PriorityPolicy.FCFS
    sim = dr_evt.Simulation(params)

    def requests(jobs):
        return [dr_evt.JobAppendRequest(0, n, "1", d, d) for n, d in jobs]

    sim.append_jobs(requests(running))
    sim.advance_to(0)
    ids = sim.append_jobs(requests(queued + group))
    sim.advance_to(0)
    sim.advance_to(sum(d for _, d in running + queued + group) + 1)
    return [int(s.start_time) for s in sim.get_job_statuses(ids)]


def draw(rng, group_size, max_queued):
    nodes = rng.choice([4, 6, 8])
    running, free = [], nodes
    for _ in range(rng.randint(1, 3)):
        if free <= 1:
            break
        width = rng.randint(1, free - 1)
        running.append((width, rng.randint(50, 5000)))
        free -= width

    def job():
        return rng.randint(1, nodes), rng.randint(30, 8000)

    queued = [job() for _ in range(rng.randint(0, max_queued))]
    return nodes, running, queued, [job() for _ in range(group_size)]


def failure(nodes, running, queued, group, policy, *, protect_queued=True):
    """Return (order, removed) for the first removal no reordering undoes, else None."""
    q = len(queued)
    for order in permutations(range(len(group))):
        before = starts(nodes, running, queued, [group[i] for i in order], policy)
        group_before = dict(zip(order, before[q:]))
        for removed in order:
            rest = [i for i in order if i != removed]

            def undoes(alternative):
                after = starts(nodes, running, queued, [group[i] for i in alternative], policy)
                group_after = dict(zip(alternative, after[q:]))
                return all(group_after[i] <= group_before[i] for i in rest) and (
                    not protect_queued
                    or all(a <= b for a, b in zip(after[:q], before[:q]))
                )

            if not any(undoes(alternative) for alternative in permutations(rest)):
                return order, removed
    return None


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--seed", type=int, default=0)
    parser.add_argument("--trials", type=int, default=5000)
    parser.add_argument("--group-size", type=int, default=3)
    parser.add_argument("--max-queued", type=int, default=3)
    parser.add_argument("--policy", choices=["EASY", "CONSERVATIVE", "NONE"], default="EASY")
    parser.add_argument("--show", type=int, default=1, help="Print this many failing cases.")
    args = parser.parse_args()
    rng = random.Random(args.seed)
    failed = group_hurt = 0
    for _ in range(args.trials):
        case = draw(rng, args.group_size, args.max_queued)
        if failure(*case, args.policy) is None:
            continue
        failed += 1
        hit = failure(*case, args.policy, protect_queued=False)
        group_hurt += hit is not None
        if failed <= args.show:
            nodes, running, queued, group = case
            print(f"{nodes=} {running=} {queued=} {group=} first failure={hit}")
    print(
        f"{args.policy} groups of {args.group_size}, up to {args.max_queued} queued: "
        f"{failed} of {args.trials} fail, {group_hurt} of them hurt a group member"
    )


if __name__ == "__main__":
    main()
