# Choosing by posted bill or completion utility as Tuolumne fills up

We replayed the same 5,000 jobs on five platforms. Only Tuolumne's share changed, from 300 to 225 to 150 nodes. Corona had 22 nodes, Dane 290, Matrix 6 and Tioga 6. The widest job needed 144 nodes, so every job had the same compatible platforms at all three sizes. Every replay started with empty queues, placed one job at its arrival and ran the local FCFS/EASY queues to completion. [Population](../populations/three_curves_5000_cost_based/README.md) · [Study driver](../studies/tuolumne_capacity.py)

## The two rules

- **Lowest bill** picks the compatible platform with the cheapest total execution charge for that job. The charge accounts for its width, the site's billable cores per node, posted tariff and modeled execution time. All 5,000 jobs had a unique cheapest platform. This policy sent 4,977 jobs to Tuolumne and 23 to Dane at every size.
- **Highest completion utility** picks the compatible platform with the largest predicted fraction of value retained at completion. The score ranges from 0 to 1 and weights each job equally in the reported mean. A job with patience β retains max(0, 1 − T/β) for a linear curve, exp(−T/β) for an exponential curve, or 1 before its hard cutoff and 0 thereafter. T includes the dispatcher's forecast queue wait and modeled runtime. Equal scores go to the lowest bill, then earliest predicted finish, shortest predicted wait and platform order. For a hard-cutoff job, this picks the cheapest site expected to meet the cutoff whenever one exists.

Jobs pay the posted execution charge under both rules. Scores and evaluation use only the job's saved curve and patience for time preference. The private monetary value and willingness-to-pay premium in the population file play no role. Realized completion utility uses each job's actual simulated finish time. [Routing](../studies/forecast_objective.py) · [Wait forecast](../studies/performance_dispatch.py)

## Results

Each row includes all 5,000 jobs. The hard-cutoff column counts timely finishes among 1,741 jobs with that curve.

| Tuolumne nodes | Rule | Mean turnaround (min) | Mean completion utility | Mean bill (credits) | Hard cutoffs met |
|---:|---|---:|---:|---:|---:|
| 300 | Lowest bill | 45.06 | 98.14% | 1.3663 | 1,731 |
| 300 | Highest completion utility | 46.24 | 98.06% | 1.8494 | 1,732 |
| 225 | Lowest bill | 91.66 | 96.26% | 1.3663 | 1,724 |
| 225 | Highest completion utility | 63.55 | 97.41% | 2.2508 | 1,729 |
| 150 | Lowest bill | 220.13 | 92.05% | 1.3663 | 1,701 |
| 150 | Highest completion utility | 96.64 | 96.06% | 2.3297 | 1,726 |

At 300 nodes, cheapest routing had the lower bill, shorter mean turnaround and slightly higher mean completion utility. At 225 and 150 nodes, the rule using completion utility reduced turnaround by 31% and 56% and raised mean utility by 1.15 and 4.01 percentage points. Average bills rose by 65% and 71%, respectively. The experiment measures the extra credits and time saved separately.

At 150 nodes, the utility rule changed 1,406 destinations relative to cheapest routing and sent 3,575 jobs to Tuolumne. Paired across the full day, 2,607 jobs gained completion utility, 431 lost some and 1,962 tied within 10⁻¹². The two policies also produced different waits for jobs that stayed on the same platform. [Per-job ledger](../results/tuolumne_capacity/placements.csv)

## Forecast accuracy and scope

For arrivals sent to Tuolumne by the lowest-bill rule, the 95th-percentile actual queue wait rose from 12.7 minutes at 300 nodes to 289.5 at 225 and 762.5 at 150. With 150 nodes, the dispatcher's mean wait forecast for those arrivals was 2,638 minutes and the realized mean was 179. The completion-utility rule thus acted on a forecast that could greatly overstate congestion. Forecast and actual wait are recorded for the selected platform at each decision.

This is one constructed trace day with modeled cross-platform runtimes and assigned patience. One 144-node job accounts for 27.7% of the population's reference node-hours and fits within the 150-node partition. All six runs completed all 5,000 jobs. Job-level checks covered immediate admission, width and hardware eligibility, occupancy over time, observed execution durations, tariff arithmetic, and utility from actual turnaround. At 300 nodes, the cheapest placements, bills and timestamps matched the archived cheapest run. [Overall, per-curve and per-site summaries](../results/tuolumne_capacity/summary.csv)

## Reproduce

From the repository root, using the Python environment for the native simulator, run

```sh
PYTHONPATH=install/lib/python:experimental python -B -m federated_market_new.studies.tuolumne_capacity
```
