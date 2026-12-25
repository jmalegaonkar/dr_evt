# Pricing the delay a placement causes

**December 24, 2026.** In dispatch, a job joins the back of a native queue. The jobs it delays are mostly ones that arrive later, not the others in its 30-second window, so [window VCG](2026-12-23_full_model_vcg.md) has almost nothing to price. This note tests an alternative. Each job reports one number, its urgency, and pays for the delay its placement is expected to cause everyone else.

**Status.** The tests of the closed-form price below are complete. A simulated price has replaced it, and its tests are still running ([first results](#a-simulated-price)).

**Correction, December 24.** Stream E was first built with a Dane date that has no jobs, which left Dane idle. It now uses 2026-12-12, and the loader rejects a machine without arrivals. Every stream E figure here is from the corrected stream. No conclusion changed.

**Result.** Before the runs we set one bar: bids earn their place only if the dispatcher that uses them consistently beats the same dispatcher using one average urgency for every job. They did not. Across six streams the bids changed total cost by −0.5% (95% interval −1.4% to +0.4%).

- **What held everywhere.** Weighing compute cost against average urgency, with no bids, beat earliest finish on total cost in all six streams, by 5–37%. Earliest finish still gave the shortest mean turnaround.
- **What helped in one stream.** The delay price cut total cost by 10% in the most loaded stream, A. Elsewhere it changed cost by −1.9% to +1.3%.
- **What was wrong.** The formula for delay to later arrivals matched the delay actually caused only in stream A. It charges nothing when no job is waiting, and in stream B jobs that paid nothing caused 95% of the delay. The test therefore rejects this formula, not delay pricing in general.

## Mechanism

**Bid.** Job $j$ on $n_j$ nodes reports urgency $u_j$, in credits per node-hour of delay. An hour of delay costs it $u_jn_j$. Every job is placed somewhere, so its base value is the same for every destination and drops out. Linearizing the write-up's value $a_jn_jd^*_j\exp(-\lambda_j(\tau_j/d^*_j-1))$ gives the same form, $\lambda_ja_jn_j$ per hour. Scaling delay cost with node count is our assumption and still needs the team's agreement.

**Bill.** A job placed on machine $k$ pays three parts:

1. The compute cost $c_kn_jd_{jk}$ at the posted tariff.
2. $\bar u$ × the node-hours of delay forecast for jobs already waiting on $k$.
3. $\bar u$ × an estimate of the node-hours of delay to later arrivals:

$$
\frac{n_jd_{jk}}{N_k}\times r_k\times \min(B_k,\,12\text{ h}).
$$

$\bar u$ is the published mean urgency, $N_k$ the machine's nodes and $r_k$ the nodes admitted per hour over the last two hours. $B_k$ is the time until the last waiting job is forecast to start, counting the new job. The idea is that $n_jd_{jk}$ node-hours of extra work push back everyone who arrives before the backlog clears by about $n_jd_{jk}/N_k$ hours. When nobody waits, $B_k=0$ and part 3 is zero.

**Choice.** Jobs clear one at a time in arrival order. Each goes where its bill plus its own delay cost is lowest.

**What this guarantees.** The bill on each machine does not depend on the job's own report, so no misreport beats the truth on the forecast, within that clearing. No bill falls below compute cost, even under EASY. It needs no search over plans. It is a posted price, though, not an auction: jobs cleared one at a time never compete with each other. Clearing groups of three with VCG adds that competition.

**Worked example.** A job needs 10 nodes, and an hour's delay to a node costs the average job $\bar u=0.10$ credits.

| | Machine A | Machine B |
|---|---|---|
| Nodes | 100 | 100 |
| Backlog | 3 h | none |
| Arrivals | 20 nodes/h | — |
| Runtime | 2 h | 7 h |
| Finish | 5 h | 7 h |
| Compute cost | 3.8 | 3.6 |
| Delay to later jobs | 20/100 h × 20 nodes/h × 3 h = 12 node-hours | 0 |
| Bill | 3.8 + 1.2 = **5.0** | **3.6** |

A finishes two hours sooner for 1.4 credits more, so the job picks A only if an hour is worth more than 0.70 credits to it. [`test_delay_price.py`](../tests/test_delay_price.py) checks this example.

## Setup

**Dispatchers.** All share arrivals, 30-second windows, native queues, forecasts and compute costs.

| Name | Weighs compute cost and turnaround at | Pays for delay caused | Group |
|---|---|---|---:|
| `fastest` | earliest finish only | no | 1 |
| `average-free` | average urgency | no | 1 |
| `average-priced` | average urgency | yes | 1 |
| `bids-free` | each job's urgency | no | 1 |
| `bids-priced` | each job's urgency | yes | 1 |
| `bids-priced-vcg` | each job's urgency | yes | 3, any entry order |

**Urgencies.** We have no measured urgencies, so these are synthetic. They are lognormal, and half the variance of the log is shared by all of an account's jobs. "Spread" is the standard deviation of log urgency. Each draw is rescaled so the stream's node-weighted mean is exactly $\bar u=0.70$, about what an hour of compute costs on the two large machines (0.76 on Tuolumne, 0.64 on Dane). The bid-blind dispatchers therefore always use the right average, which makes the test conservative toward bids. We ran spreads 0, 0.5, 1 and 1.5, with ten draws each above zero. Results below use spread 1 unless stated.

**Streams.** A and B are from the [replay note](2026-12-16_five_platform_replay.md). C to F are new daytime streams from other trace dates, picked for coverage before any result was seen. Load is offered node-hours over capacity.

| Stream | Measured enrolled jobs | Enrolled load | Local load |
|---|---:|---:|---:|
| A | 3,526 | 0.69 | 0.61 |
| B | 6,146 | 0.33 | 0.90 |
| C | 1,534 | 0.17 | 0.26 |
| D | 2,578 | 0.56 | 0.37 |
| E | 2,369 | 0.57 | 0.46 |
| F | 9,524 | 0.23 | 0.11 |

**Measure.** Total cost per measured enrolled job is compute cost, plus each enrolled job's turnaround × nodes × its own urgency, plus local jobs' wait × nodes × $\bar u$. The new dispatchers minimize a forecast version of this and `fastest` does not, so some gain over `fastest` is expected. The comparison that decides the question, `bids-priced` against `average-priced`, has no such tilt.

## Results

Change in total cost, spread 1. The interval is a t interval over the six stream means, so it speaks to other streams, not other draws. [All comparisons](../results/delay_price/comparisons.csv)

| Comparison | A | B | C | D | E | F | Mean [95%] |
|---|---:|---:|---:|---:|---:|---:|---|
| **`bids-priced` vs `average-priced`** | −2.1% | 0.0% | 0.0% | +0.1% | −0.6% | −0.1% | **−0.5% [−1.4, +0.4]** |
| Draws won | 9/10 | 3/10 | 4/10 | 5/10 | 10/10 | 10/10 | |
| `average-free` vs `fastest` | −5.0% | −25.2% | −37.1% | −24.4% | −14.0% | −28.5% | −22.4% [−34.2, −10.5] |
| `average-priced` vs `average-free` | −10.2% | −1.3% | +1.3% | −1.9% | −0.2% | 0.0% | −2.1% [−6.4, +2.3] |
| `bids-free` vs `average-free` | −1.1% | +2.7% | −0.4% | +0.7% | +3.4% | −0.1% | +0.9% [−1.0, +2.8] |
| `bids-priced` vs `bids-free` | −11.1% | −3.9% | +1.7% | −2.5% | −4.1% | 0.0% | −3.3% [−8.0, +1.3] |
| `bids-priced-vcg` vs `bids-priced` | −0.5% | 0.0% | −0.1% | +0.2% | −0.1% | 0.0% | −0.1% [−0.3, +0.2] |

- **Bids do not clear the bar.** They win consistently in A, E and F, but the gain in F is 0.1%, and B, C and D show none. More spread helps in some streams and hurts in others: at spread 1.5 the changes run from −5.0% (A) to +2.5% (C), with mean −0.8% [−3.6, +2.0].
- **Bids without a delay price can do harm.** They raised total cost in B, D and E. An urgent job takes a fast machine without paying for the wait it causes.
- **Group VCG adds nothing measurable** over clearing one job at a time.

Means over the ten draws. Cost is in credits per enrolled job, times are in minutes. [All rows](../results/delay_price/runs.csv)

| Stream | Dispatcher | Total cost | Compute | Enrolled delay | Local delay | Mean turnaround | p95 turnaround | Local wait |
|---|---|---:|---:|---:|---:|---:|---:|---:|
| A | `fastest` | 4.967 | 2.115 | 2.113 | 0.740 | **97.1** | **418.6** | 102.4 |
| A | `average-free` | 4.719 | 1.676 | 2.247 | 0.796 | 109.9 | 566.5 | 80.2 |
| A | `average-priced` | 4.239 | 1.667 | 2.000 | 0.572 | 102.9 | 464.6 | 47.2 |
| A | `bids-priced` | **4.146** | 1.738 | 1.860 | 0.549 | 102.7 | 481.4 | **44.9** |
| B | `fastest` | 2.721 | 1.161 | 0.736 | 0.825 | **29.1** | **77.7** | 267.5 |
| B | `average-free` | 2.039 | 0.611 | 0.761 | 0.667 | 30.8 | 88.3 | 257.0 |
| B | `average-priced` | **2.012** | 0.665 | 0.784 | 0.564 | 31.5 | 88.5 | **240.9** |
| B | `bids-priced` | **2.012** | 0.671 | 0.771 | 0.570 | 31.5 | 88.4 | 241.5 |
| C | `fastest` | 2.670 | 1.238 | 0.771 | 0.661 | **40.3** | 222.7 | 107.3 |
| C | `average-free` | **1.685** | 0.898 | 0.772 | 0.015 | 40.9 | 222.7 | **4.3** |
| C | `average-priced` | 1.706 | 0.907 | 0.785 | 0.015 | 41.0 | 222.7 | 4.3 |
| C | `bids-priced` | 1.706 | 0.907 | 0.784 | 0.015 | 41.0 | 222.7 | 4.4 |
| D | `fastest` | 5.985 | 2.198 | 1.710 | 2.077 | **107.9** | 927.0 | 358.4 |
| D | `average-free` | 4.531 | 1.636 | 1.786 | 1.109 | 114.7 | 923.6 | 49.7 |
| D | `average-priced` | **4.446** | 1.798 | 1.883 | 0.765 | 122.1 | **912.5** | **37.0** |
| D | `bids-priced` | 4.453 | 1.876 | 1.884 | 0.693 | 123.6 | 1,089.3 | 41.1 |
| E | `fastest` | 6.583 | 3.657 | 2.616 | 0.310 | **59.8** | **202.5** | 124.1 |
| E | `average-free` | 5.676 | 2.781 | 2.692 | 0.202 | 62.1 | 205.4 | 62.2 |
| E | `average-priced` | 5.666 | 2.854 | 2.664 | 0.148 | 60.7 | 217.6 | **58.8** |
| E | `bids-priced` | **5.627** | 2.856 | 2.623 | 0.148 | 61.4 | 221.4 | 58.9 |
| F | `fastest` | 0.687 | 0.432 | 0.252 | 0.003 | **10.6** | **18.0** | 0.9 |
| F | `average-free` | 0.496 | 0.232 | 0.262 | 0.002 | 11.1 | 18.4 | 0.2 |
| F | `average-priced` | 0.496 | 0.232 | 0.262 | 0.002 | 11.1 | 18.4 | 0.2 |
| F | `bids-priced` | **0.495** | 0.233 | 0.260 | 0.002 | 11.1 | 18.4 | 0.2 |

**Where the bid-blind gain comes from.** `average-free` spends less on compute than `fastest` in every stream. It also cuts mean local wait in every stream, most in C (107 to 4 minutes) and D (358 to 50). Enrolled turnaround rises by 0.5 to 13 minutes. The compute saving depends on the posted tariffs being real costs.

**The premium is large where the price works.** In A, jobs pay 1.9 credits on top of 1.7 of compute. In D the premium is 0.9 on 1.8 of compute, although the check below shows D is overcharged. It is 0.1 in E and under 0.01 in B, C and F.

**Checks.** The bid-aware and bid-blind dispatchers gave identical schedules at zero spread in every stream. No bill fell below compute cost. The cost floor bound once in all 576 runs. The p95 clearing time per window was at most 196 ms, or 314 ms with group VCG.

## Is the charge right?

For 400 sampled jobs per stream under `average-priced`, we removed each job, reran its machine's native queue with every other admission unchanged, and added up how much earlier the other jobs started. [Sampled jobs](../results/delay_price/check_average-priced.csv) · [Summary](../results/delay_price/charges.csv)

| Stream | Jobs charged | Charged (node-hours) | Caused (node-hours) | Charged ÷ caused [95%] | Caused by jobs charged nothing |
|---|---:|---:|---:|---|---:|
| A | 143 | 1,258 | 1,445 | 0.87 [0.65, 1.15] | 5% |
| B | 3 | 3 | 250 | 0.01 [0.00, 0.04] | 95% |
| C | 0 | 0 | 3 | 0 | 100% |
| D | 60 | 319 | 84 | 3.80 [1.81, 7.69] | 72% |
| E | 19 | 6 | 122 | 0.05 [0.02, 0.16] | 97% |
| F | 0 | 0 | 0 | — | — |

**The formula matches only in A.** It goes wrong in two ways:

- **It misses delay when nobody waits.** A long job that takes the last free nodes of a machine without a queue is charged nothing, yet it can delay every wide job that arrives before it finishes. This is nearly all the missing delay in B, C and E.
- **It overcharges in D.** The 60 charged jobs paid for 319 node-hours and caused 23. We have not traced why.

One job shows the first problem. In stream C with high urgency ($\bar u=2.8$, draws 1 and 3), a 2-node, 24-hour job chose Matrix, where this setup exposes 15 nodes, over a 44-hour run on Tuolumne. No job was waiting, so it paid nothing for delay. Rerunning Matrix's queue without it shows it caused 522 node-hours of delay to about 75 jobs, up to 10 hours each. At $\bar u$ that is about 1,460 credits. Its own gain from the move, in draw 1, was about 670. An accurate price would have kept it on Tuolumne. Mean local wait in those runs was 74 minutes, against 4 under `average-priced`.

Delay to jobs already waiting is almost nothing, at most 2.3 node-hours over a stream's 400 jobs, because EASY protects the job at the head of the queue. Charging for that part alone changed total cost by −0.1% [−0.5, +0.3].

The check keeps later placements fixed. In a live system the dispatcher would route some later jobs around the backlog, so "caused" can be too high.

## Does it hold under other assumptions?

The deciding comparison, `bids-priced` vs `average-priced`, at spread 1 with five draws:

| Change | A | B | C | D | E | F | Mean [95%] |
|---|---:|---:|---:|---:|---:|---:|---|
| Forecast waiting jobs from requested limits | −2.1% | 0.0% | 0.0% | −0.7% | −0.4% | −0.2% | −0.6% [−1.4, +0.3] |
| Mean urgency 0.175 | +0.6% | −0.2% | −0.7% | −0.3% | −0.1% | 0.0% | −0.1% [−0.6, +0.3] |
| Mean urgency 2.8 | −4.4% | +1.1% | +12.3% | +4.3% | −1.2% | −1.8% | +1.7% [−4.5, +8.0] |

The bar is not met in any of them. `average-free` beat `fastest` in every stream in every check, by 18–29% on average. The delay price itself is less stable: with forecasts from requested limits it raised total cost in D by 7.6%.

## Limits

- **Urgencies are synthetic.** The result says bids add little for lognormal urgencies at these spreads. It does not say how much real urgencies vary.
- **Forecasts have some hindsight.** Running jobs are forecast from requested limits, but waiting jobs and the job being placed use their actual runtimes. The first robustness row removes this for waiting jobs only.
- **Local delay is priced at $\bar u$,** the same as enrolled jobs.
- **Single jobs.** Truthfulness holds for one job on its forecast. An account with several jobs can gain by coordinating them.
- **Six streams.** Each is ten measured hours of one constructed day. B and F share six hours of the same Dane day.

## A simulated price

[`simulated_delay.py`](../simulated_delay.py) replaces part 3. For each candidate machine it runs the native queue twice on the same future arrivals, with and without the job, and charges the difference. That prices the last free nodes as well as a backlog, and it still does not depend on the job's report.

**The code is right given the true future.** With perfect knowledge of later arrivals and run times, it reproduced the caused delay exactly for all 240 jobs sampled from streams B to E.

**The forecast is the hard part.** We set a pass rule before any result: in every stream where the sampled jobs caused at least 50 node-hours, the charge must be between half and twice the delay caused, and jobs charged nothing must cause under 25% of it.

- *Repeating the last two hours of arrivals* failed. It assumes every burst lasts all day, and it charged 3 to 6 times too much in A, D and E.
- *Arrivals and run times from other days at the same machine* did much better but still fails in D. Charged over caused delay was 0.96 in A, 1.35 in B, 0.90 in E and **0.32 in D** (300 sampled jobs per stream; C and F had almost no delay). For about four hours of D, Tuolumne received nearly three times its capacity, more than on the other days.

So the price an operator could use does not pass. We therefore also test a best case, which forecasts from the same day's own arrivals. No operator has it, but it separates the two questions: if bids add little even with near-perfect prices, better forecasts will not rescue them.

**First results, best-case price, spread 1, ten draws.** Stream A and the operator's price are still running.

| Change in total cost | B | C | D | E | F |
|---|---:|---:|---:|---:|---:|
| Best-case price vs no delay price, average urgency | −4.4% | 0.0% | −22.5% | −1.2% | 0.0% |
| Bids vs average urgency, both with the best-case price | −1.3% | −0.2% | +1.0% | −0.7% | −0.1% |

## Reproduce

From the repository root, with the DR_EVT Python binding on the path. Without the LC traces, first write [synthetic ones](synthetic_data.md); the numbers will differ from those here. The main sweep is 576 replays and takes about 13 minutes on 7 workers.

```sh
export PYTHONPATH=install/lib/python:experimental OPENBLAS_NUM_THREADS=1
OUT=experimental/federated_market_new/results/delay_price
S=federated_market_new.studies
SIDE="average-free average-priced bids-free bids-priced"
python -B -m $S.delay_price_replay --out $OUT --arms fastest $SIDE bids-priced-vcg
python -B -m $S.delay_price_check --out $OUT --arm average-priced --prices full
python -B -m $S.delay_price_replay --out $OUT/queued_only --spreads 0 1 --seeds 3 \
    --arms average-free average-queued bids-free bids-queued
python -B -m $S.delay_price_replay --out $OUT/limit_forecast --spreads 1 --seeds 5 \
    --forecast limits --arms fastest $SIDE
python -B -m $S.delay_price_replay --out $OUT/urgency_low --spreads 1 --seeds 5 \
    --mean-urgency 0.175 --arms fastest $SIDE
python -B -m $S.delay_price_replay --out $OUT/urgency_high --spreads 1 --seeds 5 \
    --mean-urgency 2.8 --arms fastest $SIDE
python -B -m $S.delay_price_summary $OUT
```
