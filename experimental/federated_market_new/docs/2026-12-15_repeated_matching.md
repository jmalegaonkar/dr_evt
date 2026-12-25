# The federated bidding system and how a bid changes placement

**Research note · December 15, 2026**

The user submits one job, the rate they are willing to pay on each acceptable platform, and their patience. A compatible platform might run the job faster yet finish it later because of its queue. The federation combines the site-specific rates with the queue forecasts, chooses a destination and records a charge. The receiving scheduler decides when the job starts alongside local work. [Federation controller](../market.py) · [Platform queue interface](../queues/native.py)

```mermaid
flowchart LR
    U["User"] -->|"Job, bid rate per platform, patience"| F["Federation"]
    F -->|"Hypothetical admission"| A["Compatible platform A"]
    F -->|"Hypothetical admission"| B["Compatible platform B"]
    A -->|"Start forecast"| F
    B -->|"Start forecast"| F
    F -->|"Winning placement shown on A"| Q["A's native queue"]
    L["Local submissions to A"] --> Q
    Q --> S["A's scheduler starts the job"]
    F -->|"Destination and charge"| U
```

Queue forecasts tell the federation which placements can save time. Bids help it decide whose time to save when the local schedulers cannot give everyone the earlier finish.

**The 30-second window determines when the federation clears. Repeated matching determines how it places the jobs in that window.** The centre chooses what each matching maximizes and what the winners pay. In our reference auction, the monetary bid and patience report determine how much the user says a predicted completion is worth. A higher bid can change the destination. The bill depends on the pricing rule. [Reference contract](reference_auction.md)

## What happens at a clearing

1. **Take a window.** Every 30 seconds the federation takes up to 32 jobs from the front of its waiting pool. Each enrolled job has at least one compatible platform and authorizes placement. Hardware requirements, width and modeled execution durations are public. A local job enters its home queue directly.
2. **Ask each compatible platform.** For each job, ask when it would start if appended next to that platform's current queue. Add its execution duration to get the forecast completion time. A busy platform can accept work. Its scheduler controls the actual start, backfill and finish.
3. **Choose one matching.** Freeze the forecasts. Choose the feasible matching with the greatest sum of placement scores. Each job can enter one platform and each platform can take one job in this pass. Unmatched jobs have a score of zero for this pass. Guaranteed placement requires progress, so if every feasible score is negative the best single edge wins.
4. **Bill, submit and repeat.** Compute the bills on the frozen pass, submit the winners to their queues and refresh the forecasts. Repeat at the same timestamp until the selected jobs have destinations. A platform can take several jobs in the window. Jobs outside the prefix stay in the pool for a later tick. [Clearing loop](../market.py) · [Forecast and scoring](../completion.py) · [Matching solver](../matching.py)

## Where the bid enters

For each acceptable platform $k$, job $j$ reports a monetary rate $\hat b_{jk}$, for example 4 credits per node-hour on A and 6 on B. Width and hardware constraints determine where the job can run. Among those sites, the federation considers the ones for which the user supplied a rate. Raising the rate on A changes only A's reported value at a fixed queue snapshot.

Use the platform's accounting unit consistently. For the paper examples, $Q_{jk}=n_j H_{jk}$ is the number of requested node-hours on $k$, with $H_{jk}$ the platform-specific requested compute hours. At a site priced per core-hour, use allocated cores multiplied by its billable compute hours and quote both rates per core-hour. Time in the queue contributes to turnaround, never to the number of compute hours purchased.

To combine the rate and patience, our proposed scoring convention treats $\hat b_{jk}$ as the **undiscounted** willingness to pay per unit. Set $\widehat T_{jk}$ to forecast elapsed time from original submission through execution. For reported half-life $h_j$ and public tariff rate $r_k$,

$$
B_{jk}=\hat b_{jk}Q_{jk},
\qquad
\hat v_{jk}=B_{jk}\,2^{-\widehat T_{jk}/h_j},
\qquad C_{jk}=r_k Q_{jk}.
$$

Use the same time unit for $h_j$ and $\widehat T_{jk}$. Infinite half-life gives a discount factor of one. Even a fully patient job can prefer one site because its rate, billable quantity or tariff differs. If a user instead supplies a rate *after seeing a specific finish-time quote*, that rate already values that finish. Multiplying it by $Q_{jk}$ gives its total value at the quote, and applying patience again would count the delay twice.

| Centre's placement objective | Score on a compatible job–platform edge | How the bid matters |
|---|---|---|
| Gross completion value | $w_{jk}=\hat v_{jk}$ | A job competes on what it reports the predicted finish is worth. |
| Tariff-adjusted completion value | $w_{jk}=\hat v_{jk}-C_{jk}$ | An earlier finish on an expensive platform must justify the extra charge in the total matching. |
| Minimum predicted turnaround, as a possible policy | First fix the number served in the pass, then minimize their total predicted turnaround. Bids could break ties. | Under this choice a higher bid matters only for equally good time outcomes. |

The archived experiment compared the first two objectives under its original scalar bid model. In the per-platform model, realized utility on the selected site is the user's true value at actual turnaround less the bill $P_j$. A hard rate cap also constrains the total bill to at most $\hat b_{jk}Q_{jk}$. The historical rule forced placement even on negative-scoring edges. For a hard-cap contract, an unaffordable job needs an affordable alternative, deferral, or an option to decline. [Rate conversion in the static bidder](../bids.py) · [Tariff definition](../platforms.py) · [Archived completion model](../completion.py)

## A 09:00 example where bidding more changes the destination

Narrow needs one node and Wide needs two. They arrive at 09:00 and request and run for one hour on either platform. Both queues are busy. If admitted next, either job can finish at 10:20 on A or 11:40 on B. Both users have an 80-minute half-life, giving a discount of one-half on A and one-quarter on B. A charges three credits per node-hour and B charges one.

| Job | Bid rate on A | Bid rate on B | Gross value on A | Gross value on B | Posted charge on A | Posted charge on B |
|---|---:|---:|---:|---:|---:|---:|
| Narrow | 20 | 24 | 10 | 6 | 3 | 1 |
| Wide | 11 | 12 | 11 | 6 | 6 | 2 |

Bid rates are in credits per node-hour. The four value and charge columns are in total credits. For example, Wide on B has gross value $12\times 2\times 1\times\tfrac14=6$.

| Feasible matching serving both | Gross score | Tariff-adjusted score |
|---|---:|---:|
| Wide → A, Narrow → B | **17** | (11 − 6) + (6 − 1) = 10 |
| Narrow → A, Wide → B | 16 | **(10 − 3) + (6 − 2) = 11** |

At the original bids, spending A's node-hours on Wide buys five additional credits of reported completion value over B and costs four extra credits. Sending Narrow to A buys four credits and costs two extra. Wide has the higher gross value for A, but Narrow has the larger gain after charges.

Now let **Wide raise only its A rate** from 11 to 13.75 credits per node-hour. Its A value rises to 13.75 credits and its B value stays at 6. Wide → A, Narrow → B now scores **12.75** after tariffs, while the reverse still scores **11**. This one change of report moves Wide to A.

What does Wide pay on A? Under posted billing it pays **6 credits**. Under tariff-adjusted stage VCG, removing Wide lets Narrow move from B (score 5) to A (score 7). Wide pays its tariff plus those two credits of displacement, **8 credits**. This is how a user can bid more, change platforms and receive a bill different from its bid.

## Does VCG choose a different placement?

The per-machine rate comparison now includes a native two-job experiment with FIFO greedy, repeated matching and exact whole-window VCG under two enqueue-order policies. [December 16 comparison and truthfulness argument](2026-12-16_vcg_vs_greedy.md)

For a fixed pass, VCG has an allocation rule and a payment rule. Its allocation chooses a feasible matching $M^*\in\arg\max_M\sum_{(j,k)\in M}w_{jk}$. For gross VCG, the weights are the converted, patience-adjusted reported values. For the cost-adjusted variant, the operator treats the posted tariff as a public cost and deducts it once from each weight. A tariff used as an internal transfer makes this an operator objective. The reference pass already solves that maximization. For fixed reports, weights, feasible matchings and tie-breaking, posted and pivot billing yield the same placement.

For **posted billing**, charge $C_{jk}$ on the selected site. For **stage VCG**, let $W$ be the winning total and let $W_{-j}$ be the optimum after removing the winner and rematching all the others on all platforms using the same frozen scores. The others earned $W-w_{jk}$ with the winner present. The displacement is

$$
D_j=W_{-j}-(W-w_{jk}).
$$

Gross-score VCG charges $D_j$. Tariff-adjusted VCG charges $C_{jk}+D_j$. Guaranteed service can produce signed bills, including credits to a user. Later passes offer another chance at the same timestamp. In a recorded-stream sample, seven jobs obtained the same platform, start and finish at a lower bill by changing their report and winning later. The experiment measures this incentive directly. A pass-level pivot supplies no whole-window truthfulness guarantee. [Derivation and counterexample](stage_vcg.md) · [Unilateral deviations](unilateral_reports.md)

**Whole-window VCG** would optimize one complete feasible outcome $x$ for the entire window. For each candidate outcome, predict each job's finish with *all* assignments to its queue, including the permitted enqueue order. Maximize the sum of the resulting reported values (less public costs in the cost-adjusted version). Remove each winner in turn, reoptimize the whole window and compute its displacement bill. This can choose different destinations from repeated matching, which commits one pass before forecasting the next. An exact whole-window comparison must give the two methods the same right to order jobs entering each site. The recorded four-row comparison below used pass-level pivots. [Joint routing implementation](../completion.py) · [Queue-order comparison](2026-12-15_adversarial_review.md)

## What happened on the three-platform replay

Corona, Tioga and Tuolumne supplied 5,223 enrolled jobs and 2,476 local attempts on September 6–8 after a September 5 warm-up. Eight synthetic per-user patience draws reused that stream. This replay gave each job one modeled total base value in credits shared across machines. The simulator's static bid path already accepts machine-specific rates. The archived completion auction used the common base value, so these figures establish a baseline for the proposed rate-based version. Bills and realized user surplus are means in credits per enrolled job. [Replay inputs](../replay/recorded.py) · [Archived scoring path](../completion.py)

| Placement score | Billing | Mean bill | Mean user surplus | Mean turnaround (min) | Changed platform when individual patience was revealed |
|---|---|---:|---:|---:|---:|
| Tariff-adjusted | Posted | 1.531 | 9.538 | 345.7 | 51.80% |
| Tariff-adjusted | Stage VCG | 5.580 | 5.489 | 345.7 | 51.80% |
| Gross value | Posted | 3.456 | 7.018 | 837.1 | 52.08% |
| Gross value | Stage VCG | 4.716 | 5.759 | 837.1 | 52.08% |

The last column pairs the same job under individual patience and population-only patience, holding the placement score definition fixed. Within each objective, changing billing while holding reports fixed reproduced every destination, admission, start and finish. Changing the placement objective added 491.4 minutes to mean enrolled turnaround under gross scoring. Of that difference, 486.3 minutes accrued in the native queues. Meanwhile local jobs waited 45.0 minutes less on average under gross scoring. The site-to-site movements responsible for these differences are the first analysis in the paper plan. [Recorded timing table](../results/stage_vcg/timing.csv) · [Measurements and denominators](stage_vcg.md) · [HPDC paper plan](hpdc_2027_plan.md)
