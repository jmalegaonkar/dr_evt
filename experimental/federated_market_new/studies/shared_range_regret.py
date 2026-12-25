"""Unilateral reports evaluated against realized native completion on the five-site replay."""

from pathlib import Path
from random import Random
from tempfile import TemporaryDirectory

import dr_evt

from ..matching import greedy_bid_matching
from ..platforms import execution_seconds
from ..queues.native import Site


def queue_orders(bids, site_count):
    """FIFO indices admitted to each site after every matching pass of one tick."""
    orders = [[] for _ in range(site_count)]
    pending = list(range(len(bids)))
    while pending:
        winners = greedy_bid_matching([bids[i] for i in pending])
        if not winners:
            break
        assigned = set()
        for row, site in winners:
            job = pending[row]
            orders[site].append(job)
            assigned.add(job)
        pending = [i for i in pending if i not in assigned]
    return orders


class CounterfactualQueue:
    """Replay one destination's truthful admissions, substituting one clearing tick."""

    def __init__(self, profile, windows, outcomes, passes, temp):
        self.site = Site(profile)
        self.ticks = list(windows)
        self.requests = {}
        self.orders = {}
        total_limits = 0
        for tick, group in windows.items():
            compatible = [j for j in group if profile.fits(j)]
            requests = self.site._requests(tick, compatible)
            for job, request in zip(compatible, requests, strict=True):
                self.requests[job.job_id] = request
                total_limits += request.limit_time
            placed = [j.job_id for j in group if outcomes[j.job_id].platform == profile.name]
            self.orders[tick] = sorted(placed, key=passes.__getitem__)
        self.drain_s = self.ticks[-1] + total_limits
        # Many independent reports share the full queue history before their tick.
        # Restore a periodic native checkpoint to avoid replaying that history.
        self.starts = {}
        sim = self.site._new_queue()
        if not hasattr(sim, "save_checkpoint"):
            self.starts = dict.fromkeys(self.ticks, (None, 0))
            return
        path, start_index = None, 0
        for index, tick in enumerate(self.ticks):
            if index and index % 128 == 0:
                path = str(Path(temp) / f"{profile.name}-{index}.bin")
                sim.save_checkpoint(path)
                start_index = index
            self.starts[tick] = path, start_index
            if self.orders[tick]:
                sim.advance_to(tick)
                for key in self.orders[tick]:
                    sim.append_jobs([self.requests[key]])
                    sim.advance_to(tick)

    def finish(self, job_id, tick, substituted_order):
        sim = self.site._new_queue()
        target = None
        path, first = self.starts[tick]
        if path is not None:
            sim.load_checkpoint(path)
        for index in range(first, len(self.ticks)):
            now = self.ticks[index]
            order = substituted_order if now == tick else self.orders[now]
            if not order:
                continue
            sim.advance_to(now)
            if target is not None:
                status, = sim.get_job_statuses([target])
                if status.state == dr_evt.JobState.COMPLETED:
                    return int(status.end_time)
                if status.state == dr_evt.JobState.RUNNING:
                    return int(status.start_time) + int(self.requests[job_id].actual_run_time)
            for key in order:
                native_id, = sim.append_jobs([self.requests[key]])
                sim.advance_to(now)
                if key == job_id:
                    target = native_id
        if target is None:
            raise RuntimeError(f"{job_id}: absent from its counterfactual queue")
        sim.advance_to(self.drain_s)
        status, = sim.get_job_statuses([target])
        if status.state != dr_evt.JobState.COMPLETED:
            raise RuntimeError(f"{job_id}: counterfactual failed to finish")
        return int(status.end_time)


def add_bidder_regret(rows, windows, outcomes, passes, preferences, profiles, sample_size):
    """Bound each job's regret and test all single-site floor reports for a sample."""
    indexed = {r["job_id"]: r for r in rows}
    sampled = set(Random(0).sample(sorted(indexed), min(sample_size, len(rows))))
    with TemporaryDirectory() as temp:
        queues = {k: CounterfactualQueue(p, windows, outcomes, passes, temp)
                  for k, p in profiles.items()}
        evaluate_reports(indexed, windows, outcomes, preferences, profiles, sampled, queues)


def evaluate_reports(indexed, windows, outcomes, preferences, profiles, sampled, queues):
    names = list(profiles)
    floors = [p.execution_tariff.per_core_hour for p in profiles.values()]
    controls = set(Random(0).sample(sorted(sampled), min(200, len(sampled))))
    for now, group in windows.items():
        bids = [[job.price(k) for k in names] for job in group]
        truthful = queue_orders(bids, len(names))
        for k, name in enumerate(names):
            if [group[i].job_id for i in truthful[k]] != queues[name].orders[now]:
                raise RuntimeError("matching order disagrees with the original auction")
        for i, job in enumerate(group):
            job_id = job.job_id
            row = indexed[job_id]
            actual = outcomes[job_id]
            pref = preferences[job_id]
            sampled_job = job_id in sampled
            true_utility = row["auction_utility_own_bid"]
            best_utility = max(0.0, true_utility)
            best_report = "withdraw" if true_utility < 0 else "truthful"
            best_finish = None if best_report == "withdraw" else actual.finish_s
            best_payment = 0.0 if best_report == "withdraw" else row["auction_own_bid_bill"]
            guaranteed_gain = best_utility - true_utility
            same_schedule_gain = 0.0
            # Even a winning overbid cannot beat zero local wait or pay below cost.
            ceilings = {
                name: pref.gross(name, now - job.submit_s + execution_seconds(job, profiles[name]))
                - profiles[name].cost(job)
                for name in pref.rates
            }
            for name in sorted(ceilings, key=ceilings.get, reverse=True):
                if name != actual.platform and (not sampled_job or ceilings[name] <= best_utility):
                    continue
                k = names.index(name)
                report = [None] * len(names)
                report[k] = floors[k]
                changed = queue_orders(bids[:i] + [report] + bids[i + 1:], len(names))
                if i not in changed[k]:
                    raise RuntimeError(f"{job_id}: single-site floor offer failed to place")
                same_queue = changed[k] == truthful[k]
                if same_queue:
                    # All earlier and later ticks keep identical routes for fixed rival bids.
                    finish = actual.finish_s
                    if actual.platform != name:
                        raise RuntimeError("unchanged queue contains a different target")
                elif sampled_job and ceilings[name] > best_utility:
                    finish = queues[name].finish(job_id, now, [group[h].job_id for h in changed[k]])
                else:
                    continue
                cost = profiles[name].cost(job)
                utility = pref.gross(name, finish - job.submit_s) - cost
                if same_queue:
                    same_schedule_gain = row["auction_own_bid_bill"] - cost
                    guaranteed_gain = max(guaranteed_gain, same_schedule_gain)
                if utility > best_utility:
                    best_utility = utility
                    best_report, best_finish, best_payment = name, finish, cost
            if job_id in controls and actual.platform is not None:
                queue = queues[actual.platform]
                if queue.finish(job_id, now, queue.orders[now]) != actual.finish_s:
                    raise RuntimeError(f"{job_id}: queue replay missed the truthful finish")
            row.update(
                same_destination_and_finish_saving=same_schedule_gain,
                auction_regret_lower_bound=guaranteed_gain,
                auction_regret_upper_bound=max(0.0, max(ceilings.values(), default=0.0),
                                               true_utility) - true_utility,
                all_floor_reports_tested=sampled_job,
                menu_regret_credits=best_utility - true_utility if sampled_job else None,
                menu_best_report=best_report if sampled_job else None,
                menu_best_finish_s=best_finish if sampled_job else None,
                menu_best_payment=best_payment if sampled_job else None,
            )
