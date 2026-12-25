# Time-utility routing versus the base dispatcher on 10,000 jobs

At 150 Tuolumne nodes, the base dispatcher finished the average job 34.1 minutes sooner and retained 1.35 percentage points more completion utility. The utility rule lowered the mean execution bill by 9.2% and met three more hard deadlines.

## Workload and rules

We retained all 5,000 jobs in the preceding capacity study, including their arrivals, hardware requirements, curve families and patience. With seed 0 we shuffled the remaining distinct completed jobs from the same ten trace files and added 5,000. Each added job independently drew a curve with equal probability among the three families, a GPU requirement with probability one half and patience uniformly between 1 and 100 hours. All 5,000 additional draws fit at least one share. The saved population contains only resource demand, trace provenance and time preferences. [Jobs](../populations/three_curves_10000_posted_rate/jobs.csv) · [Source counts](../populations/three_curves_10000_posted_rate/sources.csv)

The replay folded Pacific clock times onto one constructed 24-hour day. Total demand increased from 15,743 to 27,116 reference node-hours. The widest job used 144 nodes. The fixed shares were Corona 22, Dane 290, Matrix 6, Tioga 6 and Tuolumne 150. Both runs started with empty queues, admitted each job at arrival in the same order, and drained all five native FCFS/EASY queues. Users paid the posted per-core-hour rate times allocated cores and execution hours. [Shares and platform tariffs](../populations/three_curves_10000_posted_rate/capacity.csv)

- **Base dispatcher.** The existing multi-cluster turnaround rule chooses the eligible platform with the earliest predicted finish. Ties go to the shorter predicted wait, then platform order. [Implementation](../studies/performance_dispatch.py)
- **Time-utility dispatcher.** Each job receives a score from 0 to 1 based on its predicted wait plus modeled runtime. Linear jobs lose score steadily to zero, exponential jobs lose it continuously, and hard-cutoff jobs receive 1 before their deadline and 0 afterward. The dispatcher maximizes that score, with ties going to the lowest posted execution bill, then earliest finish, shortest wait and platform order. Both rules use the same wait estimator. The reported score uses the actual finish and weights jobs equally. [Routing and replay](../studies/tuolumne_capacity.py)

## Results

| Metric | Base dispatcher | Time utility |
|---|---:|---:|
| Completed | 10,000 | 10,000 |
| Mean turnaround | 183.22 min | 217.32 min |
| Median turnaround | 53.48 min | 128.10 min |
| 95th-percentile turnaround | 661.40 min | 746.75 min |
| Mean queue wait | 134.19 min | 167.31 min |
| Mean realized completion utility | 93.33% | 91.98% |
| Mean bill per job | 1.9650 credits | 1.7849 credits |
| Hard deadlines met, out of 3,351 | 3,266 | 3,269 |

Mean completion utility fell from 89.99% to 87.75% for the 3,281 linear jobs and from 92.49% to 90.56% for the 3,368 exponential jobs. Among hard-cutoff jobs, 41 met their deadline only under time-utility routing and 38 only under the base rule. Across all jobs, 2,267 gained realized completion utility, 3,498 lost some and 4,235 tied within 10⁻¹². [Summaries by curve and platform](../results/posted_rate_dispatch_10000/summary.csv)

## How price changed the route

All three curves are nonincreasing. With identical queue forecasts for a single arrival, an earliest-finishing platform always attains the maximum predicted time utility. The utility rule can select another platform when its score ties and its bill is lower. Once a job changes destination, later jobs see different queues.

We recorded the base rule's preferred platform on each live utility-run snapshot before admitting that job. For 1,698 arrivals the utility rule chose a cheaper platform than the base rule would have chosen on that same snapshot. These comprised 1,416 hard-cutoff jobs, 270 linear jobs and 12 exponential jobs. Across the two full replays, 3,902 jobs ended up on different platforms. The full-replay count includes subsequent changes in queue state. [Paired placement records](../results/posted_rate_dispatch_10000/placements.csv)

Of the 1,698 cheaper choices, 501 were linear or cutoff jobs for which even the earliest forecast missed the patience threshold. Every eligible site consequently received a predicted score of zero. Nevertheless, 413 of those jobs actually finished before their threshold on the selected platform. The base and utility runs had mean absolute selected-platform wait errors of 1,048 and 1,306 minutes, respectively. The forecasts were particularly unreliable under this constructed high load. The paired results compare these two policies on one workload with assigned preferences and modeled runtimes.

## Reproduce

Run from the repository root with the native simulator's Python environment.

```sh
export PYTHONPATH=install/lib/python:experimental
python -B -m federated_market_new.replay.posted_rate_population
python -B -m federated_market_new.studies.tuolumne_capacity --compare-base
```
