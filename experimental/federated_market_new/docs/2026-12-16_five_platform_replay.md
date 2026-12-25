# Five-platform queue placement with per-platform bids

On two constructed five-site streams, sending each job to its earliest forecast finish reduced mean turnaround from **398.1 to 53.9 minutes**. Bid-aware greedy placement took **65.3 minutes**. Exact tariff-adjusted allocation in public groups of three, at the same admission rate, took **65.1 minutes**. Under fixed reports the choice of pricing rule had a much larger effect on the bill than this difference in routing had on turnaround. [Main results](../results/five_platform_replay/mechanisms.csv) · [Same-throughput group experiment](../results/five_platform_grouped/mechanisms.csv)

## What happened at the normal admission rate

Every window policy below takes the oldest 32 jobs, or all waiting jobs if fewer, every 30 seconds. The recorded-source control submits immediately. Figures are pooled job means over 9,672 measured enrollees. The local-wait column weights the 1,931 local jobs separately. “Moved” means the destination differs from the job's recorded source. Credits are modeled allocation credits per enrolled job.

| Placement | Pricing | Gross credits | Bill | User surplus | Turnaround (min) | Local wait (min) | Moved |
|---|---|---:|---:|---:|---:|---:|---:|
| Recorded source | Posted | 41.46 | 3.10 | 38.36 | 398.1 | 377.4 | 0.0% |
| Earliest forecast finish | Posted | 65.01 | 3.26 | **61.75** | **53.9** | 173.2 | 52.9% |
| FIFO greedy, tariff-adjusted | Posted | 65.00 | 4.85 | 60.15 | 65.3 | **162.1** | 46.7% |
| Repeated matching, tariff-adjusted | Posted | 63.17 | 5.38 | 57.79 | 75.5 | 186.3 | 53.9% |
| Repeated matching, tariff-adjusted | Pass pivot | 63.17 | 44.74 | 18.44 | 75.5 | 186.3 | 53.9% |
| Repeated matching, gross | Posted | 37.18 | 8.05 | 29.12 | 571.2 | 338.2 | 77.0% |
| Repeated matching, gross | Pass pivot | 37.18 | 23.86 | 13.32 | 571.2 | 338.2 | 77.0% |
| Repeated matching within groups of three, tariff-adjusted | Posted | 64.80 | 4.05 | 60.75 | 66.8 | 167.1 | 47.7% |
| Repeated matching within groups of three, tariff-adjusted | Pass pivot | 64.80 | 27.70 | 37.10 | 66.8 | 167.1 | 47.7% |
| Exact FIFO allocation within groups of three, tariff-adjusted | Posted | 65.05 | 4.87 | 60.18 | 65.1 | 162.6 | 46.7% |
| Exact FIFO allocation within groups of three, tariff-adjusted | Group VCG | 65.05 | 4.88 | 60.17 | 65.1 | 162.6 | 46.7% |

**What did the bids buy?** The bid-blind earliest-finish rule had the shortest mean turnaround in both streams. At posted prices it delivered 89.02 credits/job of user surplus in A and 46.10 in B. Bid-aware greedy delivered 77.94 in A and 49.95 in B. A centre optimizing time has a strong queue-aware baseline. A claim that private reports improve realized surplus depends on the workload and on how the reports are generated. The source-routing results measure the effect of rerouting in this modeled federation. The traces do not establish that the people who submitted the original jobs made poor choices.

**Where did gross matching send the work?** It sent 3,127 jobs to Matrix and Tioga combined, **32.3%** of the workload, versus 998 jobs (**10.3%**) for tariff-adjusted matching. Those two shares have just 15 and 16 nodes. Gross matching also sent 26.2% of jobs to Dane, which has 772 exposed nodes, compared with 51.4% for tariff-adjusted matching. This shift into the smaller queues accompanied the jump from 75.5 to 571.2 minutes. Switching only the bill reproduced every job's native schedule in independently simulated runs. [All source-to-destination counts](../results/five_platform_replay/routes.csv)

**What does the pivot price measure?** A pass pivot removes a winner and rematches its rivals for that pass. An unmatched rival contributes zero to the original pass score even though it is guaranteed queue admission in a later pass at the same timestamp. With a prefix of up to 32, 75.5% of enrolled jobs paid above tariff under tariff-adjusted pass pivots. In the experiment with public groups of three, 49.8% paid above tariff under pass pivots and 0.9% under exact group VCG. Group VCG gives each rival a destination both with and without the winner and prices the difference in forecast net value. The two mechanisms also have different enqueue-order rights, so the bill comparison includes both allocation and pricing effects. User surplus treats the premium as a payment. Operator profit would also require operating costs. [Group outcomes](../results/five_platform_grouped/mechanisms.csv)

**How close was exact placement to greedy?** Holding the outer prefix and posted billing fixed, exact groups increased mean realized value less tariff from 60.153 to 60.183 credits/job and reduced turnaround by 0.16 minutes. Stream B had the same aggregate greedy and exact results at the reported precision. Exactness applies to forecast score for the current group. Later arrivals can change realized completion, and earlier groups have already committed. The result supplies little evidence of a large realized allocation gain over greedy on these inputs.

## Exact VCG for an entire clearing

I also ran the protocol with a hard limit of **three total admissions per 30-second tick**. A three-job window on five eligible sites has at most 125 FIFO destination vectors. The solver exhaustively evaluates every feasible vector and, for VCG, solves a fresh optimum without each winner. Every cleared window in these runs was solved exactly. Both streams used every enrolled job. Greedy and repeated matching below have the same hard limit and see the same arrivals.

| Placement | Pricing | Bill | User surplus | Turnaround (min) | Moved |
|---|---|---:|---:|---:|---:|
| FIFO greedy | Posted | 1.9411 | 14.7845 | 261.4 | 79.8% |
| Repeated matching | Posted | 2.7868 | 12.8351 | 260.1 | 78.4% |
| Repeated matching | Pass pivot | 4.4277 | 11.1942 | 260.1 | 78.4% |
| Exact FIFO window | Posted | 1.9411 | 14.7845 | 261.4 | 79.8% |
| Exact FIFO window | Whole-window VCG | 1.9416 | 14.7839 | 261.4 | 79.8% |

The three-job limit created **160.9 minutes** of mean waiting before native queue entry, compared with **1.9 minutes** at 32. This motivated the group experiment in the first table. There, each 32-job prefix is partitioned in public submission order into groups of at most three. Each group commits before the next group at the **same timestamp**. This keeps throughput and federation waiting identical to the other 32-job arms. Its exact guarantee and pivot calculation apply only to each group's frozen decision. Whole-window VCG with 32 freely interacting jobs remains untested. [Hard-cap comparison](../results/five_platform_replay/mechanisms.csv) · [Grouped comparison](../results/five_platform_grouped/mechanisms.csv)

## Sensitivity to how users value slower machines

With a rate drawn in each machine's own node-hours, a slower platform can earn a larger undiscounted valuation because it bills for more hours. I reran every ordinary and hard-cap rule on stream A, multiplying each synthetic rate by the destination-to-source speed ratio. This cancels that speed factor in total undiscounted value and preserves each job's random relative site tastes, its patience, the tariffs and the native workload. At posted prices the ordering by realized user surplus on A changed as follows.

| Stream A, 32-job prefix | Original surplus | Speed-normalized surplus | Original turnaround (min) | Speed-normalized turnaround (min) |
|---|---:|---:|---:|---:|
| Earliest forecast finish | 89.02 | 81.15 | 97.1 | 97.1 |
| Bid-aware greedy | 77.94 | **82.64** | 106.0 | 118.3 |
| Repeated matching, tariff-adjusted | 82.73 | 74.64 | 115.4 | 130.9 |

Changing the valuation scale changes the credits assigned even to a fixed schedule. Compare rules **within a column**. The preferred rule flipped between earliest finish and bid-aware greedy on precisely the same jobs. Both models use synthetic preferences, and only A was rerun under the second one. The two constructed streams and one patience seed support a mechanism comparison on these workloads. They cannot establish a population-wide effect. [Sensitivity results](../results/five_platform_rate_sensitivity/mechanisms.csv)

## What went into the replay

Each stream combines submissions from Corona, Tioga, Tuolumne, Dane and Matrix. The files have different dates. I aligned each slice by elapsed seconds from the same **local time of day**, retaining the original bursts and interarrival times within each site. Each run starts with empty queues, uses the first two hours to build state, measures submissions during the next ten hours and drains both the local and the enrolled work. The dates provide two workload examples with all five sources represented. The samples cannot establish how busy these five sites were simultaneously. [Source manifest and exclusions](../results/five_platform_replay/workloads.csv)

| Stream | Corona, Tioga, Tuolumne | Dane | Matrix | Local hours measured | Enrolled | Local |
|---|---|---|---|---|---:|---:|
| A | Sep 8 | Nov 28 | Dec 14 | 02:00–12:00 | 3,526 | 1,103 |
| B | Sep 6 | Dec 5 | Nov 10 | 04:00–14:00 | 6,146 | 828 |

All dates are in 2026. Each platform exposes half its modeled nodes. The widths are 60 on Corona, 16 on Tioga, 576 on Tuolumne, 772 on Dane and 15 on Matrix. All five run independent FCFS/EASY queues with unlimited queue entry. Historically completed attempts enroll. Other attempts with usable width, limit and execution time enter their source queue at their original offset and consume their modeled runtime. An interval can contain only a sample of an actual site's workload. In particular, **634 rows** on Matrix in stream B lack positive node counts. The manifest counts exclusions before the warm-up split. [Platform profiles](../platforms.py) · [Trace assembly](../replay/five_platforms.py)

The traces supply elapsed runtime, requested wall limit, submitted width and source platform. I assumed CPU portability wherever the width fits. The input fields do not identify accelerator requirements or binary portability. Durations on another machine scale by the ratio of source to destination CPU speed. The simulator enforces the speed-adjusted wall limit and releases nodes early on actual completion. Every enrolled job reproduced its observed duration on its source. Tariffs and relative speeds are profile assumptions. The forecast uses the current queue, public job durations and the scheduler's projected releases for running work. It cannot see future arrivals.

Under that compatibility assumption, 3,481 of 3,526 enrollees in A and 6,128 of 6,146 in B could use all five sites. The median ratio of requested wall time to recorded runtime was 13.0 in A and 276.9 in B. Charging requested hours therefore has a large effect on the scale of the credit columns. The earlier three-platform run used a common total valuation and used the observed duration as both runtime and limit. Its credit figures have a different basis. [Previous three-platform workload](../replay/recorded.py)

## What competes and what is charged

For eligible platform $k$, let $Q_{jk}$ be width times the speed-adjusted **requested** hours. The bidder reports an undiscounted rate $b_{jk}$ per node-hour and an account-specific half-life $h_j$. The score uses $v_{jk}=b_{jk}Q_{jk}2^{-T_{jk}/h_j}$, where $T_{jk}$ includes federation wait, local queue wait and execution. Posted cost is $C_{jk}=r_kQ_{jk}$. Realized gross value uses the actual finish. User surplus deducts the actual bill from realized gross value. Value less tariff instead deducts $C_{jk}$, which isolates changes in placement under the tariff-adjusted objective.

The main run draws a reproducible uniform rate between 6 and 10 credits per node-hour separately per job and eligible machine. The draw is independent of the tariff. Patience is drawn once per source-scoped account from 3 minutes, 10 minutes, 2 hours and infinity with equal probability, using seed 0. Reports equal those modeled values in every run. Enrollment authorizes one placement even for a negative realized surplus. A rate bid expresses a valuation in this contract. A rate paid per requested hour makes long requests valuable even when the job finishes early. The alternative bid model tests one consequence of that convention. [Scoring and replay](../studies/five_platform_replay.py)

- **Recorded source** immediately queues each job on its recorded machine. We simulate its turnaround under the same capacity shares and local schedulers as the other rules. **Fastest forecast** takes the 30-second batch in arrival order and greedily chooses the earliest forecast finish. **Bid-aware greedy** uses the same admission order and maximizes each job's own forecast value less tariff.
- **Repeated matching** selects at most one job per machine per pass by maximum-weight matching, commits the winners, refreshes the native queue forecasts and repeats at the same timestamp. It uses either gross or tariff-adjusted weights. A pass must place at least one job. Posted billing charges the tariff. Pass-pivot billing charges the loss imposed on the other bidders in that pass, plus the selected site's tariff when the weights include costs. Gross-score pivots charge only displacement. Deferral to the next pass has zero value in the matching objective and can have positive value for a user.
- **Exact FIFO window allocation** enumerates every feasible destination vector for the complete prefix. Multiple jobs can enter one machine, in their public arrival order. It obtains forecast finishes for the list assigned to each site and maximizes the sum of tariff-adjusted values. Exact VCG removes each winner, resolves the entire window on its original snapshot, and bills the tariff plus the displacement. The posted control runs the identical solver and charges the tariff. This is a truthful benchmark for a closed window with the specified forecast-valued outcomes, job-level quasilinear utilities and fixed FIFO menu. Future arrivals and repeat submissions can change incentives over the stream. [Allocation and reoptimization](../completion.py) · [Pass matching and pricing](../matching.py)

## Reproduce

From the repository root, use Python 3.12 with SciPy and the DR_EVT binding built for that interpreter. These runs used Python 3.12.13 and SciPy 1.18.0.

```sh
export PYTHONPATH=install/lib/python:experimental
export OPENBLAS_NUM_THREADS=1
python -B -m federated_market_new.studies.five_platform_replay \
    --workers 4 --out experimental/federated_market_new/results/five_platform_replay
python -B -m federated_market_new.studies.five_platform_replay \
    --grouped --workers 5 --out experimental/federated_market_new/results/five_platform_grouped
python -B -m federated_market_new.studies.five_platform_replay \
    --pairings A --rates speed-normalized --workers 3 \
    --out experimental/federated_market_new/results/five_platform_rate_sensitivity
```
