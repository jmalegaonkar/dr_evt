# Does a job's bid help place it once its patience is known?

**Yes for individual destinations. The gain in average realized user surplus was small.** Adding the monetary bid after patience changed the destination in 3,050 of 38,688 paired job observations (7.88%). Mean surplus improved by 0.00031 credits/job, mean turnaround increased by 10.7 minutes, and the share finishing before their cutoff fell by 2.59 percentage points. The marginal surplus effect was positive in six of eight stream-and-seed pairs. [Results by run](../results/five_platform_mixed_bids/replays.csv)

## What happened to the jobs?

Each row uses the same 9,672 recorded enrollees across two five-platform streams and four draws of the synthetic private types. Averages weight jobs equally. Actual turnaround includes federation wait, native queue wait and local runtime. A job retains positive completion value if it finishes before its cutoff.

| What the federation knows | Gross credits/job | Bill/job | Surplus/job | Mean turnaround | Before cutoff |
|---|---:|---:|---:|---:|---:|
| Public distribution | 0.33244 | 0.59895 | −0.26651 | 131.4 min | 84.21% |
| Individual patience | 0.33850 | 0.60075 | −0.26225 | 154.2 min | 86.56% |
| Individual patience and monetary bid | 0.33756 | 0.59950 | −0.26194 | 164.9 min | 83.97% |

Knowing patience gained 0.00426 credits/job over knowing the distribution, with a positive gain in every paired run. Adding bids gained another 0.00031. Lower bills accounted for that second gain. The mean bill fell by 0.00125 credits/job and realized completion value fell by 0.00094. The gain from adding bids averaged +0.00099 in stream A and −0.00008 in B. Guaranteed service explains part of the negative surplus levels. For 17,226 job–draw observations (44.53%), even the value of an instant result was below the cheapest compatible bill. [Bill coverage by draw](../results/five_platform_mixed_bids/preference_draws.csv)

### Who gained time when the bid was revealed?

The comparison is **patience and bid minus patience alone**. A positive time difference means the job finished later. Each row averages over all measured jobs of that type, including those whose routes stayed the same.

| Population | Mean turnaround change | Mean bill change | Mean surplus change | Changed destination | Newly before cutoff | Newly missed cutoff |
|---|---:|---:|---:|---:|---:|---:|
| Short cutoff, low bid | +41.7 min | −0.01375 | +0.00651 | 1,770 | 53 | 1,131 |
| Short cutoff, high bid | −1.4 min | +0.00361 | −0.00064 | 320 | 154 | 78 |
| Long cutoff, low bid | +15.9 min | −0.00065 | +0.00022 | 329 | 0 | 0 |
| Long cutoff, high bid | −13.7 min | +0.00590 | −0.00488 | 631 | 0 | 0 |

The largest effect was on short-cutoff, low-bid jobs. For that group, the average saving on compute exceeded the average loss of completion value. High-bid jobs in both patience groups finished earlier on average and paid more. Their realized surplus fell on average once the bid-aware policy drove its own queues. A change to one group's placement also changes forecasts and finishes for later arrivals. On identical snapshots, all four populations had a positive average forecast surplus gain. [Paired gross value, bills, earlier and later finishes by population](../results/five_platform_mixed_bids/comparisons.csv)

### Did one bidder take another bidder's faster finish?

Across 15,348 measured group snapshots, revealing bids changed a destination in 2,667. In 83 of the 12,528 snapshots with at least two measured jobs, someone finished earlier and someone else later. **In zero of those 83 did we find a pair whose two better forecast finishes could not coexist.** The queues could accommodate the pair's better finishes under at least one feasible assignment. This check applies within the FIFO group of up to three on the patience-only queue history. Competition with later arrivals and effects on local jobs can still matter. [Counts by stream and draw](../results/five_platform_mixed_bids/snapshots.csv)

One two-job example from stream B, seed 0 shows how an apparent exchange can occur. These are forecasts on the same queues. The example was selected for its large two-sided time change.

| Job | Bid | Cutoff | With patience alone | After revealing bids |
|---|---:|---:|---|---|
| Short cutoff, low bid | 0.190 | 3.35 h | Dane, 5.4 min, 0.0534 credits | Tuolumne, 908.9 min, 0.0390 credits |
| Long cutoff, high bid | 0.854 | 53.25 h | Tuolumne, 908.2 min, 0.0310 credits | Dane, 4.3 min, 0.0424 credits |

The short-cutoff job gave up practically all of its completion value for a cheaper bill. The long-cutoff job was willing to pay for speed. A feasible assignment could give both jobs their earlier finishes. A busy destination can make speed valuable even when two bidders have no physical need to displace one another. [Representative groups and exact forecasts](../results/five_platform_mixed_bids/examples.csv)

### What happened to the local queues?

The largest local cohort was on Tuolumne. Adding bids increased its local p95 wait from 303.8 to 311.3 minutes in A and from 472.4 to 474.1 in B. On the remaining sites, differences in mean-over-draws local p95 were under 0.1 minute wherever there were measured local jobs. The placement objective counts enrolled user surplus. [Local counts, means and p95 waits for every run and platform](../results/five_platform_mixed_bids/local_wait.csv)

## How we drew each job's bid

Each enrolled arrival draws a patience band and a bid band independently. Each band in a pair has probability one half. The cutoff and bid are then uniform within the selected bands. A job with a short cutoff can bid either high or low. The four populations compete in the same queues.

| Patience | Monetary bid | Measured job–draw observations |
|---|---|---:|
| Short, 1–4 hours | Low, 0.10–0.30 | 9,713 |
| Short, 1–4 hours | High, 0.70–0.90 | 9,578 |
| Long, 24–100 hours | Low, 0.10–0.30 | 9,727 |
| Long, 24–100 hours | High, 0.70–0.90 | 9,670 |

The bid is the value of an instant result in credits per **reference node-hour**. The two bands center on the 0.20 and 0.80 example rates. For a job with `H` reference node-hours, bid `b`, and cutoff `β`, finishing `T` hours after submission is worth `b × H × max(0, 1 − T/β)`. That value is common to compatible sites offering the same finish. Each destination charges its own posted **local core-hour** price for the actual modeled run. Every job reports its sampled type accurately. The band ranges and their frequencies are experimental choices. LC traces supply arrivals and work demands. They contain neither bids nor patience reports.

## What the federation sees

All three policies enumerate the same feasible assignments and maximize total forecast value less the posted compute bills for the group. For a hidden preference, the dispatcher uses the exact expectation under the distribution from which that preference was drawn.

| Information | Rate used | Completion value retained |
|---|---|---|
| Public distribution | 0.50 for every job | Average of the expected retention in each cutoff band, weighted equally |
| Patience | 0.50 for every job | Each job's reported cutoff |
| Patience and bid | Each job's reported rate | Each job's reported cutoff |

At 30-second intervals, the federation takes up to 32 jobs in arrival order and clears them in successive FIFO groups of up to three. Multiple jobs can enter one platform's native queue in a group. Enrolled jobs receive one guaranteed placement. The local FCFS/EASY schedulers run both enrollees and site-bound background work. The queue forecast knows current work and modeled execution durations. Future arrivals can change the actual finish. [Placement implementation](../studies/mixed_bid_patience.py)

The experiment reuses the two five-platform streams, four seeds, public local core-hour tariffs and measured arrival cohorts from the previous cutoff experiment. Each stream has two warm-up hours and ten measured hours. The GPU requirement is a synthetic independent 50% draw matched across policy arms and to the previous experiment for each job and seed. Across streams there are 9,672 distinct measured enrollees and 1,931 local jobs. Four draws give 38,688 measured job–draw observations per policy. Surplus is actual modeled completion value less the bill. The two streams supply workload replication. The seeds repeat the preference and hardware draws on those streams. [Billing and underlying replay](2026-12-20_five_platform_cutoff.md)

## How we identified competition

Immediately before committing each group in the patience-only replay, we let the bid-aware policy choose from the **same queue forecasts**. We recorded each measured job's destination, finish and bill under both choices. The patience-only choice drove this reference replay. The audit used the bid-aware choice only for scoring.

We counted a group as having a pair competing for an earlier finish if revealing the bid made one job earlier and another later, and exhaustive enumeration found **no feasible group assignment** in which both could attain the better of their two quoted finishes. When both better finishes are possible, the cost of that joint choice can still affect the routing decision. We report the broader count of groups with both an earlier and a later finish separately. Each measured group is counted once per draw. Independently, we let each policy drive its own queues and compared the actual finish of the same job in each replay. These stream-wide differences include downstream effects. [Group counts](../results/five_platform_mixed_bids/snapshots.csv) · [Paired outcomes by population](../results/five_platform_mixed_bids/comparisons.csv)

## Next experiment

Vary the local background work at a fast platform that several jobs can use. Construct paired queue states where the next backfill opening can fit both jobs, and where it can fit only one before the next release. Keep admissions into each native queue open and use the same mixed job types, tariffs and alternatives. First verify from the complete group menu that the two earliest finishes really are mutually exclusive in the second state. Then compare patience alone with patience plus bids on who gets that finish, how much it is worth, and how much delay the placement imposes on other enrollees and local work. This tests the effect of competition under controlled conditions. Its frequency in ordinary traffic requires separate measurement.

## Reproduce

Run the following from the repository root using the simulator's Python environment.

```sh
export PYTHONPATH=install/lib/python:experimental
export OPENBLAS_NUM_THREADS=1
python -B -m federated_market_new.studies.mixed_bid_patience --workers 8 \
  --seeds 0 1 2 3 --out experimental/federated_market_new/results/five_platform_mixed_bids
```
