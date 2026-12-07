# Does patience improve placement when every job must run?

**Yes for modeled user surplus.** Joint placement completed all 5,223 enrolled jobs in every replay. Giving it individual patience increased mean realized surplus from **9.975 to 10.369 credits per job (+3.95%)** and changed the site for **18,253 of 41,784 job-and-draw pairs (43.68%)**. Every draw gained, by 0.308 to 0.491 credits per job. Those gains came with longer mean turnaround for enrollees (**351.1 to 393.2 minutes**) and longer mean queue wait for local work (**489.4 to 513.6 minutes**). The earlier experiment allowing refusal found an 8.72% gain at 81.45% coverage. Changing the contract also changes the queues and feasible assignments, so subtracting the two gains would not isolate the effect of refusal. [Paired measurements](../results/guaranteed/paired.csv) · [Earlier experiment](trace_timing.md)

## Three placement rules

Let $B$ be the jobs under consideration, in public arrival order, $K_j$ the compatible platforms for job $j$, and $Q$ the current queue and running state of all platforms. For an ordered list $L$ offered to platform $k$, let $T_{jk}(L\mid Q)$ be the forecast hours from $j$'s original submission to its completion if $k$ admits that list now. Write $a_j$ for the reported value of immediate completion, $\lambda_{u(j)}$ for the user's hourly decay rate, and $c_{jk}$ for the job's posted compute charge. The personalized score in this study is

$$
s_{jk}(L\mid Q)=a_j\exp[-\lambda_{u(j)}T_{jk}(L\mid Q)]-c_{jk}.
$$

The population rule replaces the exponential by its expectation over the four possible patience types. Setting $c_{jk}=0$ gives the gross-value objective used in the team's fixed-stage VCG run. The comparisons below use posted tariffs.

**Single placement.** Take the next job $j$ and choose

$$
k^*\in\arg\max_{k\in K_j}s_{jk}([j]\mid Q).
$$

Append $j$ to $k^*$, refresh $Q$, and then consider the next job. Immediate dispatch does this on arrival. Window-sequential dispatch takes the oldest 32 waiting jobs (or all if fewer) every 30 seconds and applies the same rule one job at a time.

**Joint placement.** A candidate assignment $x$ specifies one compatible destination $x_j$ per job. Let $L_k(x)$ list all jobs sent to $k$ in arrival order. Choose the assignment with the greatest sum of group-dependent scores,

$$
x^*\in\arg\max_{x:\,x_j\in K_j}\;
\sum_k\sum_{j\in L_k(x)}s_{jk}(L_k(x)\mid Q).
$$

Several jobs can enter one queue together. Moving one can change the forecast for others in the same list. The implementation enumerates up to 4,096 candidate assignments and uses improving single-job moves above that limit.

**Repeated matching.** At pass $r$ let $R_r$ be the remaining jobs and $Q^r$ the queues after earlier passes. Freeze the single-job scores $w^r_{jk}=s_{jk}([j]\mid Q^r)$. Choose a matching $M_r$ of compatible pairs to maximize

$$
\sum_{(j,k)\in M_r}w^r_{jk},
\qquad j\in R_r,\quad k\in K_j.
$$

Each job and each platform may appear in $M_r$ at most once. Commit the winners, remove them from $R_r$, refresh the queues, and solve again at the same 30-second tick. Guaranteed service requires a nonempty matching whenever jobs remain. With optional admission, a deferral contributes zero under each of the three rules and an empty matching ends the current window. [Allocation implementation](../completion.py) · [Optional-admission results](trace_timing.md)

## Outcomes at full coverage

The enrolled columns cover the same jobs in every row. Turnaround runs from original submission to completion. Local wait runs from local submission to execution start. Time columns give minutes. The p95 is the nearest-rank percentile pooled over the paired draws. Revenue is the mean **total** posted charges for the 5,223 enrolled jobs per replay. Negative surplus means the realized completion value fell below that job's charge.

The switch column compares the initial destination of the same job under individual and population patience, holding the routing rule fixed. Each percentage pools 41,784 paired outcomes (5,223 jobs × eight draws). Each replay builds its own queues, so earlier placements can also influence a switch. [Paired counts](../results/guaranteed/paired.csv)

| Routing policy | Patience used | User surplus (credits/job) | Negative surplus | Enrolled mean | Enrolled p95 | Local mean wait | Tariff revenue | Switched vs. population |
|---|---|---:|---:|---:|---:|---:|---:|---:|
| Recorded source | None | 9.703 | 48.8% | 524.4 | 1,876.2 | 538.0 | 4,784 | Fixed route |
| Immediate | Population | 9.990 | 23.4% | 338.2 | 1,909.6 | 471.2 | 4,762 | Reference |
| Window-sequential | Population | 9.967 | 24.0% | 348.1 | 1,929.9 | 491.1 | 4,787 | Reference |
| Repeated matching | Population | 7.813 | 47.8% | 538.9 | 2,016.5 | 441.0 | 13,765 | Reference |
| Joint placement | Population | 9.975 | 23.9% | 351.1 | 1,940.7 | 489.4 | 4,719 | Reference |
| Immediate | Individual | 10.368 | 20.1% | 391.8 | 1,907.5 | 515.1 | 4,971 | 42.99% |
| Window-sequential | Individual | 10.357 | 20.2% | 391.7 | 1,920.7 | 512.3 | 4,941 | 44.69% |
| Repeated matching | Individual | 9.538 | 24.8% | 345.7 | 1,746.6 | 467.6 | 7,998 | **51.80%** |
| Joint placement | Individual | 10.369 | 20.2% | 393.2 | 1,920.7 | 513.6 | 4,910 | **43.68%** |

Holding individual patience fixed and changing the routing rule gives a different comparison. Joint placement assigned a different platform than immediate single placement for 5,657 of 41,784 outcomes (13.54%), than same-window sequential placement for 4,923 (11.78%), and than repeated matching for 17,799 (42.60%). [Paired counts](../results/guaranteed/paired.csv)

**Did the 30-second window earn its delay?** With individual patience, joint placement gained 0.00162 credits per job (0.016%) over immediate dispatch. It won on surplus in five of eight draws and took 1.37 minutes longer on average. Against sequential dispatch on the same tick, joint placement gained 0.01276 credits (0.123%) and took 1.46 minutes longer. The two comparisons give little evidence for a batching advantage on this stream. Immediate dispatch also considers the whole waiting pool at arrival events, while the window policies take a prefix. The joint solver used the large-window heuristic on 1,168 of 11,312 measured individual-patience decisions (10.3%). [Per-draw results](../results/guaranteed/runs.csv)

**What did the team's matching rule deliver?** With individual patience, repeated matching finished enrolled jobs **47.5 minutes sooner** on average than joint placement and local jobs waited **46.0 minutes less**. Mean surplus was **0.832 credits per job lower** and mean charges were **0.591 credits higher**. Thus a centre prioritizing response time has a reason to evaluate matching even though joint placement earned higher user surplus in all eight draws. The lowest mean enrolled turnaround in the full table was immediate dispatch with population patience (338.2 minutes).

**What did the local queues pay?** Without any enrolled jobs, the same 2,476 local attempts waited **40.5 minutes** on average. Enrolling jobs under population and individual joint placement added **448.9** and **473.1 minutes** per local attempt, respectively. Including execution for both cohorts, mean turnaround across all 7,699 measured attempts rose from **454.1 to 490.5 minutes** when joint placement received individual patience. This calculation weights every attempt equally and uses the fixed mean local runtime of 182.0 minutes. The score optimizes enrolled users' forecast surplus and gives no weight to additional local wait. [Local-only control](../results/guaranteed/local_only.csv) · [Queue measurements](../results/guaranteed/runs.csv)

The follow-up runs the existing turnaround dispatcher on these same three platforms and pairs its decisions with immediate personalized placement. [Dispatcher comparison](recorded_dispatcher.md)

## Completion value, payment and user surplus

Credits are the simulation's unit for both value and money charged. At realized turnaround $T_j$ hours, the job receives modeled completion value $V_j=a_j e^{-\lambda_{u(j)}T_j}$, pays the bill $P_j$, and retains user surplus $u_j=V_j-P_j$. The centre's receipts are the sum of the bills. The replay assigns the instantaneous value $a_j$ at 6–10 credits per reference node-hour of work. The trace supplies job timings and widths.

Each entry below is a mean per enrolled job under guaranteed service and individual patience, rounded independently. The placement objective deducts the posted compute tariff throughout this table. The last row changes only the payment rule on the repeated-matching schedule. [Placement measurements](../results/guaranteed/runs.csv) · [Paired VCG bills](../results/stage_vcg/tariff.csv)

| Placement rule | Billing rule | Gross completion value | Payment | User surplus |
|---|---|---:|---:|---:|
| Immediate single | Posted tariff | 11.320 | 0.952 | 10.368 |
| Single within a window | Posted tariff | 11.302 | 0.946 | 10.357 |
| Joint | Posted tariff | 11.309 | 0.940 | 10.369 |
| Repeated matching | Posted tariff | 11.069 | 1.531 | 9.538 |
| Repeated matching | Fixed-stage VCG | 11.069 | 5.580 | 5.489 |

Repeated matching with the tariff in the allocation score had a mean turnaround of 345.7 minutes under both billing rules. The gross-value VCG run used a different allocation score. [Turnaround, tail latency, and local queue wait for both VCG objectives](stage_vcg.md#turnaround-and-queue-wait)

The near-tie in mean surplus between joint and immediate single placement also hides individual differences. Joint gave 4,209 of 41,784 job-and-draw pairs higher surplus (10.07%), 20,627 lower surplus (49.37%) and 16,948 equal surplus within $10^{-9}$ credits (40.56%). These counts measure the direction of a change. The mean gain of 0.00162 credits per job weights each change by its size. [Paired job outcomes](../results/guaranteed/paired.csv)

## Which users gained?

Each row compares the same job under joint placement using individual versus population patience. A positive time difference means later completion with individual patience. Counts include all eight user-type draws on the same underlying jobs.

| Value half-life | Job-and-draw pairs | Changed site | Change in mean turnaround | Change in charge/job | Change in net credits/job |
|---|---:|---:|---:|---:|---:|
| 3 minutes | 11,901 | 42.4% | +109.1 min | −0.290 | +0.270 |
| 10 minutes | 10,924 | 30.2% | +45.7 min | −0.177 | +0.135 |
| 2 hours | 8,803 | 52.3% | −218.0 min | +1.100 | +1.026 |
| Infinite | 10,156 | 52.2% | +185.4 min | −0.272 | +0.272 |

The two-hour class paid more and finished **3.63 hours earlier on average**. For the infinitely patient class, every credit of improvement came from a lower charge. The two fastest-decaying classes also paid less and finished later on average. On long waits or long runtimes, much of their exponential completion value has already decayed. Their mean realized surplus under personalized placement remained negative (−0.454 and −0.236 credits respectively). This matters for a service contract that commits them to run.

Across jobs, **41.2% gained** surplus and **14.5% lost** it, with the rest unchanged to a tolerance of $10^{-9}$ credits. Gross completion value rose by 0.431 credits per job and charges rose by 0.037, yielding the 0.394-credit net gain. The share of placements sent to Tuolumne rose from 43.1% to 56.6%. These are stream-wide policy changes with queue feedback. A unilateral bid change would require a separate counterfactual. [Paired outcomes by patience and draw](../results/guaranteed/paired.csv)

Among the **18,253 joint-placement switches** when the router used individual patience, 14,817 (81.2%) gained surplus and 3,436 (18.8%) lost it. **9,970 (54.6% of switchers) finished later and still gained surplus.** The count follows from the saved route totals. For the same CPU work, the posted charge increases from Tuolumne to Corona to Tioga. Of the switches to a cheaper site, 12,023 finished later and 2,053 lost surplus. Every loss on a cheaper route must come from a later finish, because earlier or equal completion preserves at least as much gross value. Every switch is classified as a gain or a loss, and a later finish at a higher price cannot gain. This leaves 12,023 − 2,053 = 9,970 later finishes with a gain. [Switch counts by route](../results/guaranteed/switches.csv) · [Tariffs and speeds](../platforms.py)

Personalization switched the destination for 3,985 of 7,792 jobs alone in their window (51.1%) and 14,268 of 33,992 jobs sharing a window with others (42.0%), pooling across draws. Both groups can encounter existing native queues. The split describes the number of federation bidders present at the tick. [Window-size counts](../results/guaranteed/switches.csv)

## How the federation chooses a different platform

A switch compares two initial placements of the same job at the same 30-second clearing. One replay uses the population patience curve and the other uses the individual users' curves. Each replay commits the job to one native queue for its entire run.

### Where jobs went

Read across a row to see what happened to jobs the population rule sent to that machine. The diagonal counts jobs assigned to the same site under both rules. The six off-diagonal cells sum to **18,253 switches** across the eight draws.

| Site with population patience | Individual → Corona | Individual → Tioga | Individual → Tuolumne | Total |
|---|---:|---:|---:|---:|
| Corona | 6,960 | 1,536 | 5,496 | 13,992 |
| Tioga | 2,529 | 2,838 | 4,409 | 9,776 |
| Tuolumne | 2,198 | 2,085 | 13,733 | 18,016 |
| **Total** | **11,687** | **6,459** | **23,638** | **41,784** |

**Tuolumne drew 9,905 placements from Corona and Tioga, while 4,283 went the other way.** In the paired replays, jobs switched to Tuolumne paid 0.87 credits less and finished 361 minutes later on average. Jobs switched away paid 2.38 credits more and finished 465 minutes earlier on average. All 5,305 switches in the infinitely patient class went to Tuolumne, the cheapest site for the same reference work. Among jobs with a two-hour half-life, 2,154 left Tuolumne and 1,105 moved to it. Across all six routes, 12,434 moves to cheaper sites saved 8,726 credits in total. The other 5,819 moves cost an additional 10,256 credits, which explains how mean charges rose even as more jobs chose the cheapest site. [Flows by site, patience and draw](../results/guaranteed/switches.csv)

### Why a destination changed

For a single job with instantaneous value $a$ and decay rate $\lambda$ per hour, site $q$ outranks site $p$ when

$$
a\left(e^{-\lambda T_q}-e^{-\lambda T_p}\right)>P_q-P_p .
$$

Here $T$ is the forecast time in hours from submission to completion, including the federation wait, the local queue wait and execution. $P$ is the posted charge. A higher-priced site wins this comparison when earlier completion preserves enough value to pay the premium. For an infinitely patient user the left side is zero, so price decides a single-job clearing. The population rule averages the exponential over the four patience types. With several jobs in the window, the solver compares the **sum** of scores and forecasts the queue made by the whole proposed assignment. Sending one job elsewhere can make an earlier finish possible for another.

Earlier placements also change the queues a new job encounters. To distinguish that effect from changing the current batch's reports, we scored the same batch at the same tick two extra ways. First we used individual patience with the queues produced by population routing. Then we used population patience with the queues produced by individual routing. Each extra calculation used the same joint solver and left the actual admissions to the original replay. Each switched placement appears in exactly one row, according to which changes reproduced its final personalized destination.

| Which change reproduced the destination? | Switched placements | Share of 18,253 |
|---|---:|---:|
| Current reports alone, on the original queues | 11,093 | 60.77% |
| Queue history alone, using the population curve | 3,369 | 18.46% |
| Either change on its own succeeded. | 2,139 | 11.72% |
| The destination appeared only when reports and queues changed together. | 1,652 | 9.05% |

For a multi-job batch, the report comparison changes everyone's patience together. Of the 11,093 switches in the first row, **2,142 occurred with just one job in the window**. In those cases changing that user's own curve on the original queues was enough to change the assigned site. [Counterfactual counts](../results/guaranteed/switches.csv)

**Three single-job clearings show the decisions in credits and minutes.** These are the first qualifying examples for each case in draw 0. The first two compare scores on the original population queues, so each job sees identical forecasts and prices under both reports.

- **Tuolumne → Tioga to buy time.** A two-node job faced a forecast of 784 minutes to completion for 1.50 credits on Tuolumne, or 209 minutes for 18.77 credits on Tioga. The population curve gave Tuolumne a net score of 24.78 against Tioga's 15.01. With the user's two-hour half-life, the scores became −0.38 and 12.33. This user valued the earlier completion enough to pay the premium. The two committed replays finished the job in 764 and 209 minutes, respectively.
- **Tioga → Tuolumne to save the charge.** A one-node job could finish in 0.95 minutes on Tioga for 0.0362 credits or in a forecast 39.1 minutes on Tuolumne for 0.0029. The population curve chose Tioga. This user's value was constant at 0.183 credits however long the job took, giving Tuolumne the higher surplus. In the personalized replay it finished there in 59.1 minutes and paid the lower charge.
- **Tioga → Corona because earlier placements filled Tioga.** For a one-node job with a three-minute half-life, Tioga originally forecast 3.35 minutes to completion against Corona's 5.07. Under the personalized queue history, Tioga's forecast rose to 6.88 minutes while Corona's stayed at 5.07. Both scoring rules picked Tioga on the first queues and Corona on the second. [Forecasts, charges, scores and realized finishes for all three cases](../results/guaranteed/switch_examples.csv)

## Experiment

Each user enrolls a rigid job to run once on a compatible platform at its posted tariff. The federation selects the destination. The local scheduler determines the actual start and finish. All policies serve the same job IDs, including jobs whose completion value ultimately falls below the charge. This changes one substantive assumption in the earlier replay, where deferral had zero current payoff and some jobs were never admitted. [Earlier replay and service contract](trace_timing.md)

The replay uses September 5, 2026 as warm-up and September 6–8 as the measurement interval. It preserves recorded submission times, source durations, node counts, and the 2,476 measured local attempts at their original sites. The 5,223 enrolled jobs come from historically successful attempts. Corona, Tioga and Tuolumne expose 60, 16 and 576 nodes, respectively, running native DR_EVT FCFS/EASY queues. Candidate forecasts know durations and current queues. Subsequent arrivals can change the realized outcome. The three tariffs, public CPU speed ratios and alternative durations are modeling assumptions. [Workload](../replay/recorded.py) · [Native forecasts](../queues/snapshot.py)

Both information conditions know the same job-specific instantaneous value. The individual condition also knows the user's assigned value half-life. The population condition averages over the four equally probable half-lives of 3 minutes, 10 minutes, 2 hours and infinity. Each of eight draws assigns one type per site-scoped user and keeps it for all their jobs and policies. Every result is evaluated using the actual draw. The objective sums completion values discounted from original submission, less the posted charges. It excludes local users' preferences and centre costs. The eight draws measure preference sensitivity on one three-day workload.

## Placement and controls

- **Immediate dispatch** sends a job to the compatible site with highest forecast surplus on arrival. **Window-sequential** uses the same choice in arrival order at each 30-second tick.
- **Repeated matching** chooses a maximum-weight nonempty matching of jobs to compatible sites. A pass may send several jobs to distinct sites. If all remaining offers are losses, the best nonempty match is one least-negative pair. The federation updates the queues and repeats at the same timestamp until the selected batch is empty.
- **Joint placement** assigns every job in the batch, allowing multiple jobs on one site in public arrival order. The solver enumerates up to 4,096 complete assignments. Above that limit it starts each job on its best site when forecast alone and accepts one-job moves that improve total forecast surplus.
- Each window takes up to 32 waiting jobs. The federation continues clearing after the last arrival and drains every native queue. Each replay checks native admissions and finishes for the enrolled and local cohorts. The **source-routing** control sends all enrollees directly to their recorded sites. A **local-only** control replays the same local arrivals without enrolled jobs, providing a baseline for additional local queue wait. [Clearing rules](../completion.py) · [Study runner](../studies/guaranteed_study.py)

The 38 native schedules comprise four population schedules, 32 personalized schedules, source routing and the local-only control. Population and source schedules are scored under each of the eight draws. Source routing and the immediate, sequential and matching population controls reproduce the corresponding full-coverage outcomes of the prior replay. The joint search space and heuristic initialization change when every assignment must be complete. The loaded stream represents three consecutive days on modeled half-machine shares, with site-specific alternatives inferred from CPU speed ratios. Values and patience are synthetic, and tariff revenue measures charges before operating costs.

## Reproduce

With the [package environment and recorded inputs](../README.md#setup) available, run

```sh
OPENBLAS_NUM_THREADS=1 \
  python -B -m federated_market_new.guaranteed_study \
  --seeds 8 --workers 4 --out /tmp/guaranteed-placement
```

The route comparison replays the one population and eight individual joint schedules. It also clears each measured batch under the alternative reports before committing the scheduled assignments. The outputs give aggregate flows and anonymized examples. [Switch analysis](../studies/placement_switches.py)

```sh
OPENBLAS_NUM_THREADS=1 \
  python -B -m federated_market_new.placement_switches \
  --seeds 8 --workers 4 --out /tmp/guaranteed-placement
```
