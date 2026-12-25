# What does a completion cutoff add to five-platform placement?

Knowing the full cutoff increased realized user surplus over knowing the slope alone in **all eight stream-and-seed pairs**. The gain was **0.01156 credits/job**. Full-cutoff placement saved 0.02146 credits on the bill while giving up 0.00990 credits in completion value. Jobs took 9.9 minutes longer on average and fewer finished before their cutoff. Against a dispatcher using the public preference distribution, the full report gained only **0.00157 credits/job**. These results describe two trace-derived streams under the PDF's example private-value range and the supplied tariffs. [Run-level results](../results/five_platform_cutoff/replays.csv)

## Realized outcomes

Each mean weights jobs equally. There are 9,672 measured enrollees, 1,931 measured local jobs and four draws of preferences and hardware requirements per enrolled job. Credits are per enrolled job. Turnaround includes federation wait, local queue wait and local execution.

| Policy | Gross value | Bill | User surplus | Mean turnaround (min) | Before cutoff | Negative surplus |
|---|---:|---:|---:|---:|---:|---:|
| Public prior | 0.52888 | 0.59351 | −0.06463 | 175.2 | 97.72% | 49.29% |
| Slope only | 0.54844 | 0.62307 | −0.07463 | 172.3 | 99.20% | 48.55% |
| Full cutoff | 0.53855 | 0.60161 | −0.06306 | 182.2 | 98.35% | 48.66% |
| Earliest finish | 0.57871 | 1.20206 | −0.62335 | 47.8 | 99.58% | 66.39% |

Earliest finish delivered the most gross value and the shortest turnaround. Its bill was almost twice the full-cutoff bill. Slope-only placement paid a premium to save time even after an extra hour had lost all value to its recipient. The full-cutoff policy sometimes bought a cheaper, later completion. When positive user surplus is the centre's goal, the large number of jobs that cannot cover their cheapest execution matters more here than the extra precision of the report. [Gross value, bills, tail turnaround and on-time counts](../results/five_platform_cutoff/replays.csv)

### Effects in each paired run

Positive credit differences mean full cutoff increased realized user surplus. Positive time differences mean it took longer. Four draws per stream measure sensitivity to modeled types on that history. The two streams supply the workload replication.

| Stream | Seed | Credits/job vs public | Credits/job vs slope | Minutes vs public | Minutes vs slope |
|---|---:|---:|---:|---:|---:|
| A | 0 | +0.00459 | +0.01423 | −10.1 | +15.1 |
| A | 1 | +0.00166 | +0.01335 | −20.4 | +7.2 |
| A | 2 | −0.00315 | +0.01367 | −22.8 | +10.3 |
| A | 3 | +0.00736 | +0.03788 | −25.4 | +8.8 |
| B | 0 | +0.00150 | +0.01025 | +33.8 | +15.6 |
| B | 1 | +0.00109 | +0.00773 | +29.2 | +18.3 |
| B | 2 | +0.00122 | +0.00299 | +12.1 | +3.1 |
| B | 3 | +0.00006 | +0.00641 | +14.0 | +1.5 |

### Which jobs crossed a cutoff?

On the public policy's forecast menus, 32,540 of 38,688 job–draw observations (84.11%) retained positive value under **every** feasible group placement, 6,096 (15.76%) under **some**, and 52 (0.13%) under **none**. In 10,287 of 15,348 group–draws, every candidate completion preceded its job's cutoff. Full and slope selected the same placement in all 10,287, and the objective identity held separately for every candidate. [Group checks](../results/five_platform_cutoff/optimum_checks.csv)

The following counts are for the **6,096 observations with a choice of on-time or late completion**. A rescue or loss compares the same job under two policies. The credit and minute differences average over all 6,096 observations, including jobs whose destinations were the same.

| Comparison | Measure | Rescued by full | Lost by full | Changed destination | Full minus comparator (credits/job) | Full minus comparator (min) |
|---|---|---:|---:|---:|---:|---:|
| Full vs public | Same-snapshot forecast | 577 | 65 | 1,121 | +0.02080 | −58.8 |
| Full vs public | Realized replay | 300 | 49 | 1,074 | +0.00901 | −30.2 |
| Full vs slope | Same-snapshot forecast | 0 | 481 | 530 | +0.06311 | +53.4 |
| Full vs slope | Realized replay | 5 | 327 | 548 | +0.05956 | +29.3 |

For the 32,540 observations forecast on time in every placement, full versus slope lost 0.00173 realized credits/job and took 6.2 minutes longer. For the 52 forecast late in every placement, it gained 2.70044 credits/job, mostly by lowering bills. Across the full measured cohort, full versus slope rescued 5 jobs and lost 331, while full versus public rescued 301 and lost 54. These are counts across repeated type draws. Restricting the comparison to rescued jobs would conceal the delay experienced by other enrollees. [Counts, bills, gross value and turnaround by cohort, stream and seed](../results/five_platform_cutoff/cutoff_comparisons.csv)

### What happened to local jobs?

Each cell is the **local wait p95 in minutes**, computed within a site and stream and averaged over the four seeds. These jobs kept their original destinations. Stream B had no measured local Tioga jobs.

| Site | Stream | Local jobs | Public prior | Slope only | Full cutoff | Earliest finish |
|---|---|---:|---:|---:|---:|---:|
| Corona | A | 24 | 0.0 | 0.0 | 0.0 | 35.0 |
| Corona | B | 25 | 137.2 | 137.2 | 137.2 | 137.2 |
| Dane | A | 173 | 24.2 | 28.5 | 26.4 | 62.8 |
| Dane | B | 90 | 0.0 | 0.0 | 0.0 | 0.0 |
| Matrix | A | 127 | 0.0 | 0.0 | 0.0 | 492.6 |
| Matrix | B | 184 | 1,392.8 | 1,392.8 | 1,392.8 | 1,553.1 |
| Tioga | A | 35 | 0.0 | 4.4 | 0.0 | 555.2 |
| Tioga | B | 0 | — | — | — | — |
| Tuolumne | A | 744 | 324.2 | 294.0 | 306.7 | 103.1 |
| Tuolumne | B | 529 | 475.1 | 468.6 | 472.7 | 291.7 |

The site with the largest measured local cohort, Tuolumne, had a longer local p95 under full cutoff than under slope in both streams. Earliest finish reduced that tail further while increasing the Matrix tail in both streams. A centre choosing an enrolled-user objective has to account for where the resulting queueing delay lands. [Per-site local means, p95s and counts](../results/five_platform_cutoff/local_wait.csv)

## Question and comparison

For a job with instantaneous value `a` and zero value at completion time `β`, the private loss per second before the cutoff is `a/β`. Is reporting that one number enough to route the job? We compare four policies. All use the same eligibility, clock, queued local work and posted billing.

| Policy | How it chooses destinations |
|---|---|
| Public prior | Choose the group placement with the greatest expected completion value less its bill. Integrate over the population's value rate and cutoff. |
| Slope only | Minimize the sum of `(a/β) × turnaround + bill` using each job's reported slope. This continues charging a time penalty after the job loses all value. |
| Full cutoff | Maximize the sum of `a × max(0, 1 − turnaround/β) − bill` using each job's value and cutoff. |
| Earliest finish | In arrival order, send each job to its earliest predicted finish and update the destination queue before placing the next job. |

The first three policies enumerate all feasible destination vectors for each FIFO group of up to three. Several jobs can enter the same queue in their original order. Every 30 seconds the federation takes up to 32 jobs and places successive groups at that timestamp. Enrollees authorize service even when the best available utility is negative. Each site's own FCFS/EASY scheduler determines when a job starts. Reports are fixed and equal to the sampled preferences. This experiment measures the placement value of information under posted pricing. [Policy and analysis code](../studies/cutoff_replay.py)

For example, suppose a job's instant value is 10 credits and its cutoff is one hour. Site X can finish it in two hours for 2 credits, and Y in three hours for 1 credit. The slope is 10 credits/hour, so slope-only placement spends an extra credit to save the hour on X. Full-cutoff placement sends it to Y because both outcomes have zero gross value. This is one way the cutoff can save money without rescuing a deadline.

## What a job values and what it pays

We replayed the arrivals, widths, requested time limits and source work of two constructed five-site streams. Each has a two-hour warm-up followed by ten measured arrival hours. We drain the queues and count the eventual outcomes of the measured arrivals. Stream A contains 3,526 measured enrollees and 1,103 local jobs. Stream B contains 6,146 enrollees and 828 local jobs. Across four paired draws, each job retains the same demand and the same position in the arrival stream. [Stream dates and construction](2026-12-16_five_platform_replay.md)

For each enrolled job and seed we attach the private preferences from Section 3. The rate is uniform on [0.001, 1] credits per **reference node-hour**. The patience cutoff is independently uniform on [1, 100] hours. For `n` nodes and `d*` reference run hours, `a = rate × n × d*`. The value at completion time `T` hours after submission is `a × max(0, 1 − T/β)`. CPU jobs can use CPU or GPU sites. An independent fair coin makes half the jobs require a GPU in expectation. These draws are per job. Each policy in a stream and seed sees the same hardware draw and is evaluated against the same private type. [Prior implementation](../job_type_priors/prior.py) · [Model note](../JobTypePriors%201.pdf)

Reference runtime is the recorded runtime multiplied by the modeled source CPU speed. The destination CPU or GPU speed converts that work and the requested limit into local seconds. For a synthetic GPU job even the source-site modeled runtime can therefore differ from its recorded runtime. Local background keeps its recorded site and CPU timing. These traces supply neither GPU requirements nor measurements of the same job on each alternative machine. [Platform speeds](../platforms.py)

The five supplied tariffs are per **local allocated CPU core-hour**. We bill whole-node executions using

$$
C_{jk}=r_k\,c_k\,n_j\,(\mathrm{finish}_j-\mathrm{start}_j)/3600,
$$

where the timestamps are in seconds and `c_k` is the number of cores in a whole allocated node. The placement solver quotes the same charge using the modeled local execution duration. We checked the realized bill against the native start and finish for every measured enrollee. Time waiting in either queue accrues no charge.

| Platform | Credits/core-hour | Allocated cores/whole node | Credits/whole node-hour | Hardware source |
|---|---:|---:|---:|---|
| Tioga | 0.1203 | 64 | 7.6992 | [LLNL Tioga](https://hpc.llnl.gov/hardware/compute-platforms/tioga) |
| Tuolumne | 0.0079 | 96 | 0.7584 | [LLNL Tuolumne](https://hpc.llnl.gov/hardware/compute-platforms/tuolumne) |
| Corona | 0.0607 | 48 | 2.9136 | [LLNL Corona](https://hpc.llnl.gov/hardware/compute-platforms/corona) |
| Matrix | 0.0649 | 112 | 7.2688 | [LLNL Matrix](https://hpc.llnl.gov/hardware/compute-platforms/matrix) |
| Dane | 0.0057 | 112 | 0.6384 | [LLNL Dane](https://hpc.llnl.gov/hardware/compute-platforms/dane) |

LLNL supplies the hardware counts. The experiment treats a trace allocation of one node as an exclusive allocation of all its physical CPU cores. Matrix, for example, can allocate a GPU plus 28 local cores as a quarter node. The trace field is a node count and gives no allocated core or GPU count, so actual invoices for shared-node jobs cannot be reconstructed from these rows.

The tariff and the private rate have different denominators. For a CPU job, the cheapest modeled compute bill per reference node-hour, ignoring rounding, is `0.7584 / 1.401 ≈ 0.541` on Tuolumne. A CPU job drawn below that rate cannot recover the bill even at its instantaneous valuation. For a GPU job the analogous floor is `0.7584 / 3.313 ≈ 0.229`. The next cheapest GPU option costs `7.6992 / 7.042 ≈ 1.093` per reference node-hour on Tioga, above the maximum private rate of 1. Thus Tuolumne is the only GPU site where this prior permits positive user surplus. Forced service and the chosen rate support place substantial weight on saving the compute charge.

Across the four draws, **16,203 of 38,688 measured job–draw observations (41.88%)** have an instantaneous value below the cheapest bill on any compatible site. This calculation uses each job's actual simulated, integer-second execution charge on every feasible platform. It gives a lower bound on the frequency of negative surplus for any mandatory placement policy, before forecasting or waiting comes into play. [Eligibility and value counts by stream and seed](../results/five_platform_cutoff/preference_draws.csv)

## How to interpret the paired comparisons

We freeze each group on the **public-prior policy's** queue history and evaluate all three joint policies on the same forecast menu. For each job we count whether **all**, **some** or **none** of its eligible placements finish strictly before its cutoff. A placement specifies both the job's destination and where its companions go. Queue order within a destination is fixed. The public history can vary across seeds because hardware requirements are drawn along with the private type.

When every job completes before its cutoff under every candidate, adding the constant sum of baseline values to the slope objective gives the full objective. The experiment checks this identity over the entire group menu and checks the winning scores up to floating-point tolerance. The public arm averages the positive part over the entire independent uniform cutoff distribution. For cutoff support `[L,H]`, `T < H` and `q = max(L,T)`, expected retention is `(H − q − T log(H/q))/(H − L)`. It is zero for `T ≥ H`.

We then let each policy drive its own queues. The cohort labels stay fixed to the original public snapshots, so a job keeps the same label in all comparisons. A rescue means full cutoff finishes before the job's cutoff and the comparator misses it. A loss means the reverse. Forecast counts reflect one decision on identical queues. Realized counts include all subsequent interactions with enrollees, backfill and local arrivals. Net credits are user surplus after the bill. They exclude centre revenue and local jobs' waiting costs.

## Next comparison

Keep these core-hour tariffs and offer an explicit outside option. For example, let an enrollee decline the federation quote and enter an ordinary compatible queue with its own forecast and posted charge. Give every comparison the same available choices. Measure take-up, surplus per original submission and wait for local jobs, keeping declined submissions in the workload if they run elsewhere. The current results establish the value of routing information conditional on mandatory service. Voluntary participation would test whether that value is large enough for users to choose the federation.

## Reproduce

Run from the repository root with the Python environment containing the native DR_EVT binding and NumPy.

```sh
export PYTHONPATH=install/lib/python:experimental
export OPENBLAS_NUM_THREADS=1
python -B -m federated_market_new.studies.cutoff_replay --workers 6 \
  --seeds 0 1 2 3 --out experimental/federated_market_new/results/five_platform_cutoff
```
