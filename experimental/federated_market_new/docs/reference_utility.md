# How much does knowing patience help under the reference auction?

## Results on the three recorded days

Giving the federation each user's exact patience reduced mean enrolled turnaround by **193.2 minutes** against the population-only control. It raised realized completion value by **0.620 credits per job** and the stage-pivot bill by **0.690**, leaving a pooled utility difference of **−0.070 credits per job**. The per-draw utility differences ranged from −4.984 to +3.257, with four positive draws out of eight. The averages below are per enrolled job, except for mean local wait. [Arm results by draw](../results/reference_utility/arms.csv)

| Patience available | Gross value | Posted utility | Stage-VCG bill | Stage-VCG utility | Negative utility under stage VCG | Enrolled turnaround (min) | Local wait (min) |
|---|---:|---:|---:|---:|---:|---:|---:|
| Population distribution | 10.449 | 7.813 | 4.890 | 5.559 | 56.11% | 538.9 | 441.0 |
| One bit per user | 10.801 | 8.976 | 4.955 | **5.845** | 31.19% | 382.7 | 466.1 |
| Full individual patience | **11.069** | **9.538** | 5.580 | 5.489 | **8.62%** | **345.7** | 467.6 |

**How much did the extra precision buy?** One bit captured 81% of the enrolled-turnaround improvement from population-only to full information. Moving from one bit to full saved a further 37.0 minutes and added 0.268 credits of gross completion value. Bills rose by 0.625, so mean stage-VCG utility fell by 0.356 credits. Full information beat one bit on this utility measure in two of eight draws. With posted billing on those same placements, full information raised mean utility by 0.562 credits over one bit. [Paired effects](../results/reference_utility/paired.csv)

**Who gained from everyone revealing patience?** Comparing full with population-only under stage VCG, 26,647 of 41,784 job–draw pairs gained utility, 11,773 lost and 3,364 tied. Giving each of the 139 measured accounts equal weight produced **+1.185 credits** in mean per-job utility. The following decomposition is job-weighted. A positive bill change means the user paid more. [Paired effects by true half-life](../results/reference_utility/paired.csv)

| True half-life | Job–draw pairs | Change in gross value | Change in bill | Change in utility | Change in turnaround (min) |
|---|---:|---:|---:|---:|---:|
| 3 minutes | 11,901 | +0.038 | −4.283 | +4.321 | −110.2 |
| 10 minutes | 10,924 | +0.170 | −3.696 | +3.865 | −126.8 |
| 2 hours | 8,803 | +2.681 | −2.640 | +5.322 | −343.8 |
| Infinite | 10,156 | 0.000 | +14.123 | −14.123 | −231.3 |

**What did pricing alone change?** On the fully informed placements, the mean bill was 1.531 credits posted and 5.580 under the pivot. Of the 41,784 job–draw pairs, 22,432 paid more, 7,462 paid less and 11,890 tied. The pivot credited 5,927 jobs. At identical destinations and finish times, 6,769 moved from negative to nonnegative utility and 19 crossed in the other direction. Although mean utility fell by 4.049 credits, the share with negative utility fell from 24.77% to 8.62%. This is an incidence result with fixed reports. [Pooled and per-type payment comparisons](../results/reference_utility/paired.csv)

### When everybody shades or overbids

The pilot used two of the eight draws, giving 10,446 paired job outcomes per multiplier. Compare each row with the **100% row in this table**. All values and bills are mean credits per enrolled job. The user's completion value is evaluated at the original, unscaled valuation in every row. [Pilot arms](../results/reference_common_bids/arms.csv)

| Monetary report, all users | True gross value | Stage-VCG bill | Stage-VCG utility | Negative utility under stage VCG | Posted utility | Enrolled turnaround (min) |
|---|---:|---:|---:|---:|---:|---:|
| 75% of true value | 7.703 | 3.307 | 4.396 | 7.98% | 6.322 | 338.3 |
| 100% | 7.718 | 4.248 | 3.470 | 8.15% | 6.289 | 335.7 |
| 125% | 7.714 | 5.172 | 2.542 | 55.98% | 6.269 | 335.3 |

At 75%, 16.04% of jobs switched platforms relative to the truthful run. The pivot bill fell by 0.942 credits per job and gross value fell by 0.015. Mean utility rose by 0.926 credits, positive in both draws. At 125%, 11.09% switched, turnaround fell by 0.47 minutes and mean utility fell by 0.928 credits. Of the paired outcomes, 5,022 crossed into negative utility and 25 crossed out. Infinitely patient jobs gained 2.756 credits per job at 75% and lost 2.753 at 125%, entirely through the bill. This pilot measures the consequence if the whole population moves together. Determining whether any such profile is a strategic equilibrium would require evaluating a bidder's best response to that profile. [Per-draw and half-life effects](../results/reference_common_bids/paired.csv)

## Study design

The reference mechanism guarantees queue placement, uses posted tariffs in its matching weights, and charges the signed stage pivot. The primary outcome is mean realized utility per enrolled job under that bill. The experiments use the same clearing clock, compatible platforms, forecast algorithm and pivot formula. The first varies what the federation can learn about each user's patience. The second takes each resulting placement and varies only the bill. The third varies the monetary reports of the whole bidding population. [Locked mechanism](reference_auction.md) · [Study runner](../studies/reference_utility.py)

**Experiment 1.** Every job provides its true gross value $a_j$. The reference arm also receives the user's true decay rate. We compare it with two information controls.

| Information available at placement | Reported completion value used in each pass |
|---|---|
| Population distribution | Average the four possible values $a_j 2^{-T/h}$ with equal weight. |
| One bit per user | Learn which pair contains the user's half-life, either 3 or 10 minutes, or 120 minutes or infinity. Average the two possible completion values in that pair. |
| Full individual patience | Use the true half-life and score $a_j 2^{-T/h}$. |

The one-bit message is the truthful answer to “Does the job's value halve within ten minutes?” The class boundaries and within-class weights follow the four equally likely synthetic user types. The controls give the scorer an expected value curve conditional on the available information. Every comparison evaluates the finish using the individual user's true curve. The whole population in a replay uses the same disclosure policy, so differences include changes to the queues created by other jobs. Unilateral incentives require a different intervention. [Unilateral-report experiment](unilateral_reports.md)

**Experiment 2.** For each job and information policy, compare its signed stage-VCG bill with the compute tariff on its assigned platform. We hold reports fixed. With common physical outcomes, the difference in user utility equals the posted bill minus the pivot bill. We count gains, losses, credits from the centre, and crossings into and out of negative utility. Zero comparisons use a tolerance of $10^{-9}$ credits. We also average each account's own per-job utility and then weight accounts equally to reveal how the job-weighted result depends on submission volume. An account is the source platform and recorded user ID together, and accounts receive equal weight within each patience draw.

**Experiment 3.** In a two-draw pilot, all enrolled jobs, including warm-up arrivals, report a common fraction of their monetary value. Use 0.75, 1 or 1.25 times the true value, retaining each individual's true patience. Recompute every pass and local queue, then value the completed jobs using their original monetary values. A common multiplier changes the relative influence of tariffs in the allocation objective. This coordinated change measures sensitivity to the reporting population. It gives a different counterfactual from changing a single job's bid while fixing every rival. Seeds 0 and 1 are the draws used in the earlier unilateral study. [Common-bid results](../results/reference_common_bids/arms.csv) · [Paired jobs](../results/reference_common_bids/paired.csv)

## Workload and pairing

September 5, 2026 warms the Corona, Tioga and Tuolumne queues. September 6–8 supplies 5,223 enrolled jobs and 2,476 local attempts. The platforms expose 60, 16 and 576 nodes and run native FCFS/EASY. Local attempts keep their recorded destinations. Eight seeded per-user half-life draws reuse this one stream. Counts pooled over draws refer to 41,784 enrolled job–draw pairs and 19,808 local attempt–draw pairs. The routing rule sees modeled platform durations, queue state, disclosed values and the specified patience information. Alternative-platform durations, values and patience are modeled. [Replay inputs](../replay/recorded.py) · [Native forecasts](../queues/snapshot.py)

The population arm needs one native schedule because its scoring curve is independent of the draw. Both informed arms run separately for each of eight draws. Each of the 17 pivot-priced schedules also yields the posted charge directly from the assigned site. Three independent posted-bill reruns, one per information policy, check every measured destination, admission, start, finish, posted charge and local wait against the paired schedule. The common-bid pilot adds six pivot schedules plus three independently billed controls. The runner records per-draw and pooled arms, paired effects and effects by half-life without exporting trace identifiers. [Arm results](../results/reference_utility/arms.csv) · [Paired results](../results/reference_utility/paired.csv)

All six independent billing controls matched. The two posted information controls reproduced their archived completion counts, utilities, tariff receipts, negative-utility counts and timing by draw and pooled. The fully informed pivot arm reproduced the archived receipts, utility and negative-utility count. The pilot's 100% rows also matched the same two draws of the main study under both bills. [Archived posted controls](../results/guaranteed/runs.csv) · [Archived pivot controls](../results/stage_vcg/timing.csv)

## Reproduction

With the [package environment and recorded traces](../README.md#setup) available, run the following from the repository root.

```sh
PYTHONPATH=install/lib/python:experimental OPENBLAS_NUM_THREADS=1 python -B \
  -m federated_market_new.studies.reference_utility --seeds 8 --workers 4 \
  --out experimental/federated_market_new/results/reference_utility

PYTHONPATH=install/lib/python:experimental OPENBLAS_NUM_THREADS=1 python -B \
  -m federated_market_new.studies.reference_utility --common-bids --seeds 2 --workers 2 \
  --out experimental/federated_market_new/results/reference_common_bids
```
