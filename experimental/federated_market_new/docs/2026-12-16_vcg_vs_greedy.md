# Exact window VCG versus greedy queue placement

**December 16, 2026.** Give each mechanism the same machine-specific rate bids, patience reports, queue state and runtime predictions. Compare where jobs go and what they pay. Exact VCG is a truthful benchmark for a single closed window under the valuation assumptions below. The repeated mechanism makes an exact decision in each pass and commits that decision before the next pass.

## The common input

On an acceptable platform $k$, job $j$ reports an undiscounted bid rate $b_{jk}$ in credits per node-hour. Let $Q_{jk}$ be the platform-specific requested node-hours and $r_k$ the public tariff rate in the same unit. For a proposed placement $x$, $T_j(x)$ runs from the job's original submission through any federation wait, native queue wait and execution. Let $k=x_j$ be its destination and $h_j$ its reported patience half-life. The reported value and the tariff-adjusted score are

$$
v_j(x)=b_{jk}Q_{jk}2^{-T_j(x)/h_j},
\qquad
w_j(x)=v_j(x)-r_k Q_{jk}.
$$

Only compute hours enter $Q_{jk}$. Queue time matters because of its effect on completion. Every method in this comparison uses the tariff as a public cost in the placement objective. It is also possible to test a gross-value objective by setting that cost term to zero throughout allocation and pivot pricing. [Rate bid convention](2026-12-15_repeated_matching.md)

## What earns the truthfulness claim

Fix the public queue snapshot, the eligible jobs and platforms, and a report-independent set of feasible complete placements. Specify whether the federation can reorder same-window submissions at a site. For each placement $x$, the native scheduler forecasts finishes, which may depend on all jobs routed there. Select a maximizer $x^*$ of $W(x)=\sum_jw_j(x)$. For each job $j$, compute the exact optimum $W_{-j}$ without it on the same snapshot. Its total pivot bill on $k=x^*_j$ is

$$
P_j=r_kQ_{jk}+W_{-j}-\sum_{i\ne j}w_i(x^*).
$$

The last sum uses the other jobs' finishes **with** the winner present. When $j$ reports truthfully, its utility equals the chosen total score evaluated with its true valuation and rivals' fixed reports, minus $W_{-j}$. That last term is independent of $j$'s report. Exact maximization therefore makes truthful reporting of its rate vector and patience a weakly dominant strategy for one independently bidding job with quasilinear utility in this static forecast model. A report-independent restriction such as FIFO within each site can still support this result if the solver optimizes exactly over the restricted set.

A pass-level pivot prices the pass assuming zero value for deferral within that pass. A job that loses can enter the next pass at the same timestamp, so its actual continuation value can be positive. A job in an existing native-queue test cuts its bill from 9 credits to 1 by bidding lower and winning the later pass with an identical finish. The one-window truthfulness result also needs a valuation model appropriate to the forecasts. Unexpected later arrivals, multiple jobs controlled by one bidder, hard budgets, and strategic entry across windows raise separate questions. Guaranteed placement by itself supplies no individual-rationality or hard-cap guarantee. [Recorded incentive study and two-job counterexample](stage_vcg.md)

## A native two-job pilot

One window clears at time zero. A has one free node. B's single node is running local work for the next hour. Both enrolled jobs request one node for one hour. Each platform charges one credit per node-hour. The patient job can run on A or B and bids 10 on A and 4 on B with flat patience. The urgent job needs A's accelerator and bids 81 credits per node-hour. Its reported decay gives it 9 credits of value at a one-hour finish and 1 credit at a two-hour finish. The patient job is first in the public input order.

| Placement and payment | Patient destination / finish | Urgent destination / finish | Total gross value | Patient bill | Urgent bill |
|---|---|---|---:|---:|---:|
| One job at a time in input order, posted | A / 1 h | A / 2 h | 11 | 1 | 1 |
| Repeated matching, posted | B / 2 h | A / 1 h | 13 | 1 | 1 |
| Repeated matching, pass pivot | B / 2 h | A / 1 h | 13 | 1 | 7 |
| Exact whole-window VCG, FIFO within each site | B / 2 h | A / 1 h | 13 | 1 | 7 |
| Exact whole-window VCG, either entry order | A / 2 h | A / 1 h | 19 | 1 | 1 |

The greedy policy gives A to the first job. Repeated matching places both jobs in its first pass, sending the patient job to B and keeping A for the urgent job. At pass prices the urgent job pays 7 because the patient job's value on B is six credits lower than it could get on A without the urgent job. Exact whole-window VCG with either entry order can send both to A and admit the urgent job first. The patient job values either finish on A at 10, so the urgent job causes zero loss of value there and pays the one-credit tariff. Every row has 1.5 hours mean turnaround and two credits of public compute cost. The change is in who finishes early, where they run and what they pay.

The exact comparison enumerates every plan for this specific window and checks every candidate native start and finish against its forecast. Against a fixed truthful rival, each job varied its rates independently over half, equal to, and twice its true rates, and varied its patience over three decay rates. None of the 34 unilateral deviations per exact policy improved true utility. This is a check of the calculation on a constructed case. The truthfulness argument is the maximization identity above. The older 5,223-job replay used a common total base value and does not measure this comparison. [Pilot code](../studies/rate_window_vcg.py) · [Archived stream study](stage_vcg.md)

## Next comparison on streams

Use paired arrivals, per-machine rate bids, patience, public eligibility and the same forecast method in every arm. Compare FIFO greedy, repeated matching, and exact joint VCG on tractable windows. Include a posted-bill control on the exact placements to isolate transfers. First fix within-site FIFO for the routing comparison, then give all methods equal rights to reorder jobs. Report admitted and completed jobs, true completion value, bills and user surplus, enrolled turnaround, local wait, solve time and profitable unilateral deviations. Record which windows were solved exactly and the share of jobs they contain. An optimization heuristic needs its own incentive evaluation. The tariffs, information supplied to the solver, and job's option when it declines service must be common to any claim about allocation quality.

To reproduce the pilot, activate the package's Python 3.12 environment with SciPy installed. Run from the repository root with the native binding on the import path. [Environment setup](../README.md#setup)

```sh
PYTHONPATH=install/lib/python:experimental OPENBLAS_NUM_THREADS=1 python -B \
  -m federated_market_new.studies.rate_window_vcg
```
