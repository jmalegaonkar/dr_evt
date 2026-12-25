# Starting value for 5,000 submitted jobs

We model a submitted job as worth the cost of a basic run plus a private premium if its result were available immediately. The previous population drew the entire starting value independently of local tariffs. That left 2,056 of its 5,000 jobs worth less at time zero than their cheapest possible execution bill. The traces establish that these jobs ran. They provide no observations of what their users would have paid. [Original population](../three_curves_5000/README.md) · [Model note, sections 2–3](../../JobTypePriors%201.pdf)

## How a job gets its value

1. Determine which of the five federated shares can run the job, using its node count and hardware requirements. Price execution on each eligible share at its public per-core-hour tariff times cores per node, allocated nodes and modeled local runtime in hours. The **reference bill** is the lowest of those bills, computed once at population creation with the posted tariffs and saved shares. Queue conditions play no part in it.
2. Keep the job's original private draw as a **premium**. Its rate is uniform from 0.001 to 1 credit per reference node-hour. Multiplying by the job's reference node-hours gives its premium in credits. The saved starting value is **reference bill + private premium**, the same total on every compatible platform.
3. At dispatch, apply the job's saved linear, exponential or hard-cutoff curve to the whole starting value. At evaluation, apply that curve at actual turnaround and subtract the execution bill on the selected platform. The premium represents part of the user's assumed valuation. The user pays only the site's posted execution charge.

For example, the second job in the file has a reference bill of 0.011376 credits and a private premium of 0.006825 credits. Its starting value is 0.018201 credits. This job has a hard cutoff, so a completion before its deadline on the cheapest site earns the premium as net utility. A completion after its deadline earns zero gross value and incurs the bill. [Saved values and job records](jobs.csv)

This calibration models a population willing to cover a basic run at instantaneous completion. It does not establish that those users would accept every platform or wait. The entire value can still decay during execution or in the queue. Across these jobs the median starting value is 2.21 times the reference bill. All dispatchers read the frozen values. A later experiment can therefore vary tariffs or capacity while using the same private values. [Generator and loader](../../replay/three_curve_population.py)

## Dispatcher results

Both populations contain the same 5,000 trace jobs in the same arrival order. The hardware requirements, node counts, runtimes, limits, curve families, patience draws and five platform shares match job by job. Each replay dispatched one job at its arrival to an independent FCFS/EASY queue and drained all jobs. [Capacity](capacity.csv) · [Trace counts](sources.csv) · [Previous comparison](../../docs/2026-12-21_three_curve_dispatch.md)

| Placement rule | Mean turnaround (min) | Mean bill (credits) | Mean net utility (credits) | Jobs with negative net utility, old → new |
|---|---:|---:|---:|---:|
| Earliest predicted finish | 40.39 | 1.8959 | 0.1900 | 2,304 → 414 |
| Cheapest compatible | 45.06 | 1.3663 | 0.6847 | 2,107 → 73 |
| Individual utility | 44.79 | 1.3700 | 0.6806 | 2,116 → 86 |

Every basic and cheapest placement, start, finish and bill matched the corresponding archived run. Their change in net utility comes entirely from assigning the same results a different value. For cheapest-compatible dispatch, 19 of the 73 negative-utility jobs lost all value at a cutoff. The other 54 retained positive value below their bill. Calculating utility with zero queue wait on each job's assigned site still leaves 68 of the 73 below zero because their curves include execution time. [Cheapest-compatible summary](../../results/three_curve_dispatch_cost_based/cheapest_summary.csv) · [Placements](../../results/three_curve_dispatch_cost_based/cheapest_placements.csv)

Utility-based dispatch sent 61 jobs to a different site than it did with the original values. Against cheapest-compatible dispatch under the new values, it changed 113 destinations and saved an average of 16 seconds across the full cohort. Its mean realized net utility was 0.0041 credits lower per job. Of those 113 rerouted jobs, 102 finished earlier and all 113 paid more than the extra completion value they actually received relative to the cheapest replay. These are paired comparisons between two queue histories on one constructed day. [Basic and utility summaries](../../results/three_curve_dispatch_cost_based/summary.csv) · [Placements](../../results/three_curve_dispatch_cost_based/placements.csv)

## Reproduce

From the repository root, use the Python environment for the native `dr_evt` extension. The three commands generate the population, run the basic and utility dispatchers, and run cheapest-compatible dispatch.

```sh
export PYTHONPATH=install/lib/python:experimental
python -B -m federated_market_new.replay.three_curve_population --count 5000 --seed 0 --value-model cost-plus --out experimental/federated_market_new/populations/three_curves_5000_cost_based
python -B -m federated_market_new.studies.three_curve_dispatch
python -B -m federated_market_new.studies.three_curve_dispatch --policy cheapest
```
