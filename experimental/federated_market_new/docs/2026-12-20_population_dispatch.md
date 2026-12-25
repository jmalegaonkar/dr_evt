# A plain dispatcher on the fixed five-platform population

Earliest-finish dispatch completed **9,290 of 9,672 measured jobs (96.05%)** before their assigned cutoff, with mean turnaround of **46.8 minutes**. Using individual preferences and posted prices cut the mean bill from 1.2344 to 0.6058 credits. It also concentrated 82.32% of jobs on Tuolumne and increased mean turnaround to 156.5 minutes. These are simulated outcomes on two recorded streams and one fixed synthetic population.

| Dispatch rule | Mean turnaround (min) | Mean wait (min) | Bill (credits/job) | User surplus (credits/job) | Before cutoff |
|---|---:|---:|---:|---:|---:|
| Earliest finish | 46.8 | 13.6 | 1.2344 | −0.88095 | 96.05% |
| Population averages and posted prices | 126.2 | 95.7 | 0.6047 | −0.29532 | 84.93% |
| Individual preferences and posted prices | 156.5 | 125.9 | 0.6058 | −0.28988 | 85.22% |

Each mean gives each measured job equal weight. User surplus is the job's modeled value at its actual finish less its actual posted bill. In this guaranteed-service replay, every enrolled job runs, including jobs whose value cannot cover the cheapest feasible bill. The p95 turnarounds in table order were 225.6, 436.7 and 451.7 minutes. The earliest-finish runs reproduced the earlier seed-0 hardware-matched control's mean turnaround, p95 turnaround and mean bill independently in both streams. [All metrics by stream and population](../results/population_dispatch/summary.csv)

## What the individual preferences bought

Both price-aware rules saw the same tariffs. Revealing the job's individual preferences changed 1,800 destinations, raised realized user surplus by **0.00544 credits/job** and increased mean turnaround by **30.3 minutes**. The surplus gain was 0.01144 credits/job in stream A and 0.00200 in B. In the paired jobs, 3,894 finished earlier by an average of 27.2 minutes, 3,169 finished later by an average of 125.9 minutes, and 2,609 finished at the same time. A route change can affect the completion of a later job even if that job keeps its destination.

| Job type | Measured jobs | Changed site | Mean turnaround change (min) | Mean bill change | Mean surplus change | Net extra jobs before cutoff |
|---|---:|---:|---:|---:|---:|---:|
| Short cutoff, low value | 2,437 | 317 | +21.4 | −0.00361 | +0.00271 | −109 |
| Short cutoff, high value | 2,369 | 208 | −16.3 | +0.01323 | +0.01167 | +137 |
| Long cutoff, low value | 2,474 | 739 | +72.7 | −0.00653 | +0.00581 | 0 |
| Long cutoff, high value | 2,392 | 536 | +41.6 | +0.00198 | +0.00166 | 0 |

The largest time benefit went to short-cutoff, high-value jobs. All 137 cutoff changes for that group moved a job from late to on time. Among short-cutoff, low-value jobs, 77 gained an on-time finish and 186 lost one. The net effect across all four groups was 28 additional jobs finishing before cutoff. The per-job table includes destinations, admission, start, finish and charges under every dispatcher and joins directly to the saved population. [Paired placements](../results/population_dispatch/placements.csv)

## Where the work went

| Dispatch rule | Corona | Dane | Matrix | Tioga | Tuolumne |
|---|---:|---:|---:|---:|---:|
| Earliest finish | 1,885 | 3,325 | 46 | 476 | 3,940 |
| Population averages and prices | 0 | 3,034 | 0 | 0 | 6,638 |
| Individual preferences and prices | 0 | 1,689 | 0 | 21 | 7,962 |

Modeled execution time averaged 33.2 minutes under earliest finish and 30.6 minutes under individual preferences. Queueing accounts for the increase in turnaround. The 1,931 measured, site-bound local jobs also saw different delays. Their mean wait was 139.9 minutes with earliest finish, 203.4 with population averages, and 200.6 with individual preferences. On Tuolumne, the local wait p95 grew from 107.6 to 277.1 minutes in A and from 274.4 to 471.4 minutes in B when comparing earliest finish with individual preferences. [Local service by site and stream](../results/population_dispatch/local_wait.csv)

## How each job gets its destination

Every 30 seconds the federation takes the oldest 32 waiting jobs, or all waiting jobs if there are fewer. It handles them one by one in arrival order. For each compatible machine it asks the native queue when this job would start, adds the modeled local runtime and measures elapsed time from the original submission. It commits the job to one queue before considering the next job. Each machine schedules its own running, waiting and locally submitted work with FCFS/EASY.

| Rule | What determines the destination |
|---|---|
| Earliest finish | Pick the earliest forecast completion. Break ties by shorter queue wait, then by site order. |
| Population average | Pick the largest expected completion value less the posted compute charge. Use the population's mean value rate and integrate over its two patience bands. |
| Individual preferences | Pick the largest completion value less the same posted charge, using this job's saved rate and cutoff. |

For the two rules that consider the bill, ties follow the fixed platform order. The individual score is `instant value × max(0, 1 − predicted turnaround / patience cutoff) − posted bill`. The public rule integrates the retention fraction over the cutoff distribution at that candidate turnaround. Both know the job's reference work and hardware eligibility. Every policy admits every enrolled job and bills actual local core-hours at the site's fixed tariff. Allocation and pricing require no bids. [Dispatcher](../studies/population_dispatch.py) · [Tariffs and modeled core counts](2026-12-20_five_platform_cutoff.md)

Both streams load the saved seed-0 CSV by stream and job ID. It supplies the exact per-job cutoff, value and GPU requirement. The stream supplies arrival times, node widths, wall limits and source runtimes. The first two hours initialize the queues. We measure arrivals during the following ten hours and drain their eventual outcomes. Local background retains its recorded destination. Forecasts use modeled durations and current native queues. Later arrivals can affect actual finishes. [Fixed population](../populations/dispatcher_seed0.csv) · [Stream setup](2026-12-16_five_platform_replay.md)

## Reproduce

From the repository root, use the Python environment with the native DR_EVT binding.

```sh
export PYTHONPATH=install/lib/python:experimental
export OPENBLAS_NUM_THREADS=1
python -B -m federated_market_new.studies.population_dispatch \
  --population experimental/federated_market_new/populations/dispatcher_seed0.csv \
  --out experimental/federated_market_new/results/population_dispatch
```
