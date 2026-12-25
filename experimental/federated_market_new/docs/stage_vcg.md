# VCG for one round of queue admissions

A round sells the right to enter a platform's native queue. At a 30-second clearing, a platform can receive one job in the first matching pass and another in the next pass at the same timestamp. The native scheduler controls execution. The team's fixed-stage model is a maximum-weight bipartite matching with a Clarke pivot payment for every winner.

The utility study fixes guaranteed admission, tariff-adjusted scores and signed stage-pivot billing. The following derivation also covers the earlier gross-value and optional-admission experiments. [Locked reference auction](reference_auction.md)

## What is held fixed in the archived study

The scalar value in this derivation is the input used in the recorded runs. The same matching and pivot formulas accept site-specific edge values obtained from per-machine rate bids and a patience curve. [December 15 rate-based model](2026-12-15_repeated_matching.md)

For each job in the current prefix, the federation asks each compatible platform when that job would start if admitted next. The public forecast of time from original submission to completion, in hours, is `T_jk = (forecast_start + duration_jk - submit_j) / 3600`. A job reports its value for immediate completion and its decay rate. Its forecast gross value on that edge is `v_jk = a_j exp(-lambda_j T_jk)`. Hardware, width and durations are public. Current forecasts exclude subsequent arrivals.

Write `c_jk` for the public cost in the allocation objective. The note specifies gross completion value, so its direct implementation sets `c_jk = 0`. The previous stream experiment used the platform's posted compute charge as `c_jk`, namely its rate per node-hour times the job's width and speed-adjusted requested hours. That is an operator choice. If a tariff is an internal transfer, subtracting it amounts to a different objective from maximizing total user value. The simulator supports both conventions.

1. Freeze the edge weights `w_jk = v_jk - c_jk`. Maximize their sum over compatible matchings. A job and a platform each appear at most once. An unmatched job contributes zero in this pass. Write `W` for the winning sum.
2. For each winner `j` on platform `k`, remove its row. Rematch everyone else over **all** platforms using the frozen weights. Write `W_without_j` for that optimum.
3. Charge the winner `P_j = c_jk + W_without_j - (W - w_jk)`. The expression in the middle compares what others can attain without the winner to what they receive with it. The compute charge is already included once in this total bill. A job unassigned in this pass owes zero for it.
4. Commit all winning queue entries and their bills. Refresh the queue forecasts and repeat on the remaining prefix at the same timestamp. A pass takes one matching solve plus one per winner, with one native forecast per compatible edge. With three platforms, even a 32-job prefix needs at most four matching solves for that pass. Repricing uses the saved matrix. [Implementation](../completion.py) · [Queue handoff and billing](../market.py)

## A hand-worked pass

Both platforms charge two credits for each compatible job in this example. The table gives gross completion values. Flex's value halves each hour, from 24 at submission to 12 after one hour on A or 6 after two hours on B.

| Job | Platform A | Platform B |
|---|---:|---:|
| Local | 11 | Incompatible |
| Flex | 12 | 6 |
| Backup | Incompatible | 4 |

Using the tariff as public cost, Local on A and Flex on B yield `(11 − 2) + (6 − 2) = 13`. Giving A to Flex and B to Backup yields 12. Local wins A even though Flex values A more highly, because Flex also values B.

| Winner | Best assignment without this winner | Other jobs' net value without / with winner | Total bill |
|---|---|---:|---:|
| Local on A | Flex on A, Backup on B | 12 / 4 | 2 + 8 = **10** |
| Flex on B | Local on A, Backup on B | 11 / 9 | 2 + 2 = **4** |

For the note's gross-value objective the same example gives the same bills. Removing Local lets the others earn 16 instead of 6, so Local pays 10. Removing Flex lets the others earn 15 instead of 11, so Flex pays 4. Both counterfactuals fill both platforms here. An uncontested job pays zero under the gross convention and the posted tariff under the cost convention.

Backup owes zero and can participate in the next pass. Looking only at the runner-up on A would miss the value of filling B after Flex moves. The regression test also checks that the two counterfactual solves request no additional queue forecasts. [Test cases](../tests/test_stage_vcg.py)

## The service contract changes the price

With **optional admission**, the optimum can be empty. Removing a winner always leaves the other winning edges feasible, so the displacement premium is nonnegative. With a zero outside option and truthful forecast valuations, each winner's one-pass utility is nonnegative. An uncontested winner pays the public cost, which is zero under the note's gross-value objective.

With **guaranteed placement**, every enrolled job must have a compatible site. The federation must select a nonempty matching while jobs remain in the prefix. The counterfactual applies the same obligation to the remaining jobs. If the removed job was the last one, the counterfactual is empty and its value is zero. Suppose two jobs have net values −1 and −4 on one platform, and the first job's tariff is 2. Serving the first job saves the rest of the system from the compulsory −4 choice in this pass. Its total bill is `2 − 4 = −2`, a payment to the job. The implementation keeps that sign. The last compulsory job can also pay more than its value. These cases matter if the centre promises service, voluntary participation and a tariff floor.

Even the optional auction's incentive result is specific to **one frozen pass**, with one independently controlled job per bidder, fixed forecasts and zero value for losing that pass. Consider two one-hour, one-node jobs with constant completion values 10 and 9. One platform has two free nodes and charges one credit per job. The higher-valued job truthfully wins the first pass and pays 9. If it reports 2 instead, it wins the second pass and pays 1. **Both jobs start at the same second and finish at the same second under both reports.** The simulator reproduces the eight-credit saving with every other report and timestamp held fixed. The competition comes entirely from offering one admission per platform per pass. On a one-node machine the same deviation buys the discount at the cost of starting second. [Native-queue regression test](../tests/test_stage_vcg.py)

Under the note's zero-cost convention the same two reports produce bills of 9 and 0, again with identical execution times. The single-pass truthfulness guarantee therefore stops at the first opportunity to re-enter. Later arrivals can also make realized completion value differ from the forecast used for pricing.

In the recorded-stream follow-up, seven sampled jobs improved their realized utility under stage VCG while keeping the same platform, start, and finish. One cut its bill by 6.500 credits by reporting half its value and winning the fifth pass instead of the third. [Sample design, paired report changes, and realized gains](unilateral_reports.md)

## Recorded-stream comparison

The replay uses September 5, 2026 for warm-up and measures September 6–8 on Corona, Tioga and Tuolumne. It preserves submissions, node requests and source durations, with 5,223 enrolled jobs and 2,476 background attempts during measurement. Each platform exposes half its nodes. The federation takes prefixes of up to 32. Values, alternative-platform durations, tariffs and the eight seeded draws of user patience are modeled. The eight draws reuse the same arrivals. [Stream construction](../replay/recorded.py) · [Prior full-service study](guaranteed_placement.md)

For each service rule, objective and draw, the study executes two independent DR_EVT schedules. Both submit identical reports and use the same placement objective. One bills posted tariffs, the other bills the fixed-stage pivot. The runner checks every measured job's placement, admission, start and finish for equality, including which jobs are still unassigned at cutoff. For guaranteed placement it also checks every measured local wait. User surplus uses realized completion value less the actual bill, in credits. An unserved job contributes zero. [Comparison runner](../studies/stage_vcg_study.py)

**Team note, gross value and guaranteed placement.** All 5,223 jobs were placed in each of the eight draws. Of the 41,784 measured job-and-draw outcomes, 20,515 (49.1%) paid more than $10^{-9}$ credits and none received money. Pivot receipts averaged **24,631 credits per three-day replay**, ranging from 8,073 to 49,740 across patience draws. Applying posted tariffs to those same routes would collect 18,053 credits per replay on average. Every enrolled job kept its destination, start and finish under the paired bills. The payments measure competition for queue admissions in a pass, which can arise even on an idle platform. [Gross-value results by draw](../results/stage_vcg/gross.csv)

**Earlier objective, completion value less the posted tariff.** Both posted-price controls reproduced the prior completed counts, receipts and realized user surplus for each seed. The table pools job-and-draw outcomes. Price percentages use completed jobs as their denominator and a tolerance of $10^{-9}$ credits. Receipts are mean credits per three-day replay. Surplus is mean credits per enrolled job, including unplaced jobs. [Tariff-objective results by draw](../results/stage_vcg/tariff.csv)

| Service rule | Completed out of 41,784 | Mean turnaround among completions (min) | Above tariff | Below tariff | Negative total bill | Receipts, posted → VCG | User surplus, posted → VCG |
|---|---:|---:|---:|---:|---:|---:|---:|
| Optional admission | 33,296 | 115.2 | 70.6% | 0% | 0% | 5,870 → 28,219 | 10.09 → 5.81 |
| Guaranteed placement | 41,784 | 345.7 | 53.7% | 17.9% | 14.2% | 7,998 → 29,145 | 9.54 → 5.49 |

Requiring a nonempty pass produced **5,927 payments to jobs**. Those negative bills are included in the reported receipts. Under both service rules, each additional credit of receipts reduced aggregate user surplus by one credit because the reports and execution times were identical. Users' responses to the new prices could change both routes and receipts.

### Turnaround and queue wait

Turnaround runs from the user's original submission to native completion. It includes time waiting at the federation, time waiting in the assigned platform's queue, and execution. Local wait runs from submission to execution start for the background attempts at their recorded sites. The guaranteed comparison pools 41,784 enrolled job-and-draw outcomes and 19,808 local attempt-and-draw outcomes. The p95 uses the nearest rank over the pooled outcomes. A platform switch compares individual and population patience under the same placement objective.

All time columns below are in minutes. Bills and realized user surplus are mean credits per enrolled job. The eight individual-patience draws served the same 5,223 enrolled jobs and 2,476 local attempts each. Both VCG objectives reproduced the earlier receipts and realized surplus for every draw. [VCG timings and switch counts](../results/stage_vcg/timing.csv) · [Posted-price control timings](../results/guaranteed/runs.csv) · [Control switch counts](../results/guaranteed/paired.csv)

| Placement rule and objective | Billing | Mean turnaround | P95 turnaround | Mean local wait | Mean bill | Mean user surplus | Switched with individual patience |
|---|---|---:|---:|---:|---:|---:|---:|
| Recorded source | Posted | 524.4 | 1,876.2 | 538.0 | 0.916 | 9.703 | Fixed |
| Immediate single | Posted | 391.8 | 1,907.5 | 515.1 | 0.952 | 10.368 | 42.99% |
| Single within a window | Posted | 391.7 | 1,920.7 | 512.3 | 0.946 | 10.357 | 44.69% |
| Joint placement | Posted | 393.2 | 1,920.7 | 513.6 | 0.940 | 10.369 | 43.68% |
| Repeated matching, tariff score | Posted | 345.7 | 1,746.6 | 467.6 | 1.531 | 9.538 | 51.80% |
| Repeated matching, tariff score | VCG | 345.7 | 1,746.6 | 467.6 | 5.580 | 5.489 | 51.80% |
| Repeated matching, gross value | Posted | 837.1 | 4,013.6 | 422.5 | 3.456 | 7.018 | 52.08% |
| Repeated matching, gross value | VCG | 837.1 | 4,013.6 | 422.5 | 4.716 | 5.759 | 52.08% |

| VCG allocation objective | Median turnaround (min) | Mean federation wait (min) | Mean native queue wait (min) | Mean execution (min) | Negative realized surplus |
|---|---:|---:|---:|---:|---:|
| Completion value less tariff | 29.6 | 0.41 | 252.9 | 92.3 | 8.62% |
| Gross completion value | 171.2 | 0.41 | 739.2 | 97.5 | 1.03% |

Gross-value matching added 491.4 minutes to mean enrolled turnaround relative to tariff-adjusted matching. Waiting inside the assigned platform accounted for 486.3 minutes of that difference (98.9%). Execution accounted for the other 5.2 minutes. Over the same comparison, background attempts spent 45.0 fewer minutes waiting on average. Within either allocation objective, switching from posted to VCG billing preserved every enrolled job's timestamps and destination. [Replay and timing definitions](../studies/stage_vcg_timing.py)

The whole-window joint pricing pilot used short synthetic jobs. In its four-job bursts, individually scored joint placement completed 1,531 of 1,536 submissions with a mean turnaround of 275.7 **seconds**. The pilot billed posted tariffs and calculated whole-window premiums separately. [Synthetic pilot](timing_study.md)

### Reproduction

Use the [package environment and recorded inputs](../README.md#setup). The billing comparisons cover both service rules for the tariff objective and guaranteed placement for the team's gross-value objective. The timing run collects native timestamps under both guaranteed-placement VCG variants. It also runs each objective once using population patience to measure the effect of revealing the individual draw on the initial destination.

```sh
export OPENBLAS_NUM_THREADS=1
python -B -m federated_market_new.stage_vcg_study \
  --out /tmp/stage_vcg/tariff.csv
python -B -m federated_market_new.stage_vcg_study \
  --stage-cost zero --service guaranteed --workers 2 \
  --out /tmp/stage_vcg/gross.csv
python -B -m federated_market_new.stage_vcg_timing \
  --out /tmp/stage_vcg/timing.csv
python -B -m unittest discover \
  -s federated_market_new.tests
```
