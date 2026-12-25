# Who gets the earlier finish in a two-job window?

In 71 of 409 windows, both jobs preferred an outcome that no joint placement could give them simultaneously. Choosing by patience changed who received the early finish in six of those 71. Across all 818 jobs, maximizing combined completion utility raised the mean score from 96.567% to 96.624%. Both rules met all 262 hard deadlines that any feasible placement could meet. [Per-window results](../results/two_job_windows/windows.csv) · [Summary](../results/two_job_windows/summary.csv)

## Experiment

We used the saved 10,000-job day with 150 Tuolumne nodes, 22 Corona, 290 Dane, 6 Matrix and 6 Tioga. We selected every 30-second window with exactly two arrivals, including arrivals on the closing second. The pair accounts for all the arrivals between the previous clearing and this one. The remaining 9,182 jobs supplied queue history whenever they preceded an evaluated window. [Population](../populations/three_curves_10000_posted_rate/jobs.csv) · [Base-dispatcher history](../results/posted_rate_dispatch_10000/placements.csv)

For each window, we replayed all preceding arrivals at their archived base-dispatcher destinations and timestamps, then saved the native state before either member of the pair entered a queue. For each candidate, a scheduler copy advanced to the window close, admitted its assigned jobs and drained with their modeled runtimes and enforced limits. Each platform retained its local FCFS/EASY scheduling. Two jobs sent to the same site entered together in their original arrival order. We also evaluated each job alone from that same state to measure its earliest attainable solo finish. Each completion time was measured from the job's original arrival, including its time in the window. Counterfactual outcomes for a pair assumed no subsequent arrivals and never changed the following window's starting state. [Study driver](../studies/two_job_windows.py)

We enumerated 7,799 compatible destination pairs. One rule minimized summed turnaround. The other maximized the sum of the two jobs' normalized completion utilities. A linear job retained max(0, 1 − T/β), an exponential job retained exp(−T/β), and a hard-cutoff job retained 1 if T < β and 0 otherwise. T is elapsed completion time and β is the saved patience parameter. For either objective, ties went to the lowest combined execution bill, then shortest combined turnaround, then fixed platform order. Score ties used a tolerance of 10⁻¹² on the sum. Bills used posted core-hour tariffs. [Every feasible placement and both selections](../results/two_job_windows/routes.csv)

## Results

| Metric | Minimum total turnaround | Maximum combined utility |
|---|---:|---:|
| Mean turnaround per job | 84.27 min | 112.59 min |
| Mean completion utility | 96.567% | 96.624% |
| Mean posted bill per job | 7.207 credits | 6.793 credits |
| Hard deadlines met | 262 of 264 | 262 of 264 |

- **148 windows had scarce early finishes.** In these windows no assignment delivered both jobs' solo-best times at once. In 147, either job could get its solo-best time, depending on the placement. The minimum unavoidable delay exceeded five minutes in 42 windows.
- **71 windows had conflicting time preferences.** Each job could achieve its best available score on some assignment, but the two individual best scores could not coexist. In 65 of these windows, minimum turnaround already maximized combined utility. In the other six, utility-based placement gave the earlier finish to the other job.
- **172 windows changed destinations.** Only 27 strictly improved combined utility. Six involved conflicting best scores, and in the other 21 the earlier-finish benefit could be given to a job without reducing its partner's score. The remaining 145 route changes preserved combined utility and reduced the bill. Neither of the two missed hard deadlines could be met individually on any enumerated route.

The price tie-break explains much of the 28.32-minute mean turnaround increase. As a check using the existing placement table, taking the *fastest* of the maximum-utility placements in each window delivered the same score with only 1.62 additional minutes per job over the turnaround optimum. Its mean bill was 7.191 credits.

## One contested finish

At 05:56:30, two one-node jobs with linear patience curves both had their earliest finish on Matrix. The first job had a 39.86-hour patience parameter and the second had 6.93 hours. The fastest joint plan sent both to Matrix. Sending the more patient job to Tuolumne freed the early Matrix finish for the second job.

| Joint placement | More patient job | Less patient job | Combined posted bill |
|---|---:|---:|---:|
| Both on Matrix | 202.8 min, 91.52% retained | 385.7 min, 7.17% retained | 41.44 credits |
| Tuolumne / Matrix | 387.4 min, 83.80% retained | 226.6 min, 45.46% retained | 25.86 credits |

The second job gained 38.29 percentage points of completion utility and the first gave up 7.72. This one pair accounted for 66% of the total score improvement in the study.

## Implication for an auction

The candidate good is the improvement from an attainable fallback finish to an earlier finish on a competing route. The 71 conflicting pairs identify windows in which the federation would need to trade one user's normalized score against another's to deliver each one's preferred outcome. The six changed recipients identify where the measured preferences actually reversed the turnaround rule's choice. The experiment used assigned patience and posted execution prices. It supplies no bids, monetary values for those improvements or evidence about auction revenue or truthful reporting.

These controlled pairs cover 8.18% of one constructed day's jobs. Outcomes are local to the archived queue prefix and the pair. Testing subsequent arrivals, other days or larger groups would answer a different question about system-wide effects. The instrumented replay reproduced starts, finishes and bills for all 10,000 archived base placements. An independent full-history native replay at seven windows, including the example above, matched every completion time across their 141 candidate placements.

## Reproduce

From the repository root with the native simulator's Python environment, run

```sh
PYTHONPATH=install/lib/python:experimental python -B -m federated_market_new.studies.two_job_windows
```
