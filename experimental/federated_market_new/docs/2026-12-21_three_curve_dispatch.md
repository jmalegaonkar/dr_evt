# Earliest finish or highest user utility on the same 5,000 jobs?

The basic dispatcher finished jobs in 40.39 minutes on average. Routing each job by its own utility raised that to 44.86 minutes and lowered the average bill from 1.896 to 1.368 credits. The saved preferences valued the earlier completions at an average of 0.020 credits per job, while the difference in bills was 0.528 credits. All 5,000 jobs completed in each replay. [Summary](../results/three_curve_dispatch/summary.csv)

## What each dispatcher knew

We restored the same jobs, arrival order, hardware requirements and preferences in both replays. The arrivals form one constructed day from five sites' traces. The saved exclusive partitions contain 22 Corona nodes, 290 Dane, 6 Matrix, 6 Tioga and 300 Tuolumne. Each replay starts with empty queues, has no additional local traffic and runs until every job finishes. Values, patience and accelerator requirements were assigned when the population was built. [Population and capacity](../populations/three_curves_5000/README.md)

At the instant a job arrives, both dispatchers filter by compatible hardware and partition width. For every eligible queue they use the existing multi-cluster dispatcher's forecast. This estimates the wait from available nodes, scheduled releases and the EASY backfill window. Both dispatchers know the speed-scaled modeled runtime. Once the dispatcher chooses a site, its native FCFS/EASY scheduler accepts the job immediately and controls its actual start. A second arrival at the same timestamp sees the first admission. [Basic dispatcher](../studies/performance_dispatch.py) · [Queue implementation](../queues/native.py)

- **Basic** minimizes predicted turnaround, the estimated wait plus runtime. Ties go to lower wait and then platform order.
- **Utility** maximizes the job's saved completion value at that predicted turnaround minus its posted execution bill. Equal utility scores follow platform order. For both dispatchers the bill is the per-core-hour tariff times allocated cores times hours actually run. Each job receives a placement even when every eligible route gives negative predicted utility. [Placement and evaluation](../studies/three_curve_dispatch.py)

## What happened

Each cell gives **basic → utility**. Turnaround is actual time from submission to completion. Net utility is the job's modeled value at actual completion minus its bill.

| Job type | Jobs | Mean turnaround (min) | Mean bill (credits) | Mean net utility (credits) | Finished before cutoff |
|---|---:|---:|---:|---:|---:|
| All | 5,000 | 40.39 → 44.86 | 1.896 → 1.368 | −0.844 → −0.336 | 3,337 → 3,335 of 3,354 eligible |
| Linear | 1,613 | 38.83 → 44.01 | 1.627 → 0.834 | −0.886 → −0.107 | 1,604 → 1,604 |
| Exponential | 1,646 | 40.78 → 44.24 | 2.588 → 2.322 | −1.265 → −1.006 | No cutoff |
| Hard cutoff | 1,741 | 41.48 → 46.24 | 1.491 → 0.961 | −0.406 → +0.086 | 1,733 → 1,731 |

Of the extra 4.47 minutes per job, 1.61 came from longer queue waits and 2.86 from longer execution. The 95th percentile of turnaround moved from 221.95 to 222.10 minutes. The number of jobs that started immediately fell from 4,617 to 3,709. [Job-level placements](../results/three_curve_dispatch/placements.csv)

| Platform | Basic jobs | Utility jobs |
|---|---:|---:|
| Corona | 162 | 0 |
| Dane | 215 | 77 |
| Matrix | 87 | 0 |
| Tioga | 86 | 0 |
| Tuolumne | 4,450 | 4,923 |

The first arrival illustrates the choice with both queues empty. Tioga finished the one-node GPU job in 45 seconds and charged 0.09624 credits. Tuolumne took 95 seconds and charged 0.02001 credits. The job's linear curve gave those completions values of 0.07145 and 0.07143 credits. For this job, paying the premium bought 50 seconds and only 0.00002 credits of additional value.

Across the full day, 522 jobs changed destinations between policies. Of these, 508 paid less and gained utility. Another 659 stayed on the same platform and lost utility because their queue timing changed. In total, 526 jobs gained net utility, 673 lost it and 3,801 had the same utility to within 10⁻¹⁰ credits. The 144-node job accounting for 27.7% of reference node-hours had identical outcomes under both rules. Its bill of 2,357.93 credits and net utility of −1,620.11 credits contribute substantially to the negative means, while its own contribution to the difference between policies is zero. [Job-level placements](../results/three_curve_dispatch/placements.csv)

## How much did the preference information matter?

We checked the selected site's execution bill against the lowest bill on any compatible share for each job. The basic dispatcher chose a least-cost platform for 4,459 jobs. The utility dispatcher did so for **4,946 of 5,000**. The other 54 utility placements were all on Dane, and their combined premium above the lowest feasible bills was 8.13 credits.

### Cheapest-compatible dispatch

We ran a third dispatcher on fresh queues with the same jobs, arrival order, execution tariffs and federated shares. It chose the compatible platform with the lowest total execution bill for that job. Ties went to earliest predicted finish, then shortest predicted wait, then platform order. All 5,000 jobs had a unique minimum when checked in exact tariff units. The policy sent 4,977 jobs to Tuolumne and 23 to Dane. We paired these outcomes with the two saved runs by job ID. [Cheapest-compatible placements](../results/three_curve_dispatch/cheapest_placements.csv) · [Results by job type](../results/three_curve_dispatch/cheapest_summary.csv)

| Dispatcher | Mean turnaround (min) | Mean wait (min) | Mean gross value (credits) | Mean bill (credits) | Mean net utility (credits) |
|---|---:|---:|---:|---:|---:|
| Earliest finish | 40.393 | 0.766 | 1.05224 | 1.89591 | −0.84366 |
| Cheapest compatible | 45.056 | 2.626 | 1.03199 | 1.36628 | −0.33428 |
| Individual utility | 44.859 | 2.375 | 1.03194 | 1.36790 | −0.33596 |

Using individual utility in place of cheapest-compatible dispatch saved 11.8 seconds per job on average and cost an extra 8.13 credits over the full cohort. Realized gross value also fell by 0.25 credits across the cohort, giving an aggregate net utility loss of 8.37 credits. The same 1,604 linear and 1,731 hard-cutoff jobs finished before their cutoffs under both policies.

All 54 route changes sent jobs from Tuolumne to Dane. Fifty of those jobs finished earlier. All 54 had lower realized net utility under utility dispatch. Their combined net loss was 8.64 credits. For the 4,946 jobs whose destination stayed the same, the different queue timings produced a combined net gain of 0.26 credits. In total, 218 jobs gained net utility, 67 lost it and 4,715 tied within 10⁻¹⁰ credits.

**The first differing decision.** At 12:44:54, the same 2,766 preceding jobs had been sent to the same destinations under both rules. A four-node linear job from Dane arrived. Reconstructing the two queues immediately before admission gave the following numbers.

| Platform | Forecast wait | Actual wait | Actual runtime | Actual turnaround | Bill (credits) |
|---|---:|---:|---:|---:|---:|
| Tuolumne | 4 h 12 min 25 s | 1 min 24 s | 2 min 18 s | 3 min 42 s | 0.11629 |
| Dane | 0 s | 0 s | 3 min 43 s | 3 min 43 s | 0.15818 |

Tuolumne had zero free nodes at arrival. Its projected delay to the head reservation was 8,423 seconds and the queue horizon added 6,722 seconds. That forecast made Dane look worth the premium. In the cheapest-compatible replay, the local scheduler started this job after 84 seconds. Tuolumne finished one second earlier and charged less. This example identifies a forecast error with a common queue history. Later paired outcomes include the effects of previous route changes. [Wait estimation](../studies/performance_dispatch.py)

For this constructed day, the cheapest-compatible dispatcher captured the improvement in mean net utility over earliest finish. Giving the dispatcher the saved preferences reduced mean turnaround slightly and produced a slightly lower mean net utility. One day of arrivals with assigned preferences and known modeled runtimes does not establish how often these tradeoffs arise at a centre.

## Reproduce

Run from the repository root using the Python environment built for the native `dr_evt` extension.

```sh
study=experimental/federated_market_new
PYTHONPATH=install/lib/python:experimental python -B -m federated_market_new.studies.three_curve_dispatch --population "$study/populations/three_curves_5000" --out "$study/results/three_curve_dispatch"
PYTHONPATH=install/lib/python:experimental python -B -m federated_market_new.studies.three_curve_dispatch --population "$study/populations/three_curves_5000" --out "$study/results/three_curve_dispatch" --policy cheapest
```

The driver reads the saved population and partitions, then writes both outcomes for every job and their summaries. The completed outputs were checked against each job's saved eligibility and completion curve, the per-core-hour bill, same-timestamp admission and the node capacity of each queue throughout execution. [Driver](../studies/three_curve_dispatch.py) · [Placements](../results/three_curve_dispatch/placements.csv) · [Summary](../results/three_curve_dispatch/summary.csv)
