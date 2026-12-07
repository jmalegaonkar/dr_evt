# Does the wait forecast or the placement objective explain the dispatcher comparison?

Using the native queue forecast for both policies reverses their enrolled-turnaround ranking. Minimizing predicted turnaround takes **341.5 minutes** per job. Maximizing personalized surplus takes **391.8 minutes** and gains **2.039 credits per job**. With the dispatcher's wait estimate, personalized surplus improves both surplus and mean enrolled turnaround. [Four-way replay](../results/forecast_objective/runs.csv)

## Outcomes

Surplus and bill are mean credits per enrolled job. Times are in minutes. System turnaround weights each enrolled and local job equally. The switch column compares every policy's destination with the same job's recorded source. [Per-draw and pooled results](../results/forecast_objective/runs.csv)

| Wait forecast | Placement objective | Surplus | Bill | Enrolled mean turnaround | Enrolled p95 turnaround | Mean local wait | System mean turnaround | Switched from source |
|---|---|---:|---:|---:|---:|---:|---:|---:|
| Dispatcher | Minimum turnaround | 8.175 | 2.245 | 426.4 | 1,691.4 | 401.1 | 476.8 | 62.17% |
| Dispatcher | Maximum personalized surplus | 10.333 | 0.933 | 404.7 | 1,911.0 | 511.1 | 497.4 | 48.54% |
| Native | Minimum turnaround | 8.329 | 2.135 | 341.5 | 1,489.6 | 389.0 | 415.3 | 43.42% |
| Native | Maximum personalized surplus | 10.368 | 0.952 | 391.8 | 1,907.5 | 515.1 | 490.0 | 45.11% |

**Holding the placement objective fixed.** With minimum turnaround, changing to the native forecast saves 84.9 minutes on the enrolled mean and 201.7 minutes at the 95th percentile. It changes the destination for 53.7% of jobs. With maximum personalized surplus, the same forecast change moves 16.3% of destinations, shortens mean turnaround by 12.8 minutes and adds 0.035 credits of realized surplus per job. Across the eight patience draws, that surplus change ranges from −0.007 to +0.096. Each policy creates its own queue history. The comparison measures how each estimator performs in a routing policy. Measuring forecast error on identical queues would require scoring both estimates on the same history. [Outcomes](../results/forecast_objective/runs.csv) · [Paired jobs](../results/forecast_objective/paired.csv)

**Holding the native forecast fixed.** Routing for personalized surplus raises gross completion value by 0.856 credits per job and reduces the mean bill by 1.183. The enrolled mean turnaround rises by 50.3 minutes and mean local wait rises by 126.1 minutes. For two-hour half-life users, jobs finish 194.8 minutes earlier on average and cost 0.100 more credits. For the infinitely patient users, jobs finish 237.1 minutes later and cost 1.759 fewer credits. The objective uses both patience and tariffs. The earlier immediate-placement control used the population's patience distribution and the same tariffs, achieving 9.990 credits of mean surplus. Giving that router the individual curves adds 0.378 credits per job. [Outcomes](../results/forecast_objective/runs.csv) · [Contrast by patience](../results/forecast_objective/paired.csv) · [Population control](../results/guaranteed/runs.csv)

## Replay

The earlier comparison changed two things together. The dispatcher's placement rule estimated queue waits from the EASY backfill window and minimized predicted turnaround. Our immediate placement rule reconstructed the native queue and maximized the user's predicted completion value less the posted charge. We crossed the two forecasts with both objectives, dispatching each enrolled job immediately in all four runs. [Earlier dispatcher comparison](recorded_dispatcher.md) · [Study implementation](../studies/forecast_objective.py)

The dispatcher forecast uses the available nodes, projected releases, head reservation and queued-work horizon. The native forecast simulates an additional submission against the current running releases and pending jobs. Both know the same platform-specific execution durations. Their inputs are available at admission. [Dispatcher estimate](../studies/performance_dispatch.py) · [Native forecast](../queues/snapshot.py)

The turnaround objective chooses the compatible site with the lowest predicted completion time. It breaks ties first on wait and then in platform order. The personalized objective chooses the site maximizing $a_j e^{-\lambda_j T_{jk}}-C_{jk}$, breaking ties in platform order. Here $T_{jk}$ is the forecast time from job submission to completion in hours, and $C_{jk}$ is the site's posted charge in credits. All enrolled jobs are placed, including those with negative predicted surplus. Every arm bills the same published tariff for the selected site. [Valuation function](../completion.py)

We replayed the Corona, Tioga and Tuolumne streams at half capacity (60, 16 and 576 nodes). September 5 warmed the queues. September 6–8 supplied 5,223 enrolled jobs and 2,476 local attempts fixed to their recorded sites. Each personalized policy ran under eight synthetic per-user patience draws, paired across policies. The two turnaround policies each ran once and their outcomes were valued under all eight draws. Quantiles pool the measured job-and-draw outcomes. Draws vary preferences on the same three days. Alternative-machine durations and user valuations are modeled. [Workload construction](../replay/recorded.py) · [Replay and cohort checks](../replay/guaranteed.py)

The dispatcher/turnaround and native/surplus combinations exactly reproduce the previously archived runs on all 15 common numeric fields for every draw and the pooled rows. This study compares immediate placement under posted tariffs. [Archived controls](../results/recorded_dispatcher/runs.csv)

## Reproduce

The replay uses the package, native simulator and three recorded inputs. [Environment and trace setup](../README.md#setup)

```sh
OPENBLAS_NUM_THREADS=1 python -B -m federated_market_new.studies.forecast_objective \
  --seeds 8 --workers 2 --out /tmp/forecast-objective
```
