# When do rate bids and patience help the federation choose who finishes earlier?

On the five-platform reference history, **9.34% of jobs** belonged to a group in which the queues forced a choice over who could get their earliest standalone finish. In those groups, adding a per-platform rate vector after patience was known improved the forecast objective by **0.36 credits/job** under native rates and **3.18** under speed-normalized rates. On the live queues, the same disclosure changed realized surplus across **all** jobs by **−0.27** and **+4.14** credits/job respectively. How users value a platform and how a placement changes the next group's queues both matter to the system result.

## What survived through execution?

The policies served the same 9,672 measured enrollees and 1,931 local jobs in each paired evaluation. The 54 distinct schedules yielded 80 scored combinations of stream, rate model, draw and policy: public-only placement can reuse one schedule over its four draws, and the earliest-finish dispatcher can reuse one per stream for both models and all draws. Below, jobs have equal weight across the two streams and we average over the four paired draws. Gross, bill and net are mean credits per enrolled job. Turnaround is minutes from original submission through completion. The first four rows run the exact same group allocator. Earliest finish routes each job in arrival order on the same 30-second clock.

| Information used | Native gross | Native bill | Native net | Native turnaround | Normalized gross | Normalized bill | Normalized net | Normalized turnaround |
|---|---:|---:|---:|---:|---:|---:|---:|---:|
| Public only | 68.49 | 6.18 | 62.31 | 81.0 | 65.59 | 2.61 | 62.98 | 58.5 |
| Rate vector | 68.67 | 5.39 | 63.27 | 80.5 | 71.81 | 5.58 | 66.22 | 62.5 |
| Patience | 70.54 | 5.54 | 65.00 | 69.4 | 66.67 | 2.85 | 63.82 | 167.1 |
| Both | 68.85 | 4.12 | 64.73 | 68.7 | 72.50 | 4.54 | **67.96** | 179.8 |
| Earliest forecast finish | 69.18 | 3.26 | **65.91** | **53.9** | 65.92 | 3.26 | 62.65 | **53.9** |

**Native rates.** Relative to public-only routing, disclosing both reports gained 2.42 realized credits/job and shortened mean turnaround by 12.3 minutes. Relative to patience alone, adding rates lost 0.27 credits/job and saved 0.7 minutes. The four paired net effects of adding rates were +0.50, −1.29, +0.80 and −1.09. They averaged −1.17 in stream A and +0.25 in B. Relative to earliest finish, full disclosure lost 10.11 credits/job in A and gained 3.94 in B. The exact forecast improvement on a frozen group supplies no stream-wide welfare guarantee.

**Speed-normalized rates.** Adding the rate vector after patience raised realized surplus in both streams and every paired draw. The pooled gain was +4.14 credits/job, from +2.01 to +5.97 across draws. Mean turnaround increased by 12.7 minutes relative to patience alone. Relative to public-only placement, full disclosure earned 4.98 additional credits and took 121.2 additional minutes. The **rates-only** arm earned 66.22 credits/job at 62.5 minutes. Supplying patience as well earned another 1.73 credits/job at an additional 117.3 minutes. A centre that values prompt completion faces a different choice from one maximizing the modeled user surplus. [Every paired replay, including enrolled p95 turnaround](../results/five_platform_information/replays.csv)

### Effects on local queues

Each cell gives the local wait p95 in minutes under **public only → both reports**. We compute the nearest-rank p95 within each site and replay, then average those percentiles over the four draws. Stream B had no measured local Tioga jobs. Low-volume sites such as Corona in A contribute few observations to the tail.

| Local site | Local jobs A / B | Native A | Native B | Speed-normalized A | Speed-normalized B |
|---|---:|---:|---:|---:|---:|
| Corona | 24 / 25 | 0.3 → 49.7 | 137.2 → 137.2 | 0.0 → 10.5 | 137.2 → 137.2 |
| Dane | 173 / 90 | 237.6 → 124.4 | 0.0 → 0.0 | 117.9 → 64.3 | 0.0 → 0.0 |
| Matrix | 127 / 184 | 0.0 → 22.6 | 1,392.8 → 1,412.1 | 31.0 → 1,021.6 | 1,392.8 → 1,837.9 |
| Tioga | 35 / 0 | 0.0 → 0.4 | — | 0.0 → 204.2 | — |
| Tuolumne | 744 / 529 | 2.9 → 115.6 | 170.1 → 406.1 | 262.0 → 234.7 | 498.0 → 456.8 |

In stream A with speed-normalized rates, adding rate vectors to the patience-only policy increased the Matrix local p95 from **81.5 to 1,021.6 minutes** and reduced the Tuolumne local p95 from **439.1 to 234.7 minutes**. Local jobs keep their recorded destinations. The enrolled placement objective prices their waiting time at zero. [Local mean, p95 and cohort counts for every arm](../results/five_platform_information/local_wait.csv)

## How often could the earlier finish change hands?

Of 3,837 measured groups, **314** had at least two different feasible choices of who could get their best solo finish. These groups contained **903 of 9,672 jobs (9.34%)**. For **853 jobs (8.82% of the full cohort)**, a change of allocation could personally give them or cost them that finish. All groups with positive unavoidable delay had such a trade on these streams. Contested groups contained 553 of 3,526 jobs in A (15.68%) and 350 of 6,146 in B (5.69%).

| Smallest unavoidable worst delay within group | Groups | Jobs in those groups | Jobs whose own solo-best finish can change hands |
|---|---:|---:|---:|
| Zero | 3,523 | 8,769 | 0 |
| Above zero through 1 minute | 194 | 552 | 519 |
| Above 1 through 5 minutes | 56 | 162 | 155 |
| Above 5 through 30 minutes | 57 | 168 | 159 |
| Above 30 minutes | 7 | 21 | 20 |

The greater-than-30-minute bin represents seven groups. Its per-job gains are especially sensitive to the particular jobs and type draws. In total, 189 jobs (1.95%) belonged to groups whose unavoidable worst delay exceeded five minutes. [Physical opportunity counts](../results/five_platform_information/snapshot_groups.csv)

## What each report bought on the same queues

The table shows extra **forecast completion value less posted tariff**, in credits/job. The first three gain columns each compare a disclosure arm with public information alone. The last two answer what the rate vector adds once patience is known, and what share of the full-information gain patience alone recovers. All use the true modeled types. Each job has equal weight within a draw and all four draws have equal weight.

| Rate model | Which jobs | Rates gain | Patience gain | Both gain | Both minus patience | Patience share of full gain |
|---|---|---:|---:|---:|---:|---:|
| Native node-hours | Contested groups | 0.116 | 0.822 | 1.180 | **0.357** | **69.7%** |
| Native node-hours | Zero-delay groups | 0.055 | 0.391 | 0.585 | 0.194 | 66.8% |
| Native node-hours | All | 0.061 | 0.431 | 0.641 | 0.210 | 67.3% |
| Speed-normalized | Contested groups | 1.727 | 0.184 | 3.368 | **3.184** | **5.5%** |
| Speed-normalized | Zero-delay groups | 0.617 | 0.220 | 3.394 | 3.174 | 6.5% |
| Speed-normalized | All | 0.721 | 0.217 | 3.392 | 3.175 | 6.4% |

With native rates, disclosure of both components changed 30.5% of contested-group destinations relative to the public policy. It changed 15.5% in zero-delay groups. With speed-normalized rates the corresponding shares were 34.4% and 32.4%. A user can value a platform or a lower bill even when everyone could attain their fastest finish. Competitive scarcity therefore accounts for only part of the routing value of private reports. Across the four draws in contested groups, adding rates after patience gained 0.21–0.63 credits/job under native rates and 0.60–4.45 under speed normalization. The full-information policy maximizes the modeled forecast objective on its menu, so its snapshot advantage over any partial-information choice is nonnegative by construction. Its magnitude and its realized downstream effect are empirical. [Scores and route changes by draw](../results/five_platform_information/snapshot_scores.csv)

Under native rates, the contested groups contributed 17.2% of the total snapshot gain from both reports versus public information. Under speed normalization they contributed 9.3%. Disclosure also changes destinations for the much larger number of jobs whose individual fastest finishes can coexist. The native-rate prior makes the expected undiscounted value proportional to public site-specific node-hours. Speed normalization makes that prior expected total equal across a job's eligible sites. The individual rate vector then supplies site preferences that the public speed profile alone cannot predict.

**How often did the rate vector actually change who got the early finish?** Compare full disclosure with patience alone on each of the 314 contested groups under each of four draws. Count a handoff only when at least one job gains its solo-best finish and a different job loses its solo-best finish on the same snapshot. Adding rates produced **38 handoffs in 1,256 group–draw comparisons (3.0%)** under native rates and **130 in 1,256 (10.4%)** under speed-normalized rates. A price or destination change can raise net value without producing a handoff under this definition.

![Share of jobs by unavoidable delay and gains from rates, patience, or both](../results/five_platform_information/contention.png)

Points give the average gain relative to public-only placement. Lines span the four preference draws on the same two histories. The left panels measure gross value and the right panels deduct the posted tariff. [Download the vector figure](../results/five_platform_information/contention.pdf)

## The paired experiment

Both five-platform streams use the same 30-second clearing clock, a prefix of 32 and FIFO groups of at most three at the same timestamp. Each group may send multiple jobs to one native queue. Within each group the federation exhaustively searches all eligible FIFO destination vectors. Every policy has the same hardware eligibility, queues, enqueue rights, tariff and duration forecasts. Each enrolled job runs once and pays its destination's posted compute tariff. The two-hour warm-up, ten-hour measurement interval, local arrivals, CPU portability assumption and speed conversion follow the earlier replay. [Five-site setup and source dates](2026-12-16_five_platform_replay.md)

| Information arm | Per-platform undiscounted monetary rate used to choose a placement | Discount used to choose a placement |
|---|---|---|
| Public | Population mean rate conditional on the public platform and source speeds | Mean discount over the four half-lives |
| Rates | Job's true rate vector | Mean discount over the four half-lives |
| Patience | Population mean rate conditional on speeds | Submitting account's true half-life |
| Both | Job's true rate vector | Submitting account's true half-life |

For job $j$ routed to $k$, $Q_{jk}$ is requested node-hours on that machine and $r_k$ is its posted rate. All four arms maximize expected completion value less posted tariffs over the same feasible assignments. With all reports, a candidate earns $b_{jk}Q_{jk}2^{-T_j/h_j}-r_kQ_{jk}$, where $T_j$ includes federation wait, native queue wait and runtime. An undisclosed patience report is integrated out by averaging the four **discount factors** at the candidate finish. The known prior gives equal mass to 3 minutes, 10 minutes, 2 hours and infinity. Rate draws are uniform on [6, 10] in the native-rate model. The speed-normalized model multiplies each rate by destination CPU speed divided by source speed. This cancels the effect of a slower site purchasing more node-hours in the undiscounted value. Its public expected rate includes the same multiplier. Rates and patience are independently drawn. [Information controls and live allocator](../studies/five_platform_information.py)

The four seeds 0–3 redraw both individual job/site rates and site-scoped account patience. Each draw is shared across policies and the same underlying uniform rates are used in both rate models. Seed 0 reproduces the previous five-platform types. The seed-0 native full-disclosure replays reproduced the archived grouped allocator's means in both streams, and the earliest-finish replays reproduced all three previously available stream/model controls. In the evaluations everyone is scored with their original true rate vector and patience, including users whose reports were hidden. Gross credits value the forecast finish in the snapshot experiment and the native finish in the end-to-end experiment. Net credits subtract the posted bill. These outcomes measure the value of information under truthful reports and fixed posted pricing. The four draws quantify sensitivity to synthetic preferences on two constructed workloads. Strategic disclosure, willingness to pay a competitive premium, and portability beyond the modeled CPU/width constraints remain separate empirical questions.

## Identifying competition on the same queues

We ran the bid-blind earliest-finish dispatcher, kept its exact FIFO admissions by tick, then replayed those admissions. Immediately before the first member of each group entered a queue, we queried the native snapshot for each eligible ordered subset needed to construct a complete placement. We enumerated **350,260 feasible destination vectors across 3,837 measured groups**. All four arms and all preference draws chose from each group's same menu. The instrumented reference replay reproduced every enrolled placement, start, finish and bill and every per-site local-wait summary. Native forecasts have access to current queues and modeled job durations. Later arrivals can change actual finishes. [Snapshot experiment](../studies/disclosure_snapshots.py)

For each job let $t_j^0$ be its best forecast turnaround if it alone enters the current queues. Write $t_j(x)$ for its forecast under a complete group placement. The smallest unavoidable worst delay, in seconds, is

$$
D=\min_x\max_j\max(0,t_j(x)-t_j^0).
$$

For each placement we recorded the set of jobs able to attain or beat $t_j^0$. We discarded sets strictly contained in another attainable set. A group has a transferable early finish if at least two different sets remain. A job can personally exchange that finish if it belongs to some of those maximal sets and is absent from others. This excludes needless delays on dominated routes and distinguishes the members of an affected group from the jobs that can exchange a finish. A zero-delay group may still gain from a bid that reveals a site preference or a user's willingness to trade time for a lower tariff. The test observes competition inside each public group of three on one reference policy's history. It does not measure all contention among the 32 jobs in a tick or across future arrivals. [Anonymous group counts and delays](../results/five_platform_information/snapshot_groups.csv)

## Reproduce

Using the simulator's Python environment from the repository root, run

```sh
export PYTHONPATH=install/lib/python:experimental
export OPENBLAS_NUM_THREADS=1
out=experimental/federated_market_new/results/five_platform_information
python -B -m federated_market_new.studies.five_platform_information --workers 6 --out "$out"
python -B -m federated_market_new.studies.disclosure_snapshots --out "$out"
python -B -m federated_market_new.studies.plot_disclosure "$out"
```
