# Window VCG over destination and entry order

**December 23, 2026.** This note responds to the team's *Full model with VCG mechanism* write-up, which is not in the repository. It proposes how to implement that model in this package and answers the write-up's second open question, platform cost recovery. The proposed mechanism is exact VCG over a fixed family of plans. Each 30-second window is split into arrival-ordered groups of three or four jobs. For each group, the mechanism considers every destination, every entry order on each machine and declining the job, and scores each plan with shadow copies of the native queues. This replaces repeated matching with per-pass bills. Most of the pieces already exist in the older dispatch-by-auction prototype and in [`completion.joint`](../completion.py).

## The model, in this package's terms

The write-up defines a job type $\theta_j=(a_j,\lambda_j,n_j,d^*_j,b_j)$. Only $a_j$ and $\lambda_j$ are private. It also defines a machine state $s_k$, a scheduling policy $\sigma_k$, an operating cost $c_k$ per core-hour and an assignment $x_{jk\ell}$. Each job receives at most one $(k,\ell)$ and each $(k,\ell)$ holds at most one job. Welfare is $\sum_j v_j(x)-c_k n_j d_j(x)$, where completion time $\tau_j(x)=w_j(x)+d_j(x)$ comes from running the native schedulers on the whole assignment. Payments are Clarke pivots.

| Write-up | Here |
|---|---|
| $a_j$, value per core-hour | `a_star` in [`job_type_priors`](../job_type_priors/README.md), per reference node-hour |
| $n_j$, $d^*_j$, $b_{jk}$ | `Job.num_nodes`; source runtime × `reference_speed`; `Platform.fits` |
| $s_k$, $\sigma_k$ | a [`KnownDurationSite`](../queues/snapshot.py) snapshot; FCFS with EASY backfill |
| $c_k$ | `LC_CORE_HOUR_TARIFFS` in [platforms](../platforms.py), until real operating costs are available |
| $x_{jk\ell}$ | machine $k$ and position $\ell$ among this window's jobs appended to $k$ |

**What $\ell$ means.** DR_EVT cannot reorder a queue after submission. Its FCFS policy does follow the order of jobs appended in the same second. Appending Y then Z gives a different schedule from Z then Y (see the counterexample below). Work admitted earlier stays ahead of the window's jobs. The federation can therefore choose $\ell$ by choosing the append order. It needs no market-held book like the one in `lc_traces/future/priority`.

**What is scarce.** The scarce good is an earlier completion. A queue admission is not scarce, because every compatible queue accepts any number of jobs. Choosing $k$ and $\ell$ for a group decides who receives the early finishes those native schedulers can deliver.

## What the earlier designs established

| Design | Good sold | What it established |
|---|---|---|
| Free-node auction ([federated_market](../../federated_market/market.py)) | Nodes free now; winners start at once | Without reservations, wide jobs starve. Selling leftover nodes below price caused most of the measured regret. Values ignored time, so waiting cost nothing. |
| Shadow heads ([shadow](../../federated_market/lc_traces/future/shadow/README.md)) | A head reservation plus backfill slots | The reservations, not the prices, removed starvation. Heads were committed without regard to start time, and 95 of 512 VCG heads ended later than they would have elsewhere. |
| Market-held book ([priority](../../federated_market/lc_traces/future/priority/README.md)) | A position in a queue held by the market | VCG did not beat FCFS. Per-machine bids let money choose the machine. A reported delay rate also bought protection from later jobs passing it. |
| Dispatch by auction ([dba.py](../../federated_market/lc_traces/future/dispatch/dba.py)) | A place at the back of a native queue, groups of up to 8, FIFO | Exact VCG was cheap, since groups averaged 3.2 jobs. Posted, VCG and first price produced nearly identical schedules and sent 85–87% of node-hours to Tuolumne. EASY produced negative pivots. |
| Repeated matching with pass pivots ([stage VCG](stage_vcg.md)) | One admission per machine per pass | The pass rule invents scarcity. Jobs got the same finish for a lower bill by winning a later pass. Guaranteed placement paid 5,927 negative bills. |
| Dispatchers without bids ([population](2026-12-20_population_dispatch.md), [three curves](2026-12-21_three_curve_dispatch.md)) | — | Routing on forecasts produces most of the gain. Individual preferences added 0.005 credits/job. |

The dispatch-by-auction prototype is the write-up's model without entry order or patience curves. It treats queued jobs as unaffected.

## The proposed mechanism

**Plans.** At each clearing, take the first 32 waiting jobs and split them into consecutive groups of $g$ jobs in arrival order. A plan for a group assigns each job a compatible machine or declines it. It also gives the jobs sharing a machine any append order. Groups clear one after another at the same timestamp, and each sees the queues left by the previous group.

**Objective.** For plan $x$,

$$
W(x)=\sum_{j\in\text{group}}\Big(\hat v_j\big(\hat\tau_j(x)\big)-c_k n_j d_{jk}\Big)-L(x).
$$

- $\hat\tau_j(x)$ is the forecast completion from shadow queues for the whole plan, measured from original submission. Forecasts use durations available at submission.
- $L(x)$ is a public, imputed cost of the delay the plan causes jobs that do not bid in this group: local jobs and work admitted earlier. A natural form is $\bar\omega\sum_q n_q\Delta_q(x)$. Here $\Delta_q$ is job $q$'s added forecast delay relative to declining the whole group, and $\bar\omega$ is a published value of delay per node-hour.
- Delay to future arrivals enters through a backlog markup on $c_k$, as in the prototype's reserve $c_k(1+\beta\cdot\text{backlog}_k)$.

**Allocation and payment.** Choose $x^*\in\arg\max W$ exactly over the group's plans. A declined job pays nothing. A winner $j$ on $k$ pays

$$
p_j=c_k n_j d_{jk}+W^*_{-j}-\big(W(x^*)-w_j(x^*)\big),
$$

where $W^*_{-j}$ is the best plan with $j$ declined. Bills are fixed at clearing on the forecast. Nothing is sold below $c_k$, and there is no leftover rule.

**Properties for one group.** Hold fixed the queue snapshot, the public sizes, durations and forecast model, and the plan family.

- **Truthful reporting is weakly dominant.** The family does not depend on reports, and the maximization over it is exact. This is VCG over a restricted range ("maximal in range"). A job reports $(\hat a_j,\hat\lambda_j)$, and its utility is evaluated on the forecast completion.
- **$L$ and the backlog markup do not break truthfulness.** Both depend only on the plan and public data.
- **No truthful job loses by participating, on the forecast.** Declining $j$ in $x^*_{-j}$ leaves the other jobs exactly as they were, so $W(x^*)\ge W^*_{-j}$ and $u_j\ge0$.
- **Bidding cannot move a job into a cheaper sub-auction.** Groups are formed by arrival order, so a job's own report never changes which group it competes in. Pass membership under repeated matching did depend on the report.

**Size.** Welfare adds up across machines, because each machine's plan value depends only on its own ordered list of jobs. A subset dynamic program over machines, the same idea as the prototype's per-machine tables, finds $x^*$ and every $W^*_{-j}$ from one table per machine. The pivots need no additional forecasts. The cost is the number of distinct ordered job lists to forecast. On five machines:

| Group size $g$ | Plans | Distinct shadow forecasts |
|---:|---:|---:|
| 3 | 316 | 80 |
| 4 | 2,721 | 325 |
| 5 | 25,946 | 1,630 |
| 6 | 271,801 | 9,785 |

Groups of three or four fit the existing forecast path. In the replay below, the p95 clearing time per 30-second tick was at most 1.6 s, for free order with groups of four. The replay averaged 26–59 distinct forecasts per group of three, below the 80 in the table, which counts every job on every machine.

## Platform cost recovery

The write-up asks whether $\sum_{j\to k}p_j\ge\sum_{j\to k}c_kn_jd_{jk}$ for each platform $k$. Each winner pays $c_kn_jd_{jk}$ plus its externality, the bracketed difference above. So the condition holds for every platform whenever no winner's externality is negative.

**Lemma (FCFS without backfill).** Take one machine with known durations, running jobs that release at known times, and a queue in which no job starts before every job ahead of it has started. Removing any queued job $j$ never makes another job start later.

*Proof.* Jobs ahead of $j$ are unaffected. For the others, induct in queue order. Write $s_i$ and $s'_i$ for starts with and without $j$, and suppose $s'_l\le s_l$ for every $l<i$ other than $j$. Let $t=s_i$.

- **Every job running at $t$ without $j$ was also running at $t$ with $j$.** Such a job is either an initial running job or a queued job $l<i$. For a queued $l$, $s'_l\le t<s'_l+d_l\le s_l+d_l$ and $s_l\le s_i=t$, so $l$ was running at $t$ with $j$ present too. Without $j$, at least as many nodes are therefore free at $t$, and $i$ fits.
- **No job ahead of $i$ starts after $t$ without $j$.** For the job directly ahead of $i$, $s'_{\text{prev}}\le s_{\text{prev}}\le t$.
- **Free capacity only grows from there.** No new job starts after that point before $i$, so $i$ can start at $t$ and $s'_i\le t$. ∎

Values do not increase with completion time, and $L$ does not decrease with others' delays. Declining $j$ in $x^*$ therefore gives every other bidder at least as much value and every non-bidder no more delay. This shows $W^*_{-j}\ge W(x^*)-w_j(x^*)$, so $p_j\ge c_kn_jd_{jk}$. The argument holds for FIFO entry and for free entry order. Under FCFS without backfill, a job appended at the back delays no queued job, so $L$ is zero there.

**EASY and conservative backfill are not covered.** The counterexample below is reproduced in DR_EVT. The machine has 6 nodes. At time 0, R1 holds 3 nodes until 1000 s and R2 holds 1 node until 5000 s. The group is X (6 nodes, 100 s), Y (4 nodes, 100 s) and Z (2 nodes, 4000 s), all with exact limits.

| Append order | X | Y | Z |
|---|---|---|---|
| X, Y, Z | 5000–5100 | 4000–4100 | **0–4000** |
| Y, Z (X removed) | — | 1000–1100 | **1100–5100** |
| Z, Y (X removed, reordered) | — | 4000–4100 | 0–4000 |

With X at the head of the queue, its reservation is at 5000 s, so Z can backfill at once. Without X, Y becomes the head with a reservation at 1000 s and one spare node, so Z waits. Conservative backfill gives the same starts. FCFS without backfill gives Y 1000–1100 and Z 1100–5100 without X, against 5100–5200 and 5100–9100 with X, which agrees with the lemma.

Suppose operating costs are zero, X is worth 20, Y is worth 5 at any finish, and Z is worth 10 if it finishes by 4500 s and nothing after.

- **FIFO entry.** The best plan without X admits Z alone (worth 10, against 5 for Y then Z). With X, the others earn 15, so X's externality is $10-15=-5$ and the federation pays X 5 credits.
- **Free entry order.** The plan Z then Y without X reproduces the others' outcomes exactly. X's externality is 0 and X pays its cost.

The prototype's checker builds a similar case (`negative_pivot` in [`check_dba.py`](../../federated_market/lc_traces/future/dispatch/check_dba.py)). Its README reports 7 jobs with negative pivots across all its runs, 5 of them paid.

Free entry order handles these two cases. It does not handle every case once work is already queued ahead of the group, because that work holds the head reservation and the group can only backfill around it. A smallest example from a random search, reproduced in DR_EVT and kept as a regression test in [`test_group_vcg.py`](../tests/test_group_vcg.py): the machine has 6 nodes, R holds 1 node until 1000 s, Q1 (1 node, 4000 s) runs and Q2 (6 nodes, 50 s) waits at the head with its reservation at 4000 s. The group is A (4 nodes, 1000 s), B (5 nodes, 1000 s) and C (2 nodes, 2000 s).

| Append order | A | B | C |
|---|---|---|---|
| A, B, C | 0–1000 | **1000–2000** | 4050–6050 |
| B, C (A removed) | — | **2000–3000** | 0–2000 |
| C, B (A removed, reordered) | — | **2000–3000** | 0–2000 |

A fills four nodes until 1000 s, which keeps C from backfilling at once and lets B start when R and A release. Without A, C backfills at 0 in either order and B waits for it. With A worth 20, B worth 10 if it finishes by 2000 s and C worth 1, the best plan without A admits B alone (10) while the others earn 11 with A, so A's externality is −1. Conservative backfill gives the same starts.

The [entry-order search](../studies/entry_order_search.py) draws machines of 4, 6 or 8 nodes, one to three running jobs, zero to three queued jobs and random groups, with integer durations drawn uniformly so that no end time ties a reservation. A case fails when, for some order and some removed job, no order of the remaining jobs gives every remaining group member and every queued job a start no later than before.

| Policy | Group size | Jobs queued ahead | Cases failing | Seed |
|---|---:|---:|---:|---:|
| EASY | 3 | none | 0 of 5,000 | 1 |
| EASY | 4 | none | 0 of 2,000 | 2 |
| EASY | 3 | 0–3 | 2 of 5,000 | 3 |
| EASY | 4 | 0–3 | 4 of 2,000 | 4 |
| Conservative | 3 | 0–3 | 2 of 5,000 | 5 |

In every failing case a group member, not only queued work, was made worse off. With nothing queued ahead, the group's first job becomes the head, and choosing the order chooses who holds the reservation; I found no failure there but have no proof. I propose:

1. State the lemma for the paper, and the EASY counterexamples as its limit.
2. Run the native EASY policy in experiments, floor each bill at $c_kn_jd_{jk}$, and report how often the floor binds. The replay below does this.

The floor gives up exact truthfulness only in the groups where it binds.

## What this does not settle

- **Across windows and groups.** The guarantees hold within one group on its forecasts. A declined job returns in the next window and may face less competition. A job can also time its arrival.
- **Forecasts against realized outcomes.** Realized completions differ from forecasts. The prototype found that 38–47% of jobs started earlier than quoted under upstream routing. Bills are fixed on the forecast, so realized utility can differ from what the bill assumed.
- **Several jobs per user.** A user who submits several jobs can coordinate their reports, which the single-bidder guarantee excludes.
- **Data inputs.** The [recorded loader](../replay/recorded.py) sets each limit equal to the observed runtime, which gives the forecasts hindsight. Use requested limits or a learned estimate. The [five-platform streams](../replay/five_platforms.py) do this only in part: forecasts use requested limits for running jobs but actual runtimes for waiting jobs and the job being placed.
- **Scoring.** Score plans with shadow DR_EVT queues. Do not use the copied multi-cluster estimate in [`performance_dispatch.py`](../studies/performance_dispatch.py). Once a job waits at the head of the queue, that estimate ignores the new job's width.
- **Value form.** Three forms are in use:
  - the write-up's $a_jn_jd^*_j\exp(-\lambda_j(\tau_j/d^*_j-1))$, which exceeds $a_jn_jd^*_j$ when $\tau_j<d^*_j$ (as does [`reference_value.py`](../job_type_priors/reference_value.py));
  - the completion auction's $\exp(-\lambda T)$;
  - the prior note's linear cutoff.

  The paper needs one.
- **Value prior.** The current prior leaves 41.9% of jobs unable to cover the cheapest bill even with zero wait ([cutoff study](2026-12-20_five_platform_cutoff.md)). Results with mandatory placement mostly measure cost.

## Evaluation against the multi-cluster dispatcher

**Arms.** Give every arm the same shadow-queue forecaster, eligibility, clearing clock and local workload.

1. Multi-cluster's earliest-finish dispatcher.
2. The same dispatcher with the posted cost as a tie-break, or utility routing at posted prices.
3. Group VCG with FIFO entry.
4. Group VCG with free entry order.
5. Repeated matching with pass pivots, as the strawman.

**Measures.**

- Gross value at actual completion less operating cost.
- Enrolled turnaround and bounded slowdown, including the p95.
- Local wait at each site.
- Revenue against operating cost per platform, and how often the floor binds.
- Unilateral reporting gains.
- Clearing time.

**Expectation.** The dispatcher should keep the shortest turnaround. The auction can gain welfare only where jobs compete for the same early finish. The [two-job study](2026-12-21_two_job_windows.md) found such conflicts in 71 of 409 windows, so report how often they occur alongside any gain. Arms 3 and 4 isolate what entry order adds. Sweeping $\bar\omega$ traces enrolled value against local wait, the trade-off figure in the [paper plan](hpdc_2027_plan.md).

Compared with the dispatch-by-auction prototype, the new elements are the choice of entry order, patience curves, pricing delay to non-bidders and the cost-recovery result.

## Prototype

- **[`group_vcg.py`](../group_vcg.py).** `GroupVcg` clears one group exactly. It enumerates destination vectors and caches each machine's best entry order for each set of members, so the pivots reuse the same forecasts. It does not yet use the subset program. Options: `orders="fifo"` or `"free"`, guaranteed or optional placement, `delay_price` for $\bar\omega$, and the floor at $c_kn_jd_{jk}$, with counters for negative externalities and floor binds. It serves directly as the market's `choose` callable.
- **[`KnownDurationSite.quote_with_pending`](../queues/snapshot.py).** Returns the group's forecast starts and those of every job already waiting, from the same shadow queue. $L(x)$ compares the pending starts with the plan that declines the whole group.
- **[`market.py`](../market.py).** A list of billed decisions now enters each machine in list order, so a mechanism can set the entry order. A decision naming a job outside the group is an error.
- **[Five-platform replay](../studies/five_platform_replay.py).** `--orders` runs the arms below. The digest check requires the FIFO group VCG to reproduce the existing `exact-fifo` schedule, which it does for groups of three and four in both streams.
- **Tests.** [`test_group_vcg.py`](../tests/test_group_vcg.py) covers both counterexamples, the floor, agreement with `completion.joint` and the pilot bills, a check for profitable misreports in the pilot, and the delay price on a backfill that delays a queued job.

## Replay results

**December 24, 2026.** These are the two five-platform streams of the [replay note](2026-12-16_five_platform_replay.md), seed 0, native rates, 32-job prefixes split into arrival-ordered groups, and guaranteed placement. Every group VCG arm floors bills at the posted cost $c_kn_jd_{jk}$, with $c_k$ the posted tariff. Value less tariff is realized value at actual completion less the posted cost, in credits per enrolled job. Turnaround and local wait are in minutes. Floor binds count winners with a negative externality over all clearings, warm-up included, out of 5,000 winners in A and 6,360 in B. Clearing time is the 95th percentile over 30-second ticks of the time to clear every group in the tick. [All rows](../results/five_platform_order/mechanisms.csv)

**Stream A** (3,526 enrolled jobs measured)

| Arm | Value less tariff | Bill | Above tariff | Mean turnaround | p95 turnaround | Local wait | Floor binds | Clearing p95 (ms) |
|---|---:|---:|---:|---:|---:|---:|---:|---:|
| Earliest-finish dispatcher, posted | **89.022** | 4.549 | 0% | **97.1** | **418.6** | 102.4 | — | 70 |
| Group VCG, $g=3$, FIFO | 78.024 | 9.197 | 2.47% | 105.6 | 463.7 | 69.7 | 0 | 223 |
| Group VCG, $g=3$, free order | 78.110 | 9.186 | 2.01% | 106.0 | 465.6 | 69.6 | 0 | 480 |
| Group VCG, $g=4$, FIFO | 78.296 | 9.438 | 3.55% | 105.6 | 463.7 | 69.7 | 0 | 342 |
| Group VCG, $g=4$, free order | 78.369 | 9.403 | 2.89% | 105.8 | 460.8 | **68.7** | 0 | 1,228 |
| Group VCG, $g=3$, FIFO, $\bar\omega=1$ | 78.023 | 9.197 | 2.52% | 105.3 | 461.5 | 69.1 | 1 | 227 |
| Group VCG, $g=3$, free, $\bar\omega=0.01$ | 78.110 | 9.186 | 2.47% | 105.9 | 465.2 | 69.6 | 0 | 476 |
| Group VCG, $g=3$, free, $\bar\omega=0.1$ | 78.108 | 9.186 | 2.24% | 105.7 | 464.9 | 69.4 | 1 | 471 |
| Group VCG, $g=3$, free, $\bar\omega=1$ | 78.111 | 9.173 | 1.90% | 105.4 | 464.3 | 69.2 | 1 | 481 |
| Group VCG, $g=3$, free, $\bar\omega=8$ | 78.111 | 9.173 | 1.90% | 105.4 | 464.3 | 69.2 | 1 | 459 |

**Stream B** (6,146 enrolled jobs measured)

| Arm | Value less tariff | Bill | Above tariff | Mean turnaround | p95 turnaround | Local wait | Floor binds | Clearing p95 (ms) |
|---|---:|---:|---:|---:|---:|---:|---:|---:|
| Earliest-finish dispatcher, posted | 46.100 | 2.527 | 0% | **29.1** | **77.7** | 267.5 | — | 64 |
| Group VCG, $g=3$, FIFO | **49.947** | 2.410 | 0% | 41.9 | 235.5 | 286.4 | 0 | 253 |
| Group VCG, $g=3$, free order | 49.947 | 2.410 | 0% | 41.9 | 235.5 | 286.4 | 0 | 532 |
| Group VCG, $g=4$, FIFO | 49.947 | 2.410 | 0% | 41.9 | 235.5 | 286.4 | 0 | 425 |
| Group VCG, $g=4$, free order | 49.947 | 2.410 | 0% | 41.9 | 235.5 | 286.4 | 0 | 1,583 |
| Group VCG, $g=3$, FIFO, $\bar\omega=1$ | 49.946 | 2.411 | 0.08% | 39.5 | 140.5 | 265.9 | 2 | 215 |
| Group VCG, $g=3$, free, $\bar\omega=0.01$ | 49.947 | 2.410 | 0.78% | 41.8 | 233.8 | 285.8 | 1 | 582 |
| Group VCG, $g=3$, free, $\bar\omega=0.1$ | 49.946 | 2.411 | 0.42% | 40.3 | 164.4 | 270.9 | 0 | 480 |
| Group VCG, $g=3$, free, $\bar\omega=1$ | 49.946 | 2.411 | 0.08% | 39.5 | 140.5 | 265.9 | 2 | 401 |
| Group VCG, $g=3$, free, $\bar\omega=8$ | 49.946 | 2.411 | 0.07% | 39.5 | **140.5** | **265.6** | 2 | 401 |

**The module reproduces the existing mechanism.** FIFO group VCG produced the same schedule digest as `exact-fifo` (`completion.joint`) for groups of three and four in both streams. Its group-of-three rows match the archived [grouped results](../results/five_platform_grouped/mechanisms.csv), including the bills.

**Entry order adds little.** Free order raised value less tariff by 0.086 credits/job in A with groups of three and by 0.073 with groups of four. It changed nothing in B. It reordered 30 machine lists in 2,024 groups of three in A and 35 in 1,616 groups of four, against 0 and 1 in B. Going from groups of three to four added 0.272 in A and nothing in B. Free order did lower the VCG premium over the posted bill in A, from 0.034 to 0.022 credits/job with groups of three and from 0.051 to 0.027 with groups of four. Rivals can be reordered rather than displaced when a winner is removed.

**The floor never bound without a delay price.** There were no negative externalities in any arm with $\bar\omega=0$, under native EASY, with FIFO or free order. With a delay price the floor bound for one or two winners per stream, so only once the objective counted queued work, which the mechanism cannot reorder.

**Pricing delay to queued work is the one lever that moved outcomes.** In B, $\bar\omega=1$ cut p95 turnaround from 235.5 to 140.5 minutes, mean turnaround from 41.9 to 39.5 and mean local wait from 286.4 to 265.9. Realized value less tariff fell by 0.001 credits/job. FIFO and free order gave the same result at $\bar\omega=1$, so the gain comes from the delay price, not from entry order. The effect saturates by $\bar\omega=1$: one credit per node-hour is already large next to a job's value, since one newcomer that delays a 100-node queued job by an hour is charged 100 credits. In A the same price moved local wait by half a minute. The queued work it protects includes earlier enrolled winners, whose value is outside the current group's objective. Gross value moved by less than 0.001 credits/job, so on net the jobs whose turnaround fell were ones whose value, under the current patience draw, barely depends on it.

**Clearing time fits the budget.** The worst p95 was 1.6 s per 30-second tick, for free order with groups of four. Free order doubles the forecasts per group with groups of three (26–29 to 54–59) and quadruples them with groups of four (52–56 to 209–228). The delay price adds 2–7% for the baseline forecasts. The posted versions of the group VCG arms also compute pivots, so their clearing times match.

**The earliest-finish dispatcher still wins on time and, in A, on value.** It had the shortest turnaround in both streams and 11.0 credits/job more value less tariff in A, at half the bill. Group VCG leads by 3.85 in B and lowers local wait in A by 33 minutes. Forecast error does not explain the A gap. Forecasts use requested limits for running jobs and actual runtimes for waiting jobs and the group itself, so they mostly err late: in A, 26.1% of enrolled jobs finished earlier than forecast and 0.1% later, and realized value exceeded forecast value by 1.1 credits/job. The leading suspect is the effect of each group's placement on later arrivals, which no arm here prices. The [delay-price test](2026-12-24_delay_price.md) prices it. This matches the replay note's ungrouped results, where the bid-blind rule also led in A and trailed in B. The A lead depends on the value model: with speed-normalized rates, that note's bid-aware greedy rule led instead, 82.64 to 81.15.

Reproduce from the repository root:

```sh
PYTHONPATH=install/lib/python:experimental python -B -m federated_market_new.studies.five_platform_replay \
    --orders --workers 7 --out experimental/federated_market_new/results/five_platform_order
PYTHONPATH=install/lib/python:experimental python -B -m federated_market_new.studies.entry_order_search \
    --seed 3 --trials 5000 --group-size 3 --max-queued 3
```

The replay takes about 7 minutes on 7 workers. The search seeds and sizes for each row of the search table are in that table.

## Questions for the team

1. Should delay to local jobs and already-queued work count in the objective, and at what $\bar\omega$? This decides whether winners pay for the local wait they cause. Today the reference auction adds 78.6 minutes of mean local wait relative to the dispatcher.
2. Which value form should the paper use? The write-up's form decays with slowdown, $\tau/d^*$, which makes short jobs far more sensitive to queue wait. It matches the bounded slowdown that multi-cluster already reports. Absolute decay treats an hour of wait the same for every job.
3. Is $c_k$ the posted tariff, or a separate operating cost? Cost recovery is only meaningful against the latter.

## Reproduce the counterexample

From the repository root, with the DR_EVT Python binding on the path:

```sh
PYTHONPATH=install/lib/python python -B - <<'EOF'
import dr_evt
specs = {"X": (6, 100), "Y": (4, 100), "Z": (2, 4000)}
for policy in ("EASY", "CONSERVATIVE", "NONE"):
    for order in ("XYZ", "YZ", "ZY"):
        p = dr_evt.SimParams()
        p.infile = "experimental/federated_market_new/queues/empty_trace.csv"
        p.total_nodes, p.trace_format, p.timestamp_format = 6, "simple", "epoch"
        p.run_time_mode = dr_evt.RunTimeMode.ACTUAL
        p.backfill_policy = getattr(dr_evt.BackfillPolicy, policy)
        p.priority_policy = dr_evt.PriorityPolicy.FCFS
        sim = dr_evt.Simulation(p)
        req = lambda n, d: dr_evt.JobAppendRequest(0, n, "1", d, d)
        sim.append_jobs([req(3, 1000), req(1, 5000)])
        sim.advance_to(0)
        ids = sim.append_jobs([req(*specs[n]) for n in order])
        sim.advance_to(0)
        sim.advance_to(100000)
        starts = {n: (int(s.start_time), int(s.end_time))
                  for n, s in zip(order, sim.get_job_statuses(ids))}
        print(policy, order, starts)
EOF
```
