# When does competition for queue placement matter?

We replayed the locked auction on Corona, Tioga and Tuolumne profiles while independently varying arrival bursts, local traffic, eligibility and the fraction of impatient accounts. The synthetic workloads let us hold the jobs themselves fixed while changing who competes in a 30-second clearing. The recorded-stream study provides a separate comparison with arrival patterns and local submissions observed at the centre. [Reference mechanism](reference_auction.md) · [Recorded-stream results](reference_utility.md)

## What a busy queue does to the price

In the exact-patience arm, every singleton paid the posted tariff. With a single bidder, removing its row leaves zero displaced value, so its stage-pivot bill is exactly its destination's tariff at any queue length. The queue can still change which destination wins. When eight jobs shared a clearing, 65.0% of enrolled jobs paid above tariff and 11.6% paid below it. The rest paid tariff, within a tolerance of $10^{-9}$ credits. Each pass offers one admission per compatible site, including sites with enough free nodes to start multiple jobs. A premium therefore measures competition under this admission rule. [Per-seed arms and billing counts](../results/synthetic_utility/arms.csv)

The table uses truthful monetary values and exact individual patience. Each row averages the same jobs across eight combinations of load, eligibility and population mix. Value, bill and utility are credits per enrolled job. Turnaround runs from submission through completion. Local wait measures submission to native start for the separate local cohort.

| Jobs per nonempty clearing | Gross value | Posted bill | Stage-VCG bill | Stage-VCG utility | Enrolled turnaround (min) | Local wait (min) |
|---|---:|---:|---:|---:|---:|---:|
| One | 2.506 | 0.374 | 0.374 | 2.131 | 23.39 | 14.17 |
| Eight | 2.533 | 0.483 | 1.134 | 1.399 | 22.07 | 14.32 |

Restricting eligibility drove queue waits and premiums in opposite directions. Among eight-job bursts with heavy local traffic and 75% impatient users, requiring half the jobs to use Tioga increased mean turnaround from **16.2 to 37.5 minutes** and mean local wait from **10.5 to 26.2 minutes**. The share paying above tariff fell from **58.9% to 42.4%**. This comparison holds work, account types, tariffs and native schedulers fixed. [Per-scenario results](../results/synthetic_utility/arms.csv)

## Does matching improve placement when jobs compete?

The FIFO control takes the same 30-second prefix, sends its first job to the platform with the highest forecast value less tariff, updates that queue, then repeats in submission order. Both rules see exact patience and public durations. Charging the posted tariff on both routes isolates the placement decision. The two rules produced identical measured destinations and timing in singleton clearings.

| Eight-job bursts, pooled | Gross value | Bill | User utility | Enrolled turnaround (min) | Local wait (min) |
|---|---:|---:|---:|---:|---:|
| FIFO placement, posted billing | 2.502 | 0.375 | 2.127 | 23.32 | 14.36 |
| Repeated matching, posted billing | 2.533 | 0.483 | 2.050 | 22.07 | 14.32 |
| Same matching, stage-VCG billing | 2.533 | 1.134 | 1.399 | 22.07 | 14.32 |

Matching changed the destination of **39.6%** of jobs relative to FIFO. It saved **3.78 minutes/job** when all jobs could run anywhere, and **added 1.27 minutes/job** when half required Tioga. Those directions held across both loads and both population mixes in the respective eligibility regimes. Across all burst cells, matching raised gross completion value by 0.031 credits/job and steered jobs to platforms costing an additional 0.108 in tariff. At posted billing its utility difference was **−0.077 [−0.085, −0.069] credits/job**. Switching the very same matched jobs to the stage pivot then raised their mean bill by another 0.651. These numbers separate the effect of the routing rule from the transfer it collects. [Per-seed runs](../results/synthetic_utility/arms.csv) · [Matched comparisons](../results/synthetic_utility/paired.csv)

## How much patience information did placement need?

The following are paired changes in mean realized utility under stage VCG, in credits per enrolled job. Brackets are pointwise 95% intervals over the 16 independent seeds. Each change applies the information policy to every job. The population-only scorer knows the correct mix for its scenario. The one-bit scorer learns whether each user has a short or long half-life.

| Patience disclosure | One job per clearing | Eight jobs per clearing |
|---|---:|---:|
| One bit minus population only | +0.064 [0.057, 0.072] | +0.287 [0.250, 0.323] |
| Exact minus one bit | +0.019 [0.014, 0.023] | +0.046 [0.036, 0.056] |

One bit captured 86% of the mean population-to-exact utility gain in the burst workloads. Exact reports then raised gross value by another 0.012 credits/job and reduced the bill by 0.034. On the recorded stream, exact reports raised gross value by 0.268 and raised the bill by 0.625 compared with one bit. That change in who paid how much reversed the utility ranking. The recorded study redraws patience on one submission stream. The synthetic intervals reflect draws from the generator described below. [Synthetic paired effects by cell and true half-life](../results/synthetic_utility/paired.csv) · [Recorded decomposition](reference_utility.md)

## If everyone shades or overbids

All jobs keep their true patience and report 75%, 100% or 125% of their instantaneous monetary value. Every replay evaluates the completed jobs on their original values. The delta columns compare with 100% in the same arrival regime. A positive bill delta means the user paid more.

| Jobs per clearing | Monetary report | Change in true gross value | Change in stage-VCG bill | Change in realized utility | Change in turnaround (min) |
|---|---:|---:|---:|---:|---:|
| One | 75% | −0.025 | −0.015 | −0.011 | +0.96 |
| One | 125% | +0.013 | +0.010 | +0.003 | −0.64 |
| Eight | 75% | −0.005 | −0.221 | +0.216 | +0.13 |
| Eight | 125% | −0.002 | +0.218 | −0.220 | +0.11 |

In bursts, the 75% report increased average utility in all eight scenario cells. The mean gain was 0.216 [0.207, 0.224] credits/job. For the users with infinite half-life, completion value stays constant (λ = 0). Their gain averaged **0.351 credits/job**, entirely from the lower bill, and 6.5% of their jobs changed platform. This subgroup average weights its job occurrences across the eight burst cells. In singletons, the same users always picked their cheapest eligible platform, their bills stayed fixed and the utility effect was zero. In both interventions rivals also changed their bids. A best-response test would change one user's report while every rival keeps its report. [Subgroup effects](../results/synthetic_utility/paired.csv) · [Earlier unilateral study](unilateral_reports.md)

## Workloads and controls

| Factor | Two settings |
|---|---|
| Enrolled arrivals | Eight per four-minute block. Spread puts one in each 30-second window. Burst puts all eight in a uniformly selected window of the block. Both keep the job order and each job's offset from its clearing tick. |
| Local work | Each platform gets one local submission per block at a seeded offset, using half its nodes for 60 or 210 seconds. These offer 12.5% or 43.75% of site node-time before enrolled work. A local job can queue. |
| Eligibility | All jobs can run anywhere, or exactly four per block need a synthetic software license available only on Tioga. The license leaves CPU work, speeds and tariffs unchanged. |
| Patience | Either 25% or 75% of 32 accounts have short half-lives. Within each class, the two half-lives occur equally often. Short users draw 3 or 10 minutes, long users draw 2 hours or infinity. The seed assigns types to accounts. |

Platforms expose 24 Corona nodes, 16 Tioga nodes and 48 Tuolumne nodes. They use their packaged CPU speeds, tariffs and native FCFS/EASY schedulers. Enrolled widths are uniform over 1, 2, 4 and 8 nodes. Reference CPU durations are uniform over 3, 6, 10 and 15 minutes. The instantaneous-completion value is a uniform draw between 6 and 10 credits per reference node-hour times job work, common across eligible sites. The forecaster knows the durations of admitted jobs. Future local arrivals become visible when submitted. Accounts submit equally often. These are deliberately chosen stress conditions. The values, fleet shares, license, workload mix and bid multipliers are modeling choices. The longest burst in this study fits inside the locked prefix of 32. [Workload generator](../replay/scenarios.py) · [Platform profiles](../platforms.py)

Each seed starts with empty queues and warms them for 32 minutes. The next 96 minutes supply 192 enrolled and 72 local jobs. The simulator drains the queues to score every measured submission, including jobs completing after the arrival horizon. Each of 16 independent seeds is reused across all 16 scenario cells and policies. Hence each policy sees 49,152 measured job–scenario observations from 3,072 distinct generated enrolled jobs across seeds. Each seed supplies one paired replicate for uncertainty estimates. Per-cell intervals use the paired seed differences. For a summary by arrival regime, first average the eight cell differences within a seed, then use the mean and Student interval across those 16 seed means. These intervals describe variation under the specified generator.

The matching arms use the locked prefix, repeated passes, refreshed forecasts, tariffs in the weights, guaranteed placement and signed stage-VCG pricing. Repricing the same placements at tariff supplies the posted control. The 80 separate posted-bill reruns (five matching policies at seed 0 in each cell) verify every measured destination, admission, start, finish, tariff and local wait. Each run checks full admission, compatibility, native timing and billing. [Experiment runner](../studies/synthetic_utility.py) · [Per-seed arms](../results/synthetic_utility/arms.csv) · [Paired effects](../results/synthetic_utility/paired.csv)

## Reproduction

Run from the repository root in the package's Python environment with the native DR_EVT binding. The generator supplies all inputs. [Environment setup](../README.md#setup)

```sh
PYTHONPATH=install/lib/python:experimental OPENBLAS_NUM_THREADS=1 python -B \
  -m federated_market_new.studies.synthetic_utility --seeds 16 --workers 4 \
  --out experimental/federated_market_new/results/synthetic_utility
```
