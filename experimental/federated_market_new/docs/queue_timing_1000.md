# Forecast dispatch and greedy auctions on the 1,000-job replay

## Four setups and bidder regret

We used the original independent per-platform values and the same 1,000 arrivals. All rules placed and completed the same 980 jobs. The other 20 had no truthful rate meeting a compatible platform's tariff.

| Setup | How the federation chooses a local queue | Execution rate charged | Mean tested regret (credits/arrival) |
|---|---|---|---:|
| Forecast dispatcher, posted | At arrival, take the eligible site with the lowest predicted wait plus local runtime. | Site tariff | 21.70 |
| Forecast dispatcher, own bid | Same destinations, admissions and finishes. | Bid for the assigned site | 46.55 |
| Greedy by bid rate | Every 30 seconds, rank eligible job–site pairs by reported credits per core-hour. | Bid for the assigned site | 44.48 |
| Greedy by forecast utility | At the same ticks, rank pairs by reported completion value at the forecast finish minus the forecast own-bid bill. | Bid for the assigned site | 41.75 |

Both greedy rules take at most 32 FIFO arrivals per clearing. Each pass chooses the highest-ranked available pairs, using each job and each platform at most once. Winners enter their local queues, each site's state updates, and the remaining jobs compete again at the same timestamp. The machine's FCFS/EASY scheduler controls actual starts. A bill is the applicable rate times the allocated destination cores and actual run hours.

For each job we compare truthful reporting, withdrawing for zero utility, and reporting only the tariff on any one hardware-compatible site, including a site whose truthful bid fell below its tariff. The other 999 reports and all arrivals stay fixed. We recompute affected placement and queue outcomes and evaluate the target at its **true** value on the resulting platform and its **actual** finish time. If a change preserves the queue trajectory or an upper bound rules it out, the same result can be obtained without replaying it. Regret is the highest tested net utility minus truthful net utility. The mean covers the 1,000 arrivals, including jobs with no profitable change. This finite menu gives a lower bound over unrestricted bids. [Truthful results and best tested alternatives](../results/shared_range_1000/per_job.csv)

## Utilization and waiting queues

Each entry gives the time-average percentage of federated nodes running jobs and the time-average number of jobs admitted locally but still waiting. We measured the same 11,220 seconds from first to last arrival in every run. For each job we integrated its allocated nodes over its running interval and one waiting job over its admission-to-start interval, clipping both to that time span. The queues started empty. Outcomes after the arrival period are included in the job turnaround figures below.

| Machine (federated nodes) | Forecast dispatcher, either price | Greedy by bid rate | Greedy by forecast utility |
|---|---:|---:|---:|
| Corona (22) | 68.8% / 0.5 | 83.9% / 38.5 | 87.1% / 24.2 |
| Dane (290) | 8.1% / 0.0 | 9.4% / 0.0 | 19.0% / 0.0 |
| Matrix (6) | 98.8% / 2.0 | 95.4% / 51.6 | 96.3% / 48.7 |
| Tioga (6) | 95.2% / 0.8 | 98.9% / 74.9 | 99.2% / 73.2 |
| Tuolumne (150) | 55.7% / 24.0 | 32.4% / 11.0 | 27.9% / 1.8 |

![Average federated node utilization and local waiting queue length on all five machines](../results/shared_range_1000/queue_timing/platform_load.png)

## Does dispatching earlier create an EASY backfill opportunity?

| Schedule | Mean federation hold (s) | Mean local wait (min) | Mean execution (min) | Mean turnaround (min) | Jobs starting ahead of an earlier local admission |
|---|---:|---:|---:|---:|---:|
| Forecast at arrival | 0.0 | 12.73 | 46.08 | 58.81 | 470 |
| Forecast destinations held fixed, admit at next tick | 14.8 | 12.75 | 46.08 | 59.07 | 470 |
| Forecast recomputed at next tick, FIFO within the batch | 14.8 | 13.21 | 46.10 | 59.56 | 467 |
| Greedy by bid rate | 14.8 | 114.07 | 49.29 | 163.61 | 458 |
| Greedy by forecast utility | 14.8 | 77.97 | 47.12 | 125.33 | 334 |

Uniformly delaying the forecast dispatcher's chosen routes to the clearing ticks, preserving local admission order, raised mean turnaround by 15.6 seconds. Exactly the same 470 job IDs bypassed an earlier local admission in both runs. We count a bypass when an earlier local arrival started strictly later. This conservative indicator excludes starts tied at the same second. Allowing the same forecaster to recompute routes at the ticks changed 50 of 980 destinations and raised mean turnaround by 44.6 seconds relative to immediate dispatch. The maximum federation hold in this particular block was 29 seconds.

We also delayed one forecast-routed job at a time, keeping all other local admission times, destinations and FIFO tie order fixed. Of the 534 jobs that saw a nonempty queue when admitted, 415 actually started ahead of an earlier job before the next tick. Of those 415, **414 could still start immediately at the tick** when delayed. A less common timing effect was larger: a one-node Corona-bound job with four jobs already waiting joined 20 seconds later in its counterfactual and started 1,749 seconds later. These measurements describe a single cold-start workload with exclusive federated shares.

[Machine measurements](../results/shared_range_1000/queue_timing/machines.csv) · [Timing decomposition](../results/shared_range_1000/queue_timing/timing.csv) · [Job-level timing controls](../results/shared_range_1000/queue_timing/jobs.csv) · [Individual delay counterfactuals](../results/shared_range_1000/queue_timing/single_job_delay.csv)

Run the timing study from the repository root with the native simulator's Python interpreter.

```sh
PYTHONPATH=experimental:install/lib/python python -B -m federated_market_new.studies.queue_timing
```
