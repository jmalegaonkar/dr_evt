"""Compare per-machine rate bids on one closed, two-job native queue window."""

from dataclasses import replace
from functools import partial
from itertools import product
from math import exp, fsum, inf, log
from tempfile import TemporaryDirectory

from ..bids import Decision, job_value
from ..jobs import Job
from ..market import run
from ..matching import match_stage, pivot_charge
from ..platforms import Platform, execution_seconds
from ..queues.native import Site


class PlatformA(Platform):
    name = "A"
    total_nodes = 1
    price_per_node_hour = 1
    hardware = frozenset({"cpu", "accelerator"})
    speed = {"cpu": 1}


class PlatformB(PlatformA):
    name = "B"
    hardware = frozenset({"cpu"})


HOUR = 3600
PATIENT = Job("patient", 0, 1, HOUR, {"A": 10, "B": 4})
URGENT = Job("urgent", 0, 1, HOUR, {"A": 81}, frozenset({"accelerator"}))
JOBS = (PATIENT, URGENT)
DECAY = {"patient": 0.0, "urgent": log(9)}


def sites_at_clearing(root):
    sites = [Site(PlatformA(root)), Site(PlatformB(root))]
    sites[1].admit(0, [Job("local", 0, 1, HOUR, {})])
    return sites


def value(job, profile, finish_s, decay):
    elapsed_h = (finish_s - job.submit_s) / HOUR
    return job_value(job, profile) * exp(-decay[job.job_id] * elapsed_h)


def choose_pass(jobs, sites, now, *, pivot):
    """Also serves FIFO greedy when the controller supplies one job at a time."""
    scores = []
    for job in jobs:
        row = []
        for site in sites:
            profile = site.profile
            if not profile.fits(job) or job.price(profile.name) is None:
                row.append(-inf)
                continue
            start, = site.quote_starts(now, [job])
            finish = start + execution_seconds(job, profile)
            row.append(value(job, profile, finish, DECAY) - profile.cost(job))
        scores.append(row + [0.0] * len(jobs))
    winners = match_stage(scores, len(sites), guaranteed=True)
    decisions = []
    for i, k in winners:
        profile = sites[k].profile
        bill = profile.cost(jobs[i])
        if pivot:
            bill = pivot_charge(scores, winners, i, len(sites), True, bill)
        decisions.append(Decision(jobs[i].job_id, profile.name, bill))
    return decisions


def forecast_plan(root, orders):
    """Verify each forecast against an independent execution at the same state."""
    sites = sites_at_clearing(root)
    forecasts = {}
    for site, jobs in zip(sites, orders, strict=True):
        if not jobs:
            continue
        starts = site.quote_starts(0, jobs)
        site.admit(0, jobs)
        actual = {r.job_id: r for r in site.outcomes(0)}
        for job, start in zip(jobs, starts, strict=True):
            finish = start + execution_seconds(job, site.profile)
            row = actual[job.job_id]
            if (start, finish) != (row.start_s, row.finish_s):
                raise AssertionError("native execution disagrees with the quote")
            forecasts[job.job_id] = (site.profile, finish)
    return forecasts


def net_values(plan, reports, decay):
    return {
        name: value(reports[name], site, finish, decay) - site.cost(reports[name])
        for name, (site, finish) in plan.items()
    }


def choose_window(plans, absent, reports, decay):
    """Exact welfare and signed pivot bills on the public menu of complete plans."""
    weights = [net_values(plan, reports, decay) for plan in plans]
    index = max(range(len(plans)), key=lambda i: fsum(weights[i].values()))
    chosen = plans[index]
    bills = {}
    for name, (site, _) in chosen.items():
        without = max(fsum(net_values(p, reports, decay).values()) for p in absent[name])
        others = fsum(v for j, v in weights[index].items() if j != name)
        bills[name] = site.cost(reports[name]) + without - others
    return chosen, bills


def show(label, plan, bills, truth):
    gross = fsum(value(truth[n], site, t, DECAY) for n, (site, t) in plan.items())
    times = [plan[j.job_id][1] / HOUR for j in JOBS]
    destinations = [plan[j.job_id][0].name for j in JOBS]
    payments = [round(bills[j.job_id], 3) for j in JOBS]
    print(label, *destinations, *times, round(gross, 3), *payments, sep=",")


def check_deviations(menu, absent, truth, chosen, bills):
    """Test each user's rate vector and patience against fixed truthful rivals."""
    tested = 0
    for job in JOBS:
        name = job.job_id
        site, finish = chosen[name]
        baseline = value(job, site, finish, DECAY) - bills[name]
        for factors in product((0.5, 1, 2), repeat=len(job.bid)):
            rates = {
                k: v * factor for (k, v), factor in zip(job.bid.items(), factors, strict=True)
            }
            reports = {**truth, name: replace(job, bid=rates)}
            for decay in (0, log(2), log(9)):
                if rates == job.bid and decay == DECAY[name]:
                    continue
                alt, charges = choose_window(menu, absent, reports, {**DECAY, name: decay})
                site, finish = alt[name]
                utility = value(job, site, finish, DECAY) - charges[name]
                if utility > baseline + 1e-9:
                    raise AssertionError(f"{name} gained {utility - baseline}")
                tested += 1
    return tested


def main():
    truth = {j.job_id: j for j in JOBS}
    with TemporaryDirectory() as root:
        # Exhaustive for this hardware: urgent can use only A, patient either site.
        fifo = [
            forecast_plan(root, (JOBS, ())),
            forecast_plan(root, ((URGENT,), (PATIENT,))),
        ]
        all_orders = fifo + [forecast_plan(root, ((URGENT, PATIENT), ()))]
        absent = {
            "patient": [forecast_plan(root, ((URGENT,), ()))],
            "urgent": [
                forecast_plan(root, ((PATIENT,), ())),
                forecast_plan(root, ((), (PATIENT,))),
            ],
        }
        print("rule,patient_site,urgent_site,patient_finish_h,urgent_finish_h,"
              "gross,bill_patient,bill_urgent")
        for dispatch, pivot in [
            ("window-sequential", False),
            ("window-matching", False),
            ("window-matching", True),
        ]:
            sites = sites_at_clearing(root)
            profiles = {s.profile.name: s.profile for s in sites}
            rows = run(JOBS, sites, until_s=0, dispatch=dispatch,
                       choose=partial(choose_pass, pivot=pivot))
            plan = {r.job_id: (profiles[r.platform], r.finish_s) for r in rows}
            bills = {r.job_id: r.charge for r in rows}
            show(dispatch + ("-pivot" if pivot else "-posted"), plan, bills, truth)

        for label, menu in [
            ("whole-window-fifo", fifo),
            ("whole-window-all-orders", all_orders),
        ]:
            chosen, bills = choose_window(menu, absent, truth, DECAY)
            show(label, chosen, bills, truth)
            tested = check_deviations(menu, absent, truth, chosen, bills)
            print(f"# {label}: {tested} unilateral deviations, none profitable")


if __name__ == "__main__":
    main()
