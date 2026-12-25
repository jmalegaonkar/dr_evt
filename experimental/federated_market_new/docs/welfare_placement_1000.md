# What does matching add to preference-aware dispatch?

We replayed the same 1,000 consecutive jobs on five initially empty platform queues. A placement buys admission to a local queue. Each platform decides when the job starts. All comparisons use the saved hardware requirements, speed factors, arrival times, patience, capacities, forecasts and tariffs. Monetary means use all 1,000 arrivals, including zero for unplaced jobs. Mean turnaround uses completed jobs.

## Changing the placement score

For job $j$ and site $k$, let $b_{jk}$ be the reported rate per core-hour, $Q_j^*$ reference core-hours, $d_j^*$ the recorded source runtime and $H_j$ the job's patience time constant. Predicted turnaround includes elapsed federation time, forecast local wait and speed-adjusted local runtime. Let $C_{jk}$ be the posted tariff times the destination's execution core-hours.

$$
S_{jk}=b_{jk}Q_j^*\exp((d_j^*-\widehat T_{jk})/H_j)-C_{jk}.
$$

The previous forecast-utility score subtracted the user's own bid times destination core-hours. The new score subtracts the platform's modeled execution cost. We score placements using forecasts and evaluate them at actual native finish times. Realized welfare is true gross completion value minus tariff-based execution cost. Actual operating costs were unavailable.

| Rule on original independent site values | Completed | Gross value | Modeled welfare | User utility | Mean turnaround (min) |
|---|---:|---:|---:|---:|---:|
| Arrival dispatcher, posted price | 980 | 33.60 | 31.60 | 31.60 | 58.8 |
| Repeated greedy by bid rate, own bid | 980 | 47.42 | 44.27 | 4.58 | 163.6 |
| Repeated greedy by forecast user utility, own bid | 980 | 35.11 | 32.32 | 7.65 | 125.3 |
| Repeated greedy by new score, own bid | 980 | 48.09 | 45.33 | 8.23 | 127.0 |
| FIFO by new score in the same windows, own bid | 980 | 50.53 | 47.83 | 9.41 | 118.6 |

Both new rules clear a FIFO prefix of up to 32 jobs every 30 seconds. FIFO routes one job, updates its chosen queue, and quotes the next job. Repeated greedy takes the highest-scoring available job–site pairs, with at most one job per site per pass, and refreshes queues between passes at the same timestamp. Either rule admits every job with an eligible site, even when the best score is negative. All four pricing/routing controls from the previous replay reproduced their per-job destinations, finishes, gross values and bills. [Per-job placements](../results/shared_range_1000/welfare/placements.csv) · [All population and rule means](../results/shared_range_1000/welfare/summary.csv)

## Windows with competing preferences

We classified a window at its opening using the repeated-greedy rule's queue snapshot and assigned the same label to jobs under both policies. A shared first choice occurs when two or more eligible jobs rank the same site highest by the new score. In a mixed-fallback window some of the jobs sharing a first choice have a positive-score alternative and others do not.

| Original population, opening-window class | Windows | Arrivals | FIFO minus greedy welfare per arrival | FIFO minus greedy minutes per completion |
|---|---:|---:|---:|---:|
| Shared first choice, mixed fallback | 67 | 469 | +2.90 | −19.6 |
| Other shared first choice | 60 | 238 | +4.52 | +1.5 |
| Distinct first choices among multiple jobs | 82 | 192 | −0.02 | −0.1 |
| At most one eligible job | 101 | 101 | +0.63 | +4.2 |

FIFO retained its welfare advantage in contested windows. These are full replay outcomes. Earlier placements can change the queue a later job sees, including a job alone in its window.

## How the result depends on platform preferences

We kept the original independent rates as one condition. For the other two, each job receives a reproducible common log-uniform draw on the original range of 0.00285–1.203 credits per core-hour. The common condition assigns that rate to every compatible site. The modest condition varies the common rate by at most a factor of 1.25 up or down at each site. We use the saved site draws to choose the log offsets and reflect them at the range boundaries to preserve the marginal distribution. The median ratio of the highest to second-highest eligible rate was 1.00, 1.08 and 2.32 in the common, modest and independent conditions, respectively. [Per-job rates](../results/shared_range_1000/welfare/true_rates.csv)

| Site values | Jobs clearing a rate floor | Time dispatcher welfare | Bid-rate matching welfare | Welfare FIFO | Welfare greedy | FIFO / greedy turnaround (min) |
|---|---:|---:|---:|---:|---:|---:|
| Common | 860 | 20.17 | 18.18 | 20.63 | 20.33 | 57.6 / 58.3 |
| Modest differences | 857 | 20.32 | 21.19 | 22.06 | 21.65 | 53.5 / 57.0 |
| Independent, original | 980 | 31.60 | 44.27 | 47.83 | 45.33 | 118.6 / 127.0 |

Changing the correlation also changes which reports clear the tariffs and the congestion those jobs create. Among the 828 jobs eligible in every condition, FIFO's mean welfare advantage over time-only dispatch was 0.54, 2.09 and 14.88 credits respectively, still within each condition's full queue trajectory. One cold-start block with assigned values and patience cannot establish the magnitude for real users.

## Exact matching and payments

Each pass freezes its forecasts, solves maximum-weight bipartite matching with a zero outside option, and recomputes that optimum without each winner to price the displacement of other bidders. The stage bill is execution cost plus this displacement. Jobs with no positive placement after the final pass leave that window unserved. An optional greedy control uses the same outside option. In the independent population, its welfare was 45.24 with 964 completions. Exact matching under the same rate screen gave 45.07 with 962 completions. A pass optimum maximizes the current quotes. The eventual schedules can rank differently.

We tested two feasibility conventions. The first keeps the earlier admission screen requiring a reported rate at least as high as the site tariff. Exact pay-as-bid and stage-pivot bills use identical placements here. The screen is itself report-dependent. The second uses public hardware compatibility, prices execution cost into the score and pivot bill, and permits reports below the tariff. It gives the conventional fixed-stage VCG comparison with a public outcome space. Posted and pivot bills in this second comparison use the same placements. Each full replay has multiple stages and later arrivals.

| Original independent site values, exact matching | Completed | Mean bill | Mean net utility | Mean regret, floor offers | Mean regret, broader offers | Jobs gaining with broader offers |
|---|---:|---:|---:|---:|---:|---:|
| Rate screen, pay-as-bid | 962 | 39.20 | 8.12 | 21.56 | 22.22 | 913/1,000 |
| Rate screen, stage pivot | 962 | 6.33 | 40.99 | 3.52 | 5.85 | 344/1,000 |
| Public compatibility, posted | 978 | 2.35 | 45.46 | 1.07 | 3.83 | 237/1,000 |
| Public compatibility, stage VCG | 978 | 6.42 | 41.39 | 3.04 | 5.38 | 331/1,000 |

For each of the 1,000 jobs in each population we held the other 999 reports fixed. For all rules the job could report truth, withdraw or offer only one compatible site's tariff. For exact matching we also tested reporting only a single site's true rate or twice its true rate. The broader set includes all the floor offers. We charge the rule's actual price and evaluate each changed finish at the job's true rate. Report changes can alter other jobs' destinations and the target's eventual wait. The search can reuse an identical queue trajectory and skip a report whose best possible payoff at zero local wait cannot improve the incumbent. These are realized gains over the stated reports and lower bounds on unrestricted regret. [Regret by rule and preference model](../results/shared_range_1000/welfare/regret.csv) · [Best tested reports and outcomes](../results/shared_range_1000/welfare/deviations.csv)

With the original rates and pay-as-bid, mean floor-offer regret was 44.48 for raw-bid matching, 41.75 for the previous forecast-utility score, 41.19 for greedy matching by the new score and 40.01 for FIFO by the new score. Payment incentives remained substantial even as welfare and turnaround improved.

Under public-compatibility VCG, 408 of 978 completers paid above modeled cost. Of the 331 jobs with a profitable change on the broader set, 80 achieved their best tested gain on the same platform at the same finish. For example, one Tuolumne job won Tuolumne in pass 1 among three jobs and paid 2.425 credits. When it offered only Tuolumne's floor, it won pass 2 as the sole remaining job and paid 0.608. Both admissions occurred at second 33,690 and both runs finished at second 34,051. The job gained 1.816 credits from the change. A frozen-stage incentive guarantee does not cover the opportunity to win a cheaper subsequent pass.

## Reproduction

From the repository root, run these with the Python interpreter linked to the native simulator.

```sh
PYTHONPATH=experimental:install/lib/python python -B -m federated_market_new.studies.welfare_placement
PYTHONPATH=experimental:install/lib/python python -B -m federated_market_new.studies.welfare_regret
```
