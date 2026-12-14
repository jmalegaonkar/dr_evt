# When do bids improve placement into busy platform queues?

All eight jobs enter a platform queue at the same 30-second clearing. Every platform has zero idle nodes, a running job and local work already waiting. Each receiving scheduler runs its own FCFS/EASY policy. A bid can change the receiving queue and thereby the predicted completion time. Every job receives a placement regardless of its bid.

## A clearing with two busy queues

At 09:00, eight separate one-node jobs arrive. Each needs 30 minutes of execution. Both A and B have eight nodes, all occupied until 09:05. The difference between the sites is the work already waiting.

| Time | Queue A in the four-earlier-finishes scenario | Queue B |
|---|---|---|
| 09:00 | One four-node, five-minute local job and one four-node, 35-minute local job are waiting. | One eight-node, 35-minute local job is waiting. |
| 09:05 | The scheduler starts both local jobs. | The scheduler starts its eight-node local job. |
| 09:10 | The shorter local job finishes. Four of the new jobs can start here. | The local job continues running. |
| 09:40 | Those four can finish. The longer local job finishes too. | The local job finishes. |
| 10:10 | Remaining jobs submitted to A can have finished. | Jobs submitted to B can have finished. |

For example, sending all eight to A is a legal route. The first four in native FIFO order finish at 09:40 and the other four at 10:10. Sending some jobs to B lets the federation change *which* four finish at 09:40, even though jobs enter each platform in their original order. No new job starts at the clearing. The experiment also uses one and eight early completions by changing the width of the shorter local job already waiting on A. [Native workload and route forecasts](../replay/early_finishes.py)

## What the three rules can learn

Each rule receives the same native forecasts for every assignment of the batch. With eight jobs and two queues there are 256 legal routes, including sending all jobs to the same queue. In each of the three queue states these forecasts produce two possible finish times per job, 40 or 70 minutes from arrival. Any subset of the forecast number of earlier finishers is achievable. Ties between routes with identical per-job finishes favor A in input order. DR_EVT independently executes the selected route for every such subset, 79 distinct combinations across the three states. Cached physical outcomes can then be reused when different reports produce the same routes. The two sites charge the same one-credit tariff.

The user values the 30-minute difference at $v_j=V_j(40)-V_j(70)$, where $V_j(T)=a_j 2^{-T/h_j}$ and times are in minutes. This study uses a common instantaneous value across eligible sites. The outcome measure is true value at native completion. User utility subtracts the actual bill.

| Rule | Report, routing and payment |
|---|---|
| Free urgency declaration | Users can flag that an earlier finish matters. Give flagged jobs first choice of attainable earlier finishes, breaking ties by FIFO, then assign any remaining earlier finishes by FIFO. Everyone pays the base tariff. |
| Posted expedited premium | Offer the same priority with a published price. Charge an opt-in job the premium only when it obtains an earlier finish under scarcity. Ordinary jobs can receive a free earlier finish when enough remain. Select the premium that maximizes true completion value on separate training windows for each public queue state and demand family. |
| Queue-placement auction | Users bid their value for the predicted improvement. Choose a route that maximizes total reported completion value and charge the base tariff plus the displaced value of other bidders. In these two-time windows, this gives the earlier finishes to the highest incremental bids. Each such job pays the highest losing bid as its premium. When everyone can finish early the premium is zero. |

Writing $x_j$ for job $j$'s destination and $\hat T_j(x)$ for its native forecast when the whole route $x$ is submitted, the allocation objective is

$$
x^*\in\arg\max_{x\in\{A,B\}^8}\sum_j\bigl[\hat V_j(\hat T_j(x))-C_{j,x_j}\bigr].
$$

Here every $C_{j,x_j}$ is one credit. With two forecast finish times, each bidder can express everything relevant to that choice as its incremental value $v_j$. Sorting those bids and retrieving a route that realizes their selected finishes is an exact solution in the tested states.

The auction's uniform price follows from these particular queue forecasts. Removing one early finisher lets the highest remaining losing bidder obtain the earlier finish. A regression test compares that calculation with the package's exhaustive joint queue-placement solver and its leave-one-job-out bills. Forecasts for heterogeneous jobs, unknown future arrivals or several possible fallback times can yield different displacements. The recorded reference mechanism separately prices each one-admission-per-site matching pass. [Pricing rules](../early_access.py) · [Exact route comparison](../tests/test_queue_competition.py) · [Recorded reference mechanism](reference_auction.md)

## Held-out results

Each cell contains 512 paired test windows across 16 independent workload seeds. The table gives the auction's gain over the **tuned posted premium with strategic responses**, in true completion credits per enrolled job. Brackets are pointwise 95% Student intervals over the 16 paired seed means. Public queue states were identical across the four private demand families.

| Private value for finishing 30 minutes sooner | One of eight finishes early | Four of eight finish early | All eight finish early |
|---|---:|---:|---:|
| Everyone values the saving at 6 credits | 0 | 0 | 0 |
| Four value it at 2 credits and four at 10 in every window | 0 | 0 | 0 |
| The groups shift between 2 and 10, or 12 and 20, with equal probability per window | +0.266 [0.221, 0.310] | **+1.027 [0.923, 1.132]** | 0 |
| Individually drawn values and patience | +0.134 [0.118, 0.150] | +0.125 [0.101, 0.149] | 0 |

In the stable groups, a 2.01-credit premium separated the two types. In the shifting groups the trained price was 12.01 credits. In low-demand windows both groups declined, so FIFO decided the earlier finishes. In high-demand windows only the 20-credit group opted in. The auction ranked the contenders in both kinds of window. It had its largest advantage when four early completions were available and the high- and low-value groups each contained four jobs. [Trained prices](../results/queue_competition/prices.csv) · [Paired effects](../results/queue_competition/paired.csv)

Here is the four-earlier-finish, shifting-demand case in absolute terms. Values and bills are mean credits per enrolled job.

| Mechanism and reports | True completion value | Bill | User utility | Turnaround (min) |
|---|---:|---:|---:|---:|
| Free declaration, everyone claims urgency | 16.105 | 1.000 | 15.105 | 55 |
| Posted premium, after unilateral responses | 17.033 | 3.269 | 13.764 | 55 |
| Auction, truthful incremental bids | 18.061 | 4.354 | 13.707 | 55 |

The auction recovered more completion value and collected more credits. In this case enrolled users kept slightly more mean utility under the posted premium. All three policies served every job and delivered the same mean turnaround because native capacity fixed the number of 40- and 70-minute finishes. The distinction is whose job finished earlier. [All arms and per-seed measures](../results/queue_competition/arms.csv)

## What changes if a user moves their report?

The candid free-flag control asks whether the time saving is worth at least the trained premium, with no charge for saying yes. In the four-earlier-finish, shifting-demand case, **45.1%** of jobs could gain by changing just their own candid flag. Every profitable change delayed another enrolled job by 30 minutes. If everyone claims urgency instead, this free rule reduces to FIFO and no user can improve by withdrawing their flag. This is one weak equilibrium.

Posted users initially opt in if the saving covers the premium. We then permit each to change their report against fixed rivals when that strictly increases true utility, repeatedly in FIFO order until stable. In the same case, 4.6% could initially gain. They could withdraw, obtain the same finish and save the fee. The selected stable outcome retained the candid allocation. For all test windows we checked both declarations of every posted user at the final profile. These are complete-information best responses under a stated update order.

For the auction we tested withdrawing to zero and bidding above every rival, separately for every user against truthful rivals. These cover every attainable unilateral utility in this two-time model because a user's own bid affects its rank and the winning premium is fixed by rivals. No user could profit from either change. In each native run a small local probe arrived at each site one second after clearing. The two probes waited an average of 39 minutes 59 seconds under every rule, 15 minutes longer than with local work alone. Earlier completion for a different enrolled user changed the identity of the job being delayed. [Unilateral gains and peer delays](../results/queue_competition/arms.csv)

## Design and interpretation

The first three demand families use a common 30-minute half-life. Their instantaneous monetary values are chosen to yield the listed private gains between 40 and 70 minutes. In the fourth family, instantaneous values are uniform from 8 to 80 credits, with independent equally likely half-lives of 3 minutes, 10 minutes, 2 hours or infinity. Each draw shuffles types independently of queue order. The posted rule knows the family and public queue state. The high- or low-demand realization in an individual shifting window is private.

Each family and state uses 256 training windows (eight seeds) and 512 held-out windows (16 other seeded streams). Price selection considers every cent threshold that changes a training decision and picks the lowest price attaining maximum aggregate true value. The main study covers 6,144 held-out scenario windows or 49,152 enrolled job–window observations per policy, with paired private draws across the three queue states. The native timing checks, monotone price in a single clearing, equal job widths and two alternative completion times make this a controlled mechanism test. Real arrivals, private information and forecasting errors determine how often a centre could realize this gain. [Study runner](../studies/queue_competition.py)

## What the recorded queues looked like at handoff

The recorded check instruments the existing repeated-matching reference on the Corona, Tioga and Tuolumne replay. It captures the chosen platform's available nodes and number of already-waiting jobs immediately before the winning pass commits. At that same instant it asks each other compatible platform whether its scheduler forecasts an immediate start for the target alone. The realized native wait is the job's eventual start minus the time the federation handed it off. Alternative forecasts are per-job counterfactuals and can overlap if several jobs want the same alternative. [Instrumented replay](../studies/queue_at_admission.py)

Across 41,784 job–draw observations, **58.0%** entered a platform with zero free nodes and **64.8%** started after admission. The latter share ranged from 54.7% to 71.7% across the eight draws. At **32.2% of all admissions**, the job waited on its selected platform while another compatible site forecast it could start that job immediately. That observation establishes that the reference placement sometimes passes up an immediate start. Prices, speeds, private values and competition can all affect the route. [Counts and means by draw](../results/queue_competition/recorded.csv)

| Selected platform just before admission | Job–draw observations | Actually started later | Had existing waiters | Mean wait after admission (min) |
|---|---:|---:|---:|---:|
| Zero free nodes | 24,248 | 24,248 | 24,003 | 394.3 |
| Some nodes free, fewer than job width | 636 | 636 | 570 | 270.9 |
| At least the job's width free | 16,900 | 2,202 | 6,452 | 49.4 |
| All | 41,784 | 27,086 | 31,025 | 252.9 |

September 5 warms the queues. September 6–8 supplies 5,223 enrolled jobs and 2,476 local attempts. Eight per-user patience draws share those recorded arrivals. The replay checks each draw's destination counts, mean enrolled turnaround and total tariff against the archived reference. This measures the prevalence of waiting under the reference policy. The three-way comparison of urgency declarations, posted premiums and queue-level competitive pricing above uses the controlled synthetic windows.

## Reproduction

Run from the repository root with the native binding available. The controlled study supplies all its own inputs. The recorded check uses the package's three local trace files. [Environment and trace setup](../README.md#setup)

```sh
PYTHONPATH=install/lib/python:experimental OPENBLAS_NUM_THREADS=1 python -B \
  -m federated_market_new.studies.queue_competition \
  --out experimental/federated_market_new/results/queue_competition

PYTHONPATH=install/lib/python:experimental OPENBLAS_NUM_THREADS=1 python -B \
  -m federated_market_new.studies.queue_at_admission --seeds 8 --workers 3 \
  --out experimental/federated_market_new/results/queue_competition/recorded.csv
```
