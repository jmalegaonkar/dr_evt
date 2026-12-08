# The turnaround dispatcher on Corona, Tioga, and Tuolumne

The turnaround dispatcher finished the 5,223 enrolled jobs in **426.4 minutes on average**. Our immediate personalized rule finished them in **391.8 minutes** and delivered **2.193 more credits of mean user surplus**. Both rules sent jobs to queues on arrival. The dispatcher gave background jobs shorter waits and enrolled jobs a shorter 95th-percentile turnaround. [Dispatcher and immediate replays](../results/recorded_dispatcher/runs.csv)

## Matched replay

September 5, 2026 warms the queues. September 6–8 supplies the measured cohort of 5,223 enrolled jobs and 2,476 local attempts. The federation uses 60 Corona nodes, 16 Tioga nodes, and 576 Tuolumne nodes. Local attempts arrive at their recorded sites and share the same FCFS/EASY queues as enrolled jobs. Platform compatibility, CPU speed ratios, source durations, and posted tariffs are the same across policies. Timing is simulated, and runtimes on alternative machines are inferred. [Replay inputs](../replay/recorded.py) · [Guaranteed service](../replay/guaranteed.py)

For each arrival, the mentor's dispatcher takes each compatible site's current EASY backfill window and prediction horizon. It chooses the site minimizing estimated wait plus execution time, using the same known-duration mode as the earlier synthetic pilot. It sees neither prices nor user patience when choosing. Each job then pays the posted compute tariff. The comparison runs the dispatcher's ranking in process with the native simulator. The immediate personalized rule uses the native queue forecast and maximizes reported completion value minus tariff. Their difference includes both the wait estimator and the placement objective. [Dispatcher ranking](../studies/performance_dispatch.py) · [Completion-based placement](../completion.py)

In the follow-up replay, immediate dispatch minimizing turnaround with the same native forecast finished enrolled jobs in **341.5 minutes** on average. On that forecast, optimizing for personalized surplus instead gained **2.039 credits per job** and raised mean turnaround by **50.3 minutes**. [Comparison holding the forecast fixed](forecast_objective.md)

The dispatcher produces one schedule. We score its realized finishes under the same eight synthetic user-patience draws as the earlier runs. User surplus is completion value at actual turnaround minus the bill. The eight evaluations share one recorded job stream. The recorded-source and local-only controls reproduce their previously saved measurements. [Per-draw results](../results/recorded_dispatcher/runs.csv) · [Local-only control](../results/recorded_dispatcher/local_only.csv)

## Outcomes

Times are minutes. Surplus and bill are mean credits per enrolled job. The p95 is the nearest-rank percentile over job-and-draw outcomes. The personalized policies use individual patience. The population control uses the common patience distribution.

| Placement | Mean surplus | Mean bill | Mean turnaround | p95 turnaround | Mean local wait |
|---|---:|---:|---:|---:|---:|
| Recorded source | 9.703 | 0.916 | 524.4 | 1,876.2 | 538.0 |
| **Turnaround dispatcher** | **8.175** | **2.245** | **426.4** | **1,691.4** | **401.1** |
| Immediate, population | 9.990 | 0.912 | 338.2 | 1,909.6 | 471.2 |
| Immediate, personalized | 10.368 | 0.952 | 391.8 | 1,907.5 | 515.1 |
| Window-sequential, personalized | 10.357 | 0.946 | 391.7 | 1,920.7 | 512.3 |
| Joint, personalized | 10.369 | 0.940 | 393.2 | 1,920.7 | 513.6 |
| Repeated matching, tariff score, posted bill | 9.538 | 1.531 | 345.7 | 1,746.6 | 467.6 |
| Repeated matching, tariff score, stage-VCG bill | 5.489 | 5.580 | 345.7 | 1,746.6 | 467.6 |
| Repeated matching, gross score, posted bill | 7.018 | 3.456 | 837.1 | 4,013.6 | 422.5 |
| Repeated matching, gross score, stage-VCG bill | 5.759 | 4.716 | 837.1 | 4,013.6 | 422.5 |

The dispatcher and personalized immediate schedules were run in this comparison. The other federation rows come from the earlier guaranteed-service and pricing studies. [Guaranteed placement](../results/guaranteed/runs.csv) · [Stage-VCG timing](../results/stage_vcg/timing.csv) · [Gross-score billing controls](../results/stage_vcg/gross.csv)

**Where jobs went.** The dispatcher assigned 3,041 jobs to Corona, 293 to Tioga, and 1,889 to Tuolumne. It changed the recorded destination for **3,247 of 5,223 jobs (62.17%)**. Against the simulated source schedule, 3,551 jobs finished earlier, 1,489 later, and 183 at the same time. The 98.0-minute gain in mean turnaround came with a higher mean bill, 2.245 credits against 0.916. [Paired job outcomes](../results/recorded_dispatcher/paired.csv)

**What changed for the same job.** Immediate personalized placement chose a different platform than the dispatcher for **21,892 of 41,784 job-and-draw pairs (52.39%)**. Across all pairs, 55.49% finished earlier and 68.46% gained surplus. The 2.193-credit mean gain consisted of 1.293 credits saved on the bill and 0.900 credits of additional realized completion value. In the infinitely patient class, personalized placement finished **139.4 minutes later** on average and saved **1.894 credits per job**. In the two-hour half-life class it finished **311.2 minutes earlier** on average. These comparisons include the queue histories each policy created. All eight personalized schedules reproduced their previously saved measurements. [Paired outcomes by patience](../results/recorded_dispatcher/paired.csv) · [Prior schedules by draw](../results/guaranteed/runs.csv)

**Whose time counts.** Repeated matching with the tariff score finished enrolled jobs 80.7 minutes sooner on average than the dispatcher. The dispatcher cut enrolled p95 by 55.2 minutes and local mean wait by 66.5 minutes relative to that matching schedule. Counting all 7,699 jobs equally gives mean system turnaround of **476.8 minutes for the dispatcher, 490.0 for personalized immediate placement, and 443.4 for repeated matching**. This includes the local attempts' mean execution time of 182.0 minutes on their fixed sites. [Dispatcher outcomes](../results/recorded_dispatcher/runs.csv) · [Previous policy outcomes](../results/guaranteed/runs.csv)

## Reproduce

With the [package environment and recorded inputs](../README.md#setup) available, run

```sh
OPENBLAS_NUM_THREADS=1 python -B -m federated_market_new.guaranteed_study \
  --dispatcher --seeds 8 --workers 4 --out /tmp/recorded-dispatcher
```
