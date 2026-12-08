# When does joint placement help in a 30-second window?

Moving enrolled arrivals into two-minute bursts raised the fraction of nonempty clearing windows with a forecast queue delay from **14.95% to 22.37%**. The fraction of enrolled job observations in those windows rose from **60.73% to 65.54%**. Joint placement's mean surplus advantage over sequential placement was **0.0128 credits per job on recorded arrivals and 0.0090 on bursts**. The advantage grew under bursts in three of the eight paired patience draws. [Window counts](../results/window_contention/windows.csv) · [Outcomes by draw and window](../results/window_contention/outcomes.csv)

## Realized outcomes

| Stream | Placement rule | User surplus (credits/job) | Enrolled turnaround (min) | Posted charge (credits/job) | Local queue wait (min) |
|---|---|---:|---:|---:|---:|
| Recorded | Sequential | 10.357 | 391.7 | 0.946 | 512.3 |
| Recorded | Joint | 10.369 | 393.2 | 0.940 | 513.6 |
| Recorded | Repeated matching | 9.538 | 345.7 | 1.531 | 467.6 |
| Two-minute bursts | Sequential | 10.360 | 392.2 | 0.947 | 510.0 |
| Two-minute bursts | Joint | 10.369 | 393.4 | 0.942 | 513.2 |
| Two-minute bursts | Repeated matching | 9.523 | 345.0 | 1.544 | 466.2 |

Repeated matching reduced enrolled turnaround by 46.1 minutes on the recorded stream and 47.2 minutes under bursts relative to sequential placement. Local jobs' mean wait fell by 44.7 and 43.8 minutes. Enrolled users lost 0.819 and 0.837 credits per job. Sending jobs to sites with different posted tariffs raised bills by 0.585 and 0.597 credits per job. The remainder, 0.233 and 0.240 credits per job, came from lower mean gross completion value. The same local attempts averaged 40.5 minutes of wait in the earlier local-only control. [Local outcomes](../results/window_contention/local.csv) · [Local-only control](../results/guaranteed/local_only.csv)

Across the eight draws, joint beat sequential on mean surplus in five draws on each stream. Its per-draw advantage ranged from −0.0084 to +0.0394 credits/job on recorded arrivals and −0.0168 to +0.0405 on bursts. The burst-induced change in that advantage averaged −0.0038 credits/job and ranged from −0.0121 to +0.0028. The draws vary synthetic user patience on the same three measured days. [Paired source tables](../results/window_contention/outcomes.csv)

## Comparison

The replay compares three rules at the same clearing times, with the same FIFO prefix of at most 32 enrolled jobs. Window-sequential chooses a destination for one job at a time and refreshes the queues after each admission. Joint placement evaluates assignments of the whole prefix, including the effect of jobs entering the same queue in trace order. It searches exhaustively up to 4,096 feasible assignments, then uses improving single-job moves. Repeated matching chooses the highest-total-score nonempty matching with at most one admission per site per pass. It refreshes the queues and repeats at the same tick until the prefix is empty. All three rules place every enrolled job, see its assigned individual patience, and charge the destination's posted tariff. A difference in billing between rules therefore comes from selecting different destinations. [Placement rules](../completion.py) · [Clearing loop](../market.py)

Corona, Tioga and Tuolumne expose 60, 16 and 576 nodes and each runs its own FCFS/EASY scheduler. The September 5, 2026 arrivals warm the queues. The September 6–8 cohort contains 5,223 enrolled jobs and 2,476 local attempts. Each local attempt enters its source queue at its recorded time. Gross value is a synthetic instantaneous-completion value discounted exponentially from submission to realized completion, with half-life drawn per user. User surplus subtracts the posted charge from gross value. Turnaround includes the wait for a clearing tick, queue wait and execution. Local wait runs from the local job's original submission to its native start. [Workload construction](../replay/recorded.py) · [Prior replay](guaranteed_placement.md)

The burst variant moves **only enrolled submissions** to the final second of their original two-minute block, including during warm-up. The transformation keeps every job in its original day, preserves original order within ties, and leaves every job's work, account, value, patience, compatibility and local background stream intact. Turnaround and value use the transformed submission time for that variant. Large batches spill into subsequent 30-second ticks in FIFO groups of 32. This changes the within-day arrival process and the subsequent queue histories while preserving the daily demand.

## Which windows count as contested?

Every seed and arrival stream has one reference history, produced by joint placement. At each actual clearing, freeze the native queues immediately before admissions. For each job, forecast it alone at each compatible site using known durations and jobs already present. Its first choice maximizes predicted value at completion minus tariff. Ties use the existing platform iteration order. Every policy then inherits the same label for the same job and tick. The job counts include every member of a prefix whenever at least one member meets the delay test. The runner verifies that each policy actually admitted the job in that tick. [Study and checks](../studies/window_contention.py)

| Window category | Test on the frozen queues |
|---|---|
| Singleton | The prefix has one job. |
| Distinct preferences | Multiple jobs have different first choices, with at most one per site. |
| Collision without detected delay | At least two jobs prefer the same site, and the pair and group probes below show no later start. |
| Pair delay | A pair prefers the same site, and submitting them together in at least one of the two orders delays either start by at least one second relative to its solo forecast. |
| Group-only delay | No pair meets the preceding test, but admitting all jobs that prefer a site in trace order delays at least one. Three one-node jobs can exhibit this on an idle two-node site. |

An empty tick is counted on the physical clock from 00:00 September 6 inclusive to 00:00 September 9 exclusive. The three days contain 8,640 ticks. Jobs enter the measured cohort by submission day and carry their clearing's label even if their prefix is admitted at or after midnight September 9. Window proportions use nonempty **in-period ticks**. Job proportions use **all measured submissions**. These denominators can differ at midnight and under prefix spillover.

Binned outcome differences include the queue effects of earlier placement decisions and later arrivals during execution. They describe each full policy experienced by a common set of jobs. The labels detect contention at preferred sites. Delays at fallback sites or under other permutations of three or more jobs can also occur.

Physical delay and willingness to pay for an earlier completion are distinct measurements. A flat-value user can prefer the cheapest platform and experience a large queue delay there with zero loss of completion value. An impatient user's value may also have nearly decayed before any candidate start.

## Results by window category

All differences use window-sequential as the baseline within the same set of jobs. A positive credit difference means higher average user surplus. A negative minute difference means earlier average completion. Percentages pool eight draws and use the denominators defined above. [Window counts](../results/window_contention/windows.csv) · [Within-category outcomes](../results/window_contention/outcomes.csv)

| Stream | Category | Nonempty ticks | Enrolled jobs | Joint Δ credits/job | Joint Δ min | Matching Δ credits/job | Matching Δ min |
|---|---|---:|---:|---:|---:|---:|---:|
| Recorded | Singleton | 68.9% | 18.6% | +0.007 | +2.1 | −0.135 | −7.9 |
| Recorded | Distinct preferences | 3.4% | 1.9% | −0.034 | +7.0 | −0.313 | −14.5 |
| Recorded | Collision without delay | 12.8% | 18.8% | −0.004 | +0.3 | −1.020 | −21.9 |
| Recorded | Pair delay | 10.5% | 33.6% | +0.030 | +4.0 | −1.310 | −97.7 |
| Recorded | Group-only delay | 4.5% | 27.1% | +0.011 | −1.7 | −0.575 | −27.3 |
| Two-minute bursts | Singleton | 49.1% | 9.8% | +0.004 | −1.7 | −0.172 | −7.8 |
| Two-minute bursts | Distinct preferences | 6.7% | 2.7% | +0.004 | +2.8 | −0.193 | −10.2 |
| Two-minute bursts | Collision without delay | 21.9% | 22.0% | −0.010 | +1.5 | −0.919 | −25.5 |
| Two-minute bursts | Pair delay | 16.0% | 35.9% | +0.036 | +3.0 | −1.106 | −89.6 |
| Two-minute bursts | Group-only delay | 6.4% | 29.7% | −0.007 | −0.3 | −0.729 | −28.4 |

The two delay categories contained **25,374 of 41,784 job-and-draw observations** on the recorded stream and **27,384 of 41,784** under bursts. Joint's surplus advantage within those categories was +0.0213 and +0.0163 credits/job respectively. Group-only delay accounted for 11,330 recorded and 12,401 burst observations. Testing a single pair at a time would miss those windows. Joint used its heuristic in 146 of the 1,414 recorded nonempty ticks and 153 of the 1,039 burst ticks per draw. [Windows](../results/window_contention/windows.csv) · [Solver counts](../results/window_contention/local.csv)

## Arrival clocks

| Stream | Empty ticks | Nonempty ticks | Singleton ticks | Jobs admitted after their first eligible tick | Jobs admitted after the period |
|---|---:|---:|---:|---:|---:|
| Recorded | 7,226 | 1,414 | 974 | 1,137 | 2 |
| Two-minute bursts | 7,601 | 1,039 | 510 | 1,339 | 3 |

The measured cohorts contain 1,793, 1,488 and 1,942 enrolled submissions on the three successive days. Coalescing moves these jobs 58.46 seconds later on average, at most 119 seconds. It creates more empty ticks alongside larger active batches. Each stream retains local attempts at their original timestamps. Native queues may be busy even on an empty federation tick.

## Reproduction

With the package environment and recorded inputs available, run the following command. Eight draws generate 48 native schedules. Each recorded schedule checks realized surplus, tariff receipts, mean turnaround, local mean and p95 wait, routing counts and clearing-call counts against its saved individual-patience baseline. The four CSVs contain aggregate results by rule, label and seed. [Setup](../README.md#setup) · [Earlier recorded runs](../results/guaranteed/runs.csv)

```sh
OPENBLAS_NUM_THREADS=1 python -B -m federated_market_new.studies.window_contention \
  --seeds 8 --workers 2 --out /tmp/window-contention
```
