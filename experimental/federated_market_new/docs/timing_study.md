# Does knowing each user's patience improve federated placement?

In 48 paired DR_EVT streams, each of eight synthetic users submitted four jobs. Each job had one value for instantaneous completion on any compatible machine. On four-job bursts, giving the joint placement rule the individual user's patience changed the destination of **23.45%** of jobs completed under both policies. It raised mean realized net utility from **0.87593 to 0.90322 credits per arrival**, a gain of **3.1%**. The paired 95% bootstrap interval for the absolute gain was **0.0209 to 0.0338** credits.

## Three placement rules and a clock control

| Rule | What happens during dispatch |
|---|---|
| Immediate personalized dispatch | Place one job on arrival using the current site forecasts. |
| Team's repeated matching | Every 30 seconds, find a maximum-weight matching of jobs to sites. Commit at most one job per site, refresh the native queues, and repeat for the remaining jobs at the same timestamp. A site can receive several jobs over the passes. |
| Joint placement | At the same ticks, evaluate whole assignments of the prefix. Each site receives its selected jobs in public arrival order. The objective is the sum for the current group, with group-dependent forecasts. |
| Window-sequential control | At the same ticks, route the prefix one job at a time in arrival order. This measures the effect of joint placement with the clock held fixed. |

Each rule gets the same base job values, platform tariffs, hardware eligibility, forecast method and synthetic arrivals. In the **individual** arm it sees each user's assigned decay rate. In the **population** arm it integrates the valuation over the four equally likely patience types at each candidate completion time. Both arms are scored with the user's own type and the actual native finish.

## Results on bursts

Utility is per submitted job. Turnaround is from original submission to completion and is averaged over completed jobs. Counts give the denominator out of 1,536 arrivals in each arm. The population arms completed all 1,536.

| Rule | Population utility | Individual utility | Individual turnaround | Individual completions |
|---|---:|---:|---:|---:|
| Immediate dispatch | 0.87681 | 0.90750 | 261.5 s | 1,533 |
| Repeated matching | 0.87842 | 0.88468 | 243.7 s | 1,529 |
| Joint placement | 0.87593 | 0.90322 | 275.7 s | 1,531 |
| Window-sequential control | 0.86087 | 0.89381 | 279.3 s | 1,530 |

**What the window bought.** With individual patience, joint placement gained 0.0094 credits per arrival over sequential placement on the same tick (95% interval 0.0055 to 0.0135). Immediate dispatch was ahead of joint placement by 0.0043 credits (0.0001 to 0.0081). For spread arrivals, all three clocked policies had the same outcomes. Immediate dispatch earned 0.92100 versus 0.90567 credits for the clocked policies. The gains from learning patience and from coordinating a waiting batch can each be measured. The burst estimate for their interaction, joint versus same-clock sequential, was −0.0057 credits (−0.0130 to +0.0015).

**What the matching passes bought.** Joint placement gained 0.0185 credits per arrival over repeated matching (0.0125 to 0.0247). Repeated matching finished commonly completed jobs 32.0 seconds sooner on the paired stream comparison (20.7 to 43.3). Matching reversed the submission order of 425 of 808 same-site job pairs admitted at the same tick. To measure the effect of that decision, we held every destination and admission timestamp fixed and replayed the native queues with arrival order restored. Matching's chosen order saved 8.0 seconds per completed job (3.3 to 12.8) and gained 0.0134 credits per arrival (0.0083 to 0.0190) against that replay. These are conditional effects of queue order with the observed destinations.

**Who got earlier results.** The table compares joint placement using individual patience against the same rule using population patience. Time differences use only jobs completed in both arms. Utility differences include all arrivals. Patient users can gain credits by taking a cheaper platform even when their jobs finish later.

| True value half-life | Submitted | Completed in both | Change in turnaround | Change in net credits per arrival |
|---|---:|---:|---:|---:|
| 3 minutes | 324 | 319 | −70.2 s | +0.0553 |
| 10 minutes | 452 | 452 | −36.5 s | +0.0148 |
| 2 hours | 308 | 308 | +72.7 s | +0.0242 |
| Infinite | 452 | 452 | +55.0 s | +0.0217 |

## Model and accounting

- Each seed defines a fresh cohort. A seeded draw keyed by user ID gives that user one half-life for all four jobs, both arrival patterns and every replay. Sampling with replacement produced 81 three-minute users, 113 ten-minute users, 77 two-hour users and 113 infinitely patient users across the 384 users. User IDs are shuffled across jobs independently of hardware, job value and arrival time. [Draws by user](../results/synthetic_timing/users.csv)
- For job $j$ completing at $C_j$ after submission at $s_j$, gross value is $a_j e^{-\lambda_u(C_j-s_j)/3600}$ when timestamps are in seconds and the decay rate is per hour. The same $a_j$ applies on every compatible site. It is generated as reference node-hours times a uniform draw between 6 and 10 credits per reference node-hour. User utility subtracts one posted compute charge. With distinct site tariffs, both delay sensitivity and price can influence the destination. These are user-surplus measurements. Operating costs and local background workloads are outside this study.
- The two eight-node shares use the Corona and Dane profiles with FCFS/EASY, initially empty, and unlimited native queue entry. Jobs request 2, 4 or 8 nodes for 45 to 180 reference seconds, with GPU-only jobs generated at probability 0.25. The same job stream is replayed with four arrivals spread across successive ticks or clustered within the first 29 seconds of each three-minute period. Durations are public, forecasts exclude future arrivals, and all passes in a window run at the same simulated timestamp. Solver and network wall time are excluded.
- Deferral has zero payoff in the current clearing. Unassigned jobs stay in the federation and can be reconsidered. Admissions close 30 minutes after the last arrival. Admitted jobs drain to completion. Jobs still unplaced at cutoff contribute zero value and zero charge. The per-stream tables retain completion counts and the number of realized negative-utility placements. Intervals resample the 48 paired streams 2,000 times. There are 768 policy replays and 192 additional fixed-route queue-order replays.
- All joint decisions here fit within exact enumeration. As a pricing diagnostic, removing each truthful winner from its whole clearing and recomputing the other jobs' best surplus gave a positive externality premium for **559 of 1,531** burst placements, a negative premium for **5**, and effectively zero for the other **967** (tolerance $10^{-9}$ credits). All 1,532 spread placements had effectively zero premium. The policy comparisons charged posted tariffs. The diagnostic holds reports fixed. Strategic responses across windows require a separate test.

## Reproduce

```sh
PYTHONPATH=install/lib/python:experimental experimental/federated_market/.venv/bin/python -B \
  -m federated_market_new.timing_study --seeds 48 --out /tmp/federation-timing
```

The hand-checkable case with one fast and one slow machine is also a regression test. For two identical jobs with a one-hour value half-life, repeated matching achieves 4.5 gross credits. Joint placement sends both jobs to the fast queue for 6 credits. [Tests](../tests/test_completion.py) · [Study code](../studies/timing_study.py) · [Per-stream measurements](../results/synthetic_timing/runs.csv) · [Measurements by patience](../results/synthetic_timing/by_patience.csv)
