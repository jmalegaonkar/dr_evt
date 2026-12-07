# Does user patience improve placement across HPC queues?

A computing centre can let a user submit a rigid job once and have a federation choose which machine's queue to join. There are two reasons to do this. The federation can see congestion across machines, and a user can tell it how much an earlier completion is worth. A third design choice is whether collecting bids for 30 seconds improves placement enough to justify the delay.

We replayed 5,223 submissions from Corona, Tioga and Tuolumne in DR_EVT, with another 2,476 recorded attempts adding work to their original queues. At **100% completion coverage**, queue-aware joint placement reduced mean simulated turnaround from **524.4 to 350.5 minutes** relative to sending every job to its recorded machine. Giving the same placement rule individual user patience increased net utility per submission by **8.72%** and changed the site of **52.05%** of common completions. Coverage also fell to **81.45%**. Immediate personalized dispatch earned the highest mean utility on this stream. Arrivals and source runtimes come from the traces. User preferences, alternative runtimes and tariffs are modeled.

## What clears in a window

A placement assigns a job to one compatible machine's queue. A busy machine can accept several jobs. Its own scheduler controls when each starts. The job supplies its value for completion and the machines supply queue forecasts. The federation chooses among the job's compatible sites.

Let $s_j$ be job $j$'s submission time, $a_j$ its value for instantaneous completion on any compatible site, and $\lambda_u$ its user's decay rate per hour. For a proposed placement $X$, site $k$ forecasts completion time $\widehat C_{jk}(X)$ from its running work, waiting queue and proposed admissions. With timestamps in seconds, the individual-patience policy uses the score

$$
S_{jk}(X) = a_j \exp\!\left[-\lambda_u (\widehat C_{jk}(X)-s_j)/3600\right] - P_{jk}.
$$

The elapsed time includes waiting at the federation, waiting in the native queue and execution. The payment $P_{jk}$ is the site's posted rate times job width times billed hours. It is fixed for a given job and site. A deferral earns zero in the current decision. The population policy knows $a_j$ and averages the exponential over four equally likely value half-lives of 3 minutes, 10 minutes, 2 hours and infinity. Both policies are evaluated using the individual user's type and the actual simulated finish. The economic metric is **user surplus**. Centre revenue, operating costs and strategic bidding are outside this comparison.

**The team's repeated matching** takes the oldest 32 jobs still under consideration at each 30-second tick, or all of them if fewer are waiting. A tick can contain several matching passes. In a burst of 50 eligible jobs, the other 18 wait for a later tick even if the first 32 are all assigned.

1. Forecast each compatible job–site pair as the next admission to that site's current queue.
2. Choose a maximum-weight matching using the forecast scores and a zero-valued deferral option. A pass can place several jobs. Each job and each site can appear at most once in that pass.
3. Append the winners to the native queues, refresh the forecasts and repeat for the remaining jobs **at the same tick**. A site used in the first pass can accept a second job in the next pass. The window closes when its jobs have been assigned or a pass makes no assignment. Deferred jobs can return at later ticks until expiry or the admission cutoff.

**Joint placement** evaluates entire assignments of the same prefix. Two jobs may go to the same site in one decision, and its forecast includes them both in public arrival order. The objective sums the scores of the jobs assigned in the window. **Window-sequential dispatch** commits jobs one at a time in arrival order on the same clock. **Immediate dispatch** makes that decision on arrival and retries deferred jobs at later arrivals and ticks. The sequential window provides a control for the value of coordinating jobs already waiting together. Immediate dispatch considers every waiting job, so its comparison with a window includes both the delay to the tick and the effect of the 32-job cap. [Allocation rules](../completion.py) · [Queue handoff and clearing loop](../market.py)

## Replay population

The measurement interval is September 6–8, 2026, Pacific time. The three raw last-10,000-job exports overlap for about 20 days. This is the project's previously identified busy 72-hour stretch, ending before the partially observed export morning. Each replay starts empty at midnight on September 5, admits a full day of warm-up arrivals, and carries its own queues across all three measured days. Each policy sees the same arrivals at their recorded seconds. Ties follow source name and original file order.

| Submission day | Auction jobs | Corona / Tioga / Tuolumne sources | Other attempts that ran | Largest 30-second batch of auction arrivals |
|---|---:|---:|---:|---:|
| Sept 5, warm-up | 99 | 26 / 2 / 71 | 75 | 50 |
| Sept 6 | 1,793 | 49 / 24 / 1,720 | 733 | 72 |
| Sept 7 | 1,488 | 72 / 11 / 1,405 | 464 | 67 |
| Sept 8 | 1,942 | 116 / 126 / 1,700 | 1,279 | 121 |

The auction cohort contains all 5,223 cleaned, successfully completed source jobs from 139 site-scoped user IDs. Of 8,621 recorded submissions on the three measured days, the existing cleaning rule drops 861 with no start and 61 with no node count. The other 2,476 usable attempts comprise 1,262 failed, 742 timed-out and 472 cancelled after starting. They account for 33,803 of the 49,955 observed node-hours. The loaded replay submits each of these attempts to its recorded site's native queue at its original submission time, ahead of same-second federation admissions. It occupies its recorded width for its observed duration and receives no user-value score. Only background arrivals up to the decision time enter the forecast. The second replay omits this load. Both condition bidder eligibility on historical success, a split used to avoid assigning successful-completion value to failed attempts.

## Results with local work present

Each row scores the same 5,223 submissions under eight draws of user patience. Utility includes zero for unplaced jobs. Turnaround is a job-weighted mean over completions in that row. The window policies below remove permanently unaffordable jobs before selecting the prefix.

The switch column compares individual and population patience under the same placement rule. Its denominator is the number of job-and-draw pairs completed in both replays. A switch means the two replays assigned different initial platforms. [Placement equations](guaranteed_placement.md#three-placement-rules) · [Paired counts](../results/trace_timing_background/paired.csv)

| Placement policy | Patience used for placement | Net credits per submission | Completed | Mean turnaround | Switched vs. population among common completions |
|---|---|---:|---:|---:|---:|
| Recorded source, immediate submission | None | 9.703 | 100% | 524.4 min | Fixed route |
| Immediate dispatch | Population curve | 9.990 | 100% | 338.2 min | Reference |
| Sequential placement, 30 s | Population curve | 9.967 | 100% | 348.1 min | Reference |
| Repeated matching, 30 s | Population curve | 7.813 | 100% | 538.9 min | Reference |
| Joint placement, 30 s | Population curve | 9.973 | 100% | 350.5 min | Reference |
| Immediate personalized dispatch | Individual | **10.873** | 82.08% | 102.9 min | 52.44% (17,983 / 34,295) |
| Sequential placement, 30 s | Individual | 10.830 | 81.48% | 113.1 min | 53.05% (18,061 / 34,046) |
| Repeated matching, 30 s | Individual | 10.086 | 79.69% | 115.2 min | 48.38% (16,107 / 33,296) |
| Joint placement, 30 s | Individual | **10.842** | 81.45% | 112.9 min | **52.05%** (17,715 / 34,033) |

**What federation bought at full coverage.** Joint placement with population patience cut mean simulated turnaround by **33.2%** and raised net utility by **2.8%** relative to returning each job to its source. Immediate dispatch also beat source routing at full coverage. Repeated matching took 538.9 minutes on average, longer than the 524.4-minute source baseline. All four population policies completed exactly the same jobs on the same modeled shares. The choice of placement rule mattered even with admissions held constant. [Source routing](../results/trace_timing_background/source_routes.csv) · [Policy measurements](../results/trace_timing_background/runs.csv)

**What individual patience bought.** Of 41,784 job-and-draw pairs, joint placement with individual patience completed 34,033. Of those, **17,715 changed destination** compared with the population policy, and common completions finished **100.6 minutes earlier on average**. The 0.870-credit gain per submission splits into 0.438 from jobs served only by the population policy and 0.431 from changes to common completions. This is an accounting decomposition. The second part includes queue relief from serving fewer jobs as well as changed routes. Twenty-four personalized placements finished with negative realized net utility. The allocator scores the group sum using forecasts that exclude subsequent arrivals. [Paired outcomes](../results/trace_timing_background/paired.csv)

**What batching bought.** With individual patience, joint placement gained 0.0121 credits per submission (0.11%) over sequential placement on the same 30-second clock and gained 0.7561 (7.50%) over the team's repeated matching. Immediate dispatch earned 0.0307 more than joint placement on average, completed 262 more job-and-draw pairs and finished common jobs 9.5 minutes earlier. Joint placement beat immediate dispatch on utility in three of eight draws, same-clock sequential in seven, and repeated matching in all eight. Repeated matching can send a job to a costly site for a positive gain in the current pass even when several jobs would earn more using the same site. The joint solver used its large-window heuristic on 8,384 of 38,457 nonempty personalized calls during the three measured days (21.8%).

**Why the original rule stalls.** If the first 32 jobs have all decayed below every tariff, retaining them leaves every subsequent arrival outside the prefix even as machines free up. With individual patience and the original prefix, all three window policies completed only 2,368 of 41,784 job-and-draw pairs (5.67%). For joint placement, every candidate was already permanently unaffordable on 68,638 of 69,120 measured calls. Removing expired jobs before taking the prefix raised joint coverage to 81.45%. Population-patience coverage stayed at 100% under both prefix rules.

**Variation.** Pooling draws within each submission day gives joint personalization gains of approximately 6.8%, 10.4% and 9.9% on September 6, 7 and 8, respectively. Across the eight draws on the same 72 hours, the utility gain ranged from 4.92% to 33.85%. Rerouting among common completions ranged from 46.49% to 55.78%. The pooled gain is 8.72%. The three days share queue history. The eight draws measure sensitivity to assumed user preferences on this one workload. The previous synthetic burst study saw +3.1% user utility and 23.45% rerouting. [Synthetic comparison](timing_study.md)

## Assumptions and accounting

- Observed inputs are submission time, node count, source machine, user pseudonym, outcome and duration on the source. All three machines expose half the nodes in their repository profiles, giving Corona 60, Tioga 16 and Tuolumne 576 nodes. All scored jobs fit at least one share. Local queues accept multiple jobs and run DR_EVT FCFS/EASY.
- All jobs use the public CPU speed ratios because hardware requirements and alternative runtimes are unobserved. The reference duration is the source runtime multiplied by the source speed, rounded down to an integer second. The importer checks that converting back through the source profile recovers the measured duration of every auction and background job. The timing study uses that known duration as the requested limit. The posted charge uses unrounded speed-adjusted hours. Tariffs are 1.50, 2.70 and 0.19 credits per local node-hour for Corona, Tioga and Tuolumne, respectively.
- Each job has one base value shared across sites, drawn once at 6–10 credits per reference node-hour. Each of eight seeds independently assigns one patience half-life to each site-scoped user, with equal probability of 3 minutes, 10 minutes, 2 hours or infinity. Both arms are evaluated against the same user draws. The population policy sees the same job base values and the population distribution of patience. It can reuse its route decisions across seeds. User utility is the time-discounted value at native completion minus the posted charge. An unplaced job contributes zero to utility per submission. Turnaround runs from original submission to native completion. Admissions close 30 minutes after the last auction arrival, then every admitted job drains. Each day is attributed by submission, including jobs that finish on a later day.
- Joint placement enumerates up to 4,096 possible assignments, including deferral. Above that threshold it uses improving single-job moves. All comparisons use posted tariffs and truthful simulated reports. The replay treats each clearing as instantaneous in simulated time. Online clearing latency requires a separate timing measurement.
- The original window inspects the first 32 waiting jobs and retains every deferred job. The alternative removes a job from consideration at the first second when even an immediate start on **every** compatible site would yield reported completion value below its tariff. With fixed tariffs and nonincreasing completion value, such a job can never again cover a charge. Previously submitted jobs still appear in every outcome denominator. All three window policies are evaluated with both rules. Immediate dispatch considers every waiting job at arrival events and ticks, so removing permanently refused jobs gives the same placements as retrying them singly.
- The source-routing control sends every auction job to its recorded site on arrival and charges that site's tariff. Its queues use the same shares, scheduler, duration assumptions and background as the other policies. Its turnaround is simulated. The last recorded submissions are followed only by a drain, so placements near the right edge see fewer subsequent arrivals.

## What the price and duration assumptions imply

At zero queue wait, each of the 36,631 affordable job-and-patience pairs chose Tuolumne. The remaining 5,153 of 41,784 pairs could never cover any tariff even if service started at submission. For the same reference work, Corona is both slower and more expensive than Tuolumne in this CPU model. Tioga is about 14% faster, but charges 1.69 credits per reference node-hour against Tuolumne's 0.136. With continuous runtimes, that speed advantage can preserve at most 4.75 percentage points of an exponentially decaying base value at zero wait. Even at 10 credits of base value per reference node-hour, the largest gain is about 0.47 credits against a 1.56-credit premium. The observed job-by-job count uses the simulator's integer runtimes.

Queue differences therefore supply the reason to send a consenting job elsewhere in this model. The experiment without background load illustrates the consequence. The joint rule with individual patience sent **every admitted job** to Tuolumne. Personalization raised net utility by **3.00%**, but only **56 of 36,609** common completions changed site across the eight draws. Of 5,175 job-and-draw pairs the individual rule left unplaced, 5,153 were already unaffordable at submission. About 86% of the gain in credits came from jobs that only the population rule served. [No-background measurements](../results/trace_timing/runs.csv) · [Paired changes](../results/trace_timing/paired.csv)

## Follow-up with guaranteed placement

The follow-up guaranteed service to every enrolled job at its posted tariff. Every routing policy placed the same 5,223 jobs exactly once alongside the same 2,476 local attempts. Under joint placement, using individual patience raised mean realized surplus from **9.975 to 10.369 credits per job (+3.95%)**. The federation chose a different destination in **18,253 of 41,784 paired placements (43.68%)**. Mean enrolled turnaround rose from **351.1 to 393.2 minutes**, and mean local queue wait rose from **489.4 to 513.6 minutes**. These changes measure the effects of choosing queues with participation held fixed. [Guaranteed-placement results](guaranteed_placement.md)

With individual patience, immediate dispatch earned **10.368 credits per job**. Joint placement gained **0.016%** over it on the same workload. Repeated matching earned **9.538 credits per job** and finished jobs **47.5 minutes sooner** on average than joint placement. That tradeoff matters when choosing between an objective based on user surplus and one based on turnaround. [Per-policy measurements](../results/guaranteed/runs.csv)

**Where and why jobs switched.** Under joint placement, 9,905 placements moved from Corona or Tioga to cheaper Tuolumne, and 4,283 moved away from Tuolumne. A switch compares the initial destination in two replays of the same arrival. For one two-node job, the original queues offered completion in 784 minutes on Tuolumne for 1.50 credits or 209 minutes on Tioga for 18.77. The population curve chose Tuolumne. The user's two-hour value half-life made Tioga worth the premium. Across all 18,253 switches, 11,093 destinations were reproduced by changing just the current reports, 3,369 by changing just the prior queue history, 2,139 by either change independently, and 1,652 only by both changes together. These four counts are mutually exclusive. [Platform-to-platform counts, fixed-queue comparisons and worked examples](guaranteed_placement.md#how-the-federation-chooses-a-different-platform)

### Protocol for the follow-up

The first replay allowed users to decline service. Even its common completers faced different queues because one arm admitted 7,751 more job-and-draw pairs. The follow-up used the following service contract to hold participation fixed.

1. **Fix participation before routing.** Use the same 5,223 compatible jobs in every arm. Model enrollment as agreement to run once on a compatible site at its posted tariff. This is a counterfactual service contract. A job can finish with negative realized surplus, which should be reported. Preserve the original arrivals, warm-up, local load, prices, base values and paired user draws.
2. **Clear each selected batch completely.** In repeated matching, maximize the same total score subject to placing at least one compatible pair per pass. An otherwise empty pass with strictly negative offers assigns the least-negative pair. Update the queues and repeat at the same timestamp. With at least one compatible site per job and unlimited queue entry, each pass shrinks the prefix until it is empty. For joint placement, require one compatible destination per job and initialize any large-window heuristic with a complete feasible assignment. For immediate and window-sequential dispatch, choose the best compatible site for each arrival even when all scores are negative. Keep the 32-job prefix and 30-second clock for the window policies. Continue ticking after the last arrival until the federation pool is empty, then drain the native queues. The source-routing comparison already implements full participation.
3. **Read the result at job and system level.** Run each routing rule with individual and population patience. Require the same job IDs to complete in every arm and drain all admitted work. At job level, compare route, turnaround, charge and realized surplus on paired jobs, broken down by patience. At system level, compare total tariff revenue, mean and p95 turnaround, and the wait imposed on the local background jobs. Use joint versus window-sequential to test coordination on the same clock, and joint versus immediate to test whether that coordination pays for batching.

## Reproduce

Run from the repository root with the three pseudonymized source CSVs available under `experimental/federated_market/lc_traces`.

```sh
export PYTHONPATH=install/lib/python:experimental
experimental/federated_market/.venv/bin/python -B -m federated_market_new.trace_timing \
  --background --seeds 8 --out /tmp/trace-timing-loaded
experimental/federated_market/.venv/bin/python -B -m federated_market_new.trace_timing \
  --seeds 8 --out /tmp/trace-timing-bidders
experimental/federated_market/.venv/bin/python -B -m unittest discover -s experimental/federated_market_new
```

The aggregate tables contain sums by submission day, patience seed and routing policy. Divide net utility by submissions and turnaround by completions. The paired tables give the joint outcome for each day's common completions, reroutes and completions unique to either arm. Solver calls are counted by decision day. The native forecast regression checks current-state reconstruction against full native history, including queues with backfill. [Replay code](../studies/trace_timing.py) · [Forecast and expiry tests](../tests/test_trace_timing.py) · [Prior synthetic comparison](timing_study.md)
