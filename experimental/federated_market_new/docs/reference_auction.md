# The reference auction for federated queue placement

**Locked for the utility study, 11 December 2026.** The federation guarantees each enrolled job admission to one compatible platform. It clears a batch by repeated maximum-weight matching, deducts the posted compute tariff when scoring placements, and charges each winner the signed pivot bill from the pass it wins. The posted-price control uses the same allocation rule.

The scalar monetary input below documents the archived December 11 experiment. The paper's December 15 interface takes one bid rate per acceptable machine and converts it to credits using the billable resource-hours there. [Current bid definition and VCG example](2026-12-15_repeated_matching.md)

## What the user agrees to in the archived experiment

A user submits one rigid job. Its width, hardware requirements and platform-specific durations are public inputs to placement. The federation knows each platform's exposed capacity and tariff and can ask its scheduler for a queue forecast. Local submissions enter their home queues and can affect actual starts. Each platform controls the order and execution of the work admitted to it.

The job has a private value $a_j$ for immediate completion on any compatible platform and a private decay rate $\lambda_j$ per hour. It reports $(\hat a_j,\hat\lambda_j)$ once. Compatibility determines its eligible platforms. The federation chooses the destination. Enrollment requires at least one eligible platform and authorizes placement even when the bill exceeds the job's realized value. The monetary report expresses willingness to pay for completion. The centre can issue a credit when the pivot bill is negative.

## One clearing

At time $t$, take the first 32 waiting jobs in submission order, or all waiting jobs if fewer. Ties in submission time retain input order. Leave the rest for the next 30-second tick. Repeat these steps until the selected batch is empty.

1. **Forecast.** For each remaining job $j$ and compatible platform $k$, obtain its predicted start if submitted next to the current queue. Add its public execution duration and subtract the original submission time to obtain forecast turnaround $\hat T_{jk}$ in hours. The forecast uses work already present. It can change after a placement.
2. **Match.** Freeze each edge weight $w_{jk}=\hat a_j e^{-\hat\lambda_j\hat T_{jk}}-C_{jk}$, where $C_{jk}$ is the posted rate times width times speed-adjusted requested hours. Choose a nonempty compatible matching $M$ maximizing $W=\sum_{(j,k)\in M}w_{jk}$. Each job and platform appears at most once per pass. Deferral to the next pass contributes zero. When every feasible edge is negative, the highest-weight edge alone wins. Requiring progress guarantees the batch drains in at most 32 passes.
3. **Price.** For each winner $j$ on $k$, remove its row and rematch the other jobs on the same frozen matrix with the same progress rule. Let $W_{-j}$ be that optimum, or zero when nobody remains. Charge $P_j=C_{jk}+W_{-j}-(W-w_{jk})$. This books the tariff once and prices the effect on other bidders in that pass.
4. **Commit.** Append the winning jobs to their assigned native queues, book each bill once, and remove the winners from the federation pool. Refresh for the next pass at the same $t$. One platform can receive several jobs in a clearing. The local scheduler determines when they start.

The implementation gives SciPy's maximum-weight assignment solver FIFO rows, platform columns in configured order, and one zero-valued deferral column per remaining job. If it returns an empty real matching, the fallback takes the first highest-weight compatible edge in row then column order. Reproducing exact ties in the study uses SciPy 1.18.1. [Clearing loop](../market.py) · [Completion scores](../completion.py) · [Matching and pivot](../matching.py) · [Tariff calculation](../platforms.py)

## A clearing at 09:00

Suppose each placement costs two credits. Local can use only A and values its forecast completion there at 11. Flex values A at 12 and B at 6. Backup can use only B and values it at 4. Pass 1 sends Local to A and Flex to B, for a total score of 13. Sending Flex to A and Backup to B scores 12. Without Local, the others could earn 12 instead of 4, so Local pays $2+12-4=10$. Without Flex, Local and Backup could earn 11 instead of 9, so Flex pays $2+11-9=4$. Backup enters B in pass 2, still at 09:00. As the sole remaining job, it pays two. The posted control sends all three to the same destinations at the same tick and charges two apiece.

## What an experiment measures

Each enrolled job's realized utility is $U_j=a_j e^{-\lambda_j T_j}-P_j$, using its true type and actual turnaround from original submission through native completion. Under posted billing, substitute $C_{jk}$ for $P_j$. Report gross completion value, bill and utility separately. A change of bill on an identical execution is a transfer. Gross value less tariff is the pass's placement objective. Interpreting that tariff as a real operating cost would require additional evidence.

Passes share a timestamp and have different sets of competitors. A job can seek a later pass and obtain the same physical service at a lower bill. Signed transfers, negative realized utility, and profitable unilateral deviations are measurable outcomes of the locked contract. [Single-pass pricing and guarantees](stage_vcg.md) · [Measured underbids and overbids](unilateral_reports.md)

## Run the reference configuration

With the package and native simulator installed, run from the repository root. The bundled example admits both waiting GPU jobs to Corona at second 30. Both start at second 120 when enough nodes become free. [Setup](../README.md#setup) · [Example submissions](../example_jobs.csv)

```sh
python -B -m federated_market_new experimental/federated_market_new/example_jobs.csv \
  --platform corona --platform dane --share 0.1 --until 120 \
  --objective completion --dispatch window-matching --prefix 32 \
  --guaranteed --stage-cost tariff --payment stage-vcg
```
