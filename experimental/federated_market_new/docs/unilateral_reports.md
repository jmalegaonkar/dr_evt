# Can one job gain by misreporting its patience or value?

A report can change the platform a job enters, the matching pass it wins, and its bill. The experiment asks how often one job can improve its *realized* utility by changing a single field. It compares posted and fixed-stage VCG billing on the same physical placement for each alternative report.

## Replay and sampling

The replay uses the recorded Corona, Tioga and Tuolumne submissions of September 5–8, 2026. The first day warms the queues. The measured three days contain 5,223 enrolled jobs and 2,476 background arrivals that stay on their source platforms. Each platform exposes half its nodes and runs its own FCFS/EASY queue. The federation selects a FIFO prefix of up to 32 every 30 seconds. Each matching pass admits at most one job per platform, maximizing reported completion value less posted tariff, with compulsory progress if all remaining scores are negative. Passes repeat at the same timestamp until all jobs in the prefix enter a native queue. [Stream and platform assumptions](guaranteed_placement.md) · [Matching and pricing](stage_vcg.md)

The truthful completion value is $a_j 2^{-T/h_u}$, where $T$ is realized submission-to-finish time and $h_u$ is the user's half-life in the same units. Infinite half-life gives constant value. The baseline draws half-lives of 3, 10, 120 minutes or infinity by user. Repeated submissions from one user share that true half-life. Each job’s synthetic instantaneous value is a seeded rate between 6 and 10 credits per reference node-hour times its width and reference work-hours. The same instantaneous value applies across compatible sites. Alternative-platform durations use the replay’s modeled site speeds. For each sampled job the menu consists of truthful reporting, each of the three other half-lives with truthful monetary value, and 0.5× or 2× its instantaneous monetary value with truthful patience. Every other submission keeps its original report, even when it belongs to the same user. The same deviation applies in every pass until assignment. Other jobs from that account can experience changed queues. The measured gain belongs to the selected submission.

Before sampling, the truthful replay labels each clearing by the first matching pass. In a **shared preferred site** clearing, at least two of the jobs in the prefix rank the same compatible platform first on forecast completion value minus tariff. Nonpositive scores can still be a job's maximum under compulsory service. Ties follow platform declaration order. In an **unshared** clearing every first choice is distinct, including single-job clearings. All jobs in a clearing inherit its label, even ones preferring a different site. This is competition for a matching seat. Enough physical capacity can exist for both jobs to start at once. The companion study separately checks whether jointly admitting contenders would delay either job on a joint-placement reference history. [Window contention study](window_contention.md)

For each patience draw (seeds 0 and 1), we sample 32 measured jobs uniformly without replacement within each stratum, using the sampling seed 203. The independent sample for the second draw uses the same submission stream. The denominator for a within-stratum rate is the number of sampled job–draw pairs. Population counts in the summary allow weighting strata to estimate a rate for these measured jobs. Within a stratum large arrival bursts contribute more sampled jobs because the unit of interest is a submission.

## Recorded results

The two draws placed 4,164 and 4,175 of the 5,223 measured jobs in a shared-preference clearing. Among the 64 sampled shared-window job–draw pairs, 11 won the first pass and the median winning pass was 5. Before any deviation, 48 paid above the posted tariff under stage VCG and 10 paid below it, including nine negative bills. All 64 sampled unshared targets won the first pass and paid the posted tariff under both billing rules. Every comparison retains the original clearing’s label, including when the alternative report changes a first choice. Job types and queue states can differ across strata, so the comparison across strata measures an association with shared preferences.

Across 128 sampled job–draw pairs we tested 640 single-field deviations. The table gives the best tested gain for each target under each billing rule. Mean gain includes targets for which truth was best. Finish counts refer to targets with a strictly beneficial report. [Per-draw statistics](../results/unilateral_reports/summary.csv) · [Anonymous paired outcomes](../results/unilateral_reports/paired.csv)

| Truthful clearing | Billing | Targets gaining | Mean gain per target (credits) | Median gain among gainers (credits) | Earlier / same / later finish among gainers |
|---|---|---:|---:|---:|---:|
| Shared preferred site | Posted | 37/64 (57.8%) | 0.470 | 0.024 | 22 / 0 / 15 |
| Shared preferred site | Stage VCG | 46/64 (71.9%) | 2.776 | 0.107 | 10 / 7 / 29 |
| Unshared | Posted | 0/64 | 0 | n/a | 0 / 0 / 0 |
| Unshared | Stage VCG | 0/64 | 0 | n/a | 0 / 0 / 0 |

In shared windows, 32 targets benefited under both bills, 14 under VCG alone and five under posted billing alone. For patience-only deviations the counts were 20 posted and 42 VCG. For monetary-only deviations they were 31 and 42, respectively. The two report families overlap. Five posted targets and ten VCG targets gained more than one credit. The largest gains were 13.423 and 60.558 credits. Of the gainers finishing later, the median added time was 1.48 minutes posted and 1.63 minutes under VCG. The longest was 704.18 minutes under both rules. All of these comparisons already charge the job its true utility loss from delay. [Anonymous paired outcomes](../results/unilateral_reports/paired.csv)

Weighting the two strata by their enrolled job counts within each draw and giving the two draws equal weight estimates **46.1%** able to gain under posted billing and **57.4%** under stage VCG on this stream. The corresponding weighted best gains were 0.375 and 2.218 credits per job. These estimates describe one changed submission with truthful rivals and a choice among the five tested alternatives. Sampling uncertainty and the two synthetic patience draws limit the precision. [Stratum sizes and estimates](../results/unilateral_reports/summary.csv)

### Two changes to the bill with identical execution

Seven VCG targets’ best tested report reduced the bill while keeping the platform, native start and finish identical. All seven won a later matching pass within the same 30-second clearing. The two examples below are from draw 1. The sample numbers follow the anonymous output. [Anonymous paired outcomes](../results/unilateral_reports/paired.csv)

- **Shared sample 20** kept its true two-hour half-life and reported half its instantaneous monetary value. It won pass 5 instead of pass 3. The VCG bill fell from 13.443 to the 6.943-credit posted tariff, a 6.500-credit saving. The same physical placement carries that 6.943-credit posted bill under either report.
- **Shared sample 19** had infinite true patience and reported a three-minute half-life, keeping its monetary value. It moved from pass 8 to pass 12. Its VCG bill fell from 49.489 to the 4.269-credit tariff. It gained 45.220 credits with the same execution.

In each example, earlier passes admitted other jobs before the target won. Its priced displacement in that pass was zero. A price computed correctly for a frozen matching can give a job a reason to seek a different pass in the same clearing. [Fixed-stage payment rule](stage_vcg.md)

## How the comparison is scored

For each sampled job and each report the simulator runs the repeated placement rule. Queues, forecasts and later decisions can all change in response. The posted bill is the tariff of the assigned site. The VCG bill uses its frozen-pass counterfactual, including any signed payment induced by guaranteed admission. Under truthful reporting, the published runs for these two draws paid 742 and 803 measured jobs, respectively, through negative bills. Bills do not enter subsequent placement decisions after the job has been admitted. We therefore obtain both bills from the same queue trajectory. Utility for both uses the job's **true** decay and monetary value at its actual finish, including time waiting in the federation and in the native queue. [Published fixed-stage bills](../results/stage_vcg/tariff.csv)

For billing rule $R$, report $b$, realized turnaround $T_b$ and actual bill $P_R(b)$, define $U_R(b)=a_j 2^{-T_b/h_u}-P_R(b)$. The reported gain is $\max_{b\in\text{menu}} U_R(b)-U_R(\text{truth})$. Including the truthful report makes this quantity nonnegative. The best tested report can differ between billing rules. A difference of at most $10^{-9}$ credits counts as a tie. We also report results for patience-only and value-only alternatives. Finish changes compare native timestamps paired by target. A bill-only gain retains the same platform, start and finish, though the job can win a different pass. The results give an ex-post opportunity with knowledge of competing reports and outcomes. A user acting with partial information might realize less. Coordinated changes across the same user's submissions, equilibrium responses, unrestricted reports and transfers outside the modeled intervention remain open.

The runner reuses truthful commitments before a target enters the federation prefix. It recomputes the target's clearing and subsequent decisions after any change to placements. It reuses a forecast only at the same native site, time, admission history and request shape. If two reports produce identical queue commitments through the target’s winning pass, future decisions see the same state and the same remaining reports. The runner can then reuse the physical outcome with the freshly computed bill. Otherwise it follows the target through its native start, when its nonpreemptive runtime fixes its finish. For each seed a schedule-changing report is also independently replayed from the first day through full drain, and its route, pass, start, finish and both bills must agree. Both full replays agreed. The truthful stream totals reproduced the earlier posted and VCG revenues for both draws. Independent truthful replays also reproduced all 256 original target bills used in the paired comparisons. [Runner](../studies/unilateral_reports.py) · [Regression cases](../tests/test_unilateral_reports.py) · [Replay checks](../results/unilateral_reports/truthful.csv) · [Earlier bills](../results/stage_vcg/tariff.csv)

## Monetary underbids and overbids at fixed patience

Write `a` for the job's true gross value for immediate completion and `s` for its monetary bid multiplier. The job reports `s × a` with its true decay rate throughout the clearing. The rate in $V(T)=a e^{-\lambda T}$ is $\lambda=\ln(2)/h$, where $h$ is the half-life and both times use the same unit. Infinite patience gives $h=\infty$ and $\lambda=0$. In the opposite limit $\lambda\to\infty$, every positive completion time gives limiting value zero for any finite monetary report. All replayed jobs have positive durations.

For the target's truthful finish time and bill $(T_1,P_1)$ and its outcome $(T_s,P_s)$ under the changed report, its true utility change is

$$
\Delta U_s=a\big(e^{-\lambda T_s}-e^{-\lambda T_1}\big) - (P_s-P_1).
$$

An infinitely patient job receives the same gross value on every compatible platform in this model. Its gain is exactly the amount it saves on its bill. A lower monetary report shifts its score by the same number of credits on each compatible platform. Its own platform ranking stays fixed, but the matching can give an earlier pass to a rival. The platform or price available to the target in a later pass can change. A hardware requirement limits its eligible platforms. An intrinsic preference for one compatible platform would require platform-specific values, such as $a_{jk}$.

The follow-up replay uses the same 128 sampled job–draw pairs. For each one it tests fixed multipliers of 0.5, 0.75, 1.25 and 2 against truthful reporting. Each comparison changes only the selected job's monetary report. We record the signed change under both billing rules, including losses. A tie means an absolute difference of at most $10^{-9}$ credits. These are 512 unilateral deviations on one three-day stream with two synthetic patience draws. [Runner](../studies/monetary_reports.py) · [Each report and its truthful outcome](../results/monetary_reports/paired.csv) · [Outcomes by patience](../results/monetary_reports/by_patience.csv)

### Infinitely patient jobs

Of the 64 sampled cases from windows with a shared first-choice site, 21 had infinite half-life, three from draw 0 and eighteen from draw 1. Each row below changes the bid of the same 21 cases individually. Mean changes include gains, ties and losses. [By-patience results](../results/monetary_reports/by_patience.csv)

| Monetary report | Posted: better / tied / worse | Mean utility change (credits) | Stage VCG: better / tied / worse | Mean utility change (credits) |
|---|---:|---:|---:|---:|
| 0.50 × true value | 11 / 10 / 0 | +0.945 | 17 / 4 / 0 | +4.013 |
| 0.75 × true value | 12 / 8 / 1 | +0.944 | 17 / 4 / 0 | +3.492 |
| 1.25 × true value | 3 / 15 / 3 | +0.558 | 0 / 6 / 15 | −10.641 |
| 2.00 × true value | 2 / 14 / 5 | −0.250 | 0 / 4 / 17 | −15.207 |

The 11 infinitely patient cases sampled from unshared windows tied truth at every multiplier under both bills. In shared windows individual moves could be large. One patient job's doubled bid moved it from pass 8 to pass 1 with the same destination and finish. Its VCG bill rose from 49.489 to 298.018 credits, accounting for about 78% of the aggregate net utility loss in that table cell. The posted bill stayed at 4.269. The table summarizes unilateral interventions against fixed rivals on these draws. [Anonymous outcomes, draw 1, shared sample 19](../results/monetary_reports/paired.csv)

Two paired observations show why the direction of the bid alone cannot determine the outcome.

- **A higher bid bought a cheaper site.** Shared sample 13 in draw 1 doubled its value report and moved from pass 4 on Corona to pass 1 on Tuolumne. It finished 147 minutes later. The posted bill fell from 0.02125 to 0.00192 credits. The stage VCG bill for those same two placements rose from 0.09868 to 0.12978. Since true completion value was constant, the two bills gave opposite incentives.
- **A lower bid bought a faster, more expensive site.** Shared sample 21 in draw 1 reported 75% of its value. It moved from pass 1 on Tuolumne to pass 7 on Tioga and finished about 26 minutes earlier. Its posted bill rose from 0.00256 to 0.03199 credits. Faster service added zero true value. Under stage VCG its bill instead fell from 0.18479 to 0.13908. [Paired outcomes](../results/monetary_reports/paired.csv)

### Jobs with finite patience

The 43 remaining shared-window cases had half-lives of 3 minutes (5 cases), 10 minutes (26), or 2 hours (12). At a posted tariff, doubling the bid helped 16, tied 19 and hurt 8. Under stage VCG, the same physical placements helped zero, tied 13 and hurt 30. Halving the bid under stage VCG helped 25, tied 15 and hurt 3. Among all 64 unshared cases, no tested monetary multiplier improved either utility, although some finite-patience jobs lost utility. [Results by half-life](../results/monetary_reports/by_patience.csv)

For example, a job with a two-hour half-life doubled its bid and moved from pass 11 to pass 1 on Corona. It finished 38.8 minutes earlier, gaining 0.677 credits of true completion value. Its posted bill stayed at 1.376, so the full gain accrued to the user. Under VCG its bill rose by 1.774 credits, leaving a net loss of 1.096 credits. For any two realized outcomes, the premium a user would willingly pay for earlier completion is $a(e^{-\lambda T_{\rm early}}-e^{-\lambda T_{\rm late}})$. Both finish times and the value scale enter this comparison. [Draw 0, shared sample 2](../results/monetary_reports/paired.csv)

The replay reproduced all 128 prior truthful controls and the earlier best-of-half-or-double count and mean gain in each of the eight draw, window-stratum and billing cells. The signed comparisons also retain reports that made the bidder worse off. [Earlier monetary-only controls](../results/unilateral_reports/summary.csv)

## Reproduction

With the standalone package, native bindings, SciPy and recorded input files available, run the following from the repository root.

```sh
PYTHONPATH=install/lib/python:experimental OPENBLAS_NUM_THREADS=1 python -B \
  -m federated_market_new.studies.unilateral_reports \
  --seeds 2 --workers 2 --per-stratum 32 \
  --out experimental/federated_market_new/results/unilateral_reports
```

To retain each underbid and overbid, run

```sh
PYTHONPATH=install/lib/python:experimental OPENBLAS_NUM_THREADS=1 python -B \
  -m federated_market_new.studies.monetary_reports --workers 4 \
  --out experimental/federated_market_new/results/monetary_reports
```
