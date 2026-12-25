# Forecast routing and bidder regret on the shared-range jobs

The replay reads the five-platform bids directly from the saved shared-range
CSV. The 10,000 arrivals keep their hardware requirements, submission times,
platform shares and reported rates. All three policies admit the same 9,822
jobs. The other 178 have no compatible bid that covers the platform floor.
[Input bids and auction outcomes](../results/platform_bid_ranges/shared_range.csv)

## Routing and payment

The auction places one job per platform per pass in descending order of bid
rate, repeats within each 30-second window, and charges each winner its own
rate. The basic dispatcher chooses the affordable platform with the smallest
forecast wait plus runtime at arrival and charges the posted rate. A timing
control runs the same dispatcher sequentially through the auction's FIFO
prefix at each clearing tick. All routes execute in separate native FCFS/EASY
queues. The forecast and simulator share the same modeled execution duration.
The wait estimate uses the live queue snapshot. Each route is also repriced
under the other billing rule with reports and destinations held fixed.

| Routing | Mean total wait (h) | Mean execution (h) | Mean turnaround (h) | Mean gross value | Mean utility at posted rate | Mean utility at own bid |
|---|---:|---:|---:|---:|---:|---:|
| Greedy auction | 38.81 | 0.87 | 39.68 | 55.51 | 51.77 | −18.80 |
| Basic forecast at arrival | 2.20 | 0.87 | 3.07 | 47.30 | 45.40 | −6.82 |
| Basic forecast in the same windows | 2.01 | 0.89 | 2.90 | 47.71 | 45.86 | −7.78 |

Times and credits are averaged over completed jobs on this one constructed
trace day. The auction can route a job to a platform with a higher true rate,
so an earlier finish on another platform need not deliver higher gross credits.
At pay-as-bid prices, the arrival dispatcher improved mean utility by 11.98
credits per job. At posted prices, the auction's routes improved mean utility
by 6.37 relative to the arrival dispatcher. Under the auction's actual
pay-as-bid rule, 6,255 completed jobs had negative realized utility.

## Duration, completion value and bill

Let $s$ be the job's recorded source. The valuation reference is its observed
runtime $d^*_j$ and the billable cores per source node $C_s$.
The trace supplies that runtime and the experiment assigns the hardware mode.
The simulator treats the trace measurement as CPU work on its source.
It multiplies the observed seconds by the source CPU speed and divides by the
destination speed for the job's assigned mode. It rounds up once to a whole
second, with a one-second minimum, and caps execution at the similarly scaled
wall limit. A synthetic GPU job can therefore run for a different duration on
its source platform than the recorded CPU-reference duration.

| Speed relative to the common work unit | Corona | Dane | Matrix | Tioga | Tuolumne |
|---|---:|---:|---:|---:|---:|
| CPU | 1.000 | 0.861 | 2.574 | 1.594 | 1.401 |
| GPU | 1.000 | unavailable | 3.695 | 7.042 | 3.313 |

For elapsed seconds $T$ from submission to actual finish, reference core-hours
$Q^*_j=n_j C_s d^*_j/3600$, true platform rate $v_{jk}$ and the saved
patience time constant $H_j$, the user receives

$$
V_{jk}(T)=v_{jk}Q^*_j\exp((d^*_j-T)/H_j),\qquad U=V_{jk}(T)-P.
$$

This is the normalized exponential with $\lambda_j=d^*_j/H_j$. One extra
patience interval reduces gross value to $1/e$ of its prior level. The bill
uses destination cores and actual execution hours at the applicable rate.
The 10,000 jobs all use this exponential and their saved patience values.
Both rules screen on the rate floor before
dispatch. Negative utility at the eventual finish is possible.

The duration audit checked the CPU or GPU speed formula and wall limit for
all 44,396 compatible job–platform pairs. Exact decimal speed ratios removed
five historical one-second runtime round-ups. Auction destinations and
admission times matched the archived run. Eight finishes moved one second
earlier. [Platform model](../platforms.py)

## What bidder regret measures

Across the 10,000 arrivals, 9,932 could gain by changing their own report
while every rival kept bidding truthfully. The best tested gain averaged
79.35 credits per arrival, with a median of 1.14 and a 95th percentile of
192.30. A same-platform floor bid gave the best tested outcome for 6,064 jobs,
a floor bid on a different platform for 3,691 (including 119 previously
unplaced jobs), and withdrawal for 177. The original report remained best
or tied for 68. For 4,334 jobs, the original platform's floor reduced the bill
with identical placement and finish time.

For each target job, hold every rival bid fixed. Compare its utility at its
truthful bid with withdrawal (zero utility) and with reporting the posted
floor on just one compatible platform. A platform whose truthful rate fell
below cost can be tested by raising the report to the floor. Each outcome is
valued at the original true platform rate. Its bill uses the actual report.

The target's report can change the entire matching in its original window.
Other windows' placements are independent of queue state under raw-bid ranking.
We therefore rebuild the altered window and replay its destination's native
queue, retaining both earlier and subsequent admissions. If the destination
queue order stays identical, the target's finish is already known. A report
whose utility with zero local wait cannot improve on the best tested report
can also be ruled out. Replaying the truthful admission order is a control on
counterfactual finish times.

In the per-job table, `menu_regret_credits` is the largest tested utility gain,
including keeping the original report. This gives a lower bound on regret over
arbitrary bid vectors. `same_destination_and_finish_saving` records the saving
certified when a floor bid preserves the destination's entire admission order.
`auction_regret_lower_bound` includes this saving and withdrawal.
`auction_regret_upper_bound` assumes a bidder could obtain the most valuable
compatible placement with zero local wait at the posted floor.
The separate `auction_forecast_gap_min` column compares the selected site's
predicted time with the fastest eligible forecast just before that matching
pass. Several jobs can prefer the same site on that snapshot.
[Per-job results](../results/shared_range_comparison.csv) ·
[Comparison driver](../studies/shared_range_comparison.py) ·
[Counterfactuals](../studies/shared_range_regret.py)

For example, one Tuolumne job stayed on Tioga when
it offered only Tioga's floor. Its bill fell from 3.35 to 0.35 credits. It
finished 8.84 hours later, losing 0.83 credits of completion value. The
unilateral gain in net utility was 2.17 credits.

## Best possible change to a job's bid vector

On all 10,000 jobs, the exact best-response search in the simulator finds
a profitable deviation for **9,941 jobs**. Mean regret is **79.41 credits**,
median regret **1.15**, and the 95th percentile **192.30**. The 100 jobs with
the largest gains account for 63.4% of total regret. Intermediate rates improve
on the earlier floor-only menu for 51 jobs, bringing the mean up from 79.35.

Fix the rivals' reports and the complete arrival stream. For each job, regret
is its greatest attainable realized utility, including withdrawal at zero
utility, minus its realized utility under the truthful bid vector. The
optimization covers every compatible destination and every admissible rate in
the simulator. Hardware, arrival and duration stay fixed.

Three properties of this auction make the calculation finite.

1. If a reported vector gets a job assigned to site $k$, deleting its other
   bids preserves the complete matching. In each pass before assignment, every
   deleted edge lost. Processing a losing edge has no effect on either job or
   site. After assignment the mechanism already drops the remaining bids.
2. For a bid on $k$ alone, changing the relative order with a rival edge at
   another site swaps two edges with distinct jobs and sites. Those operations
   commute. The only possible changes in a pass come from tying or crossing
   a rival bid on $k$. The same argument applies to the remaining jobs in
   each subsequent pass.
3. Within an ordering region the job gets the same platform, queue order
   and finish, so the cheapest rate in the region maximizes utility. Test the
   floor, every eligible rival rate on the site, and the next representable
   rate above each. Testing equality separately preserves the FIFO tie rule.
   Floating-point rates give a minimum increment in the simulator. With
   continuous real-valued reports, a strict tie break can give a supremum
   approached by ever smaller increments.

Each distinct destination queue sequence is replayed with subsequent arrivals.
The search may skip an option if its utility even with zero local wait falls
below the best already attainable. The per-job file gives a bid, bill, finish
and utility attaining the computed regret. [Best-response results](../results/shared_range_best_response.csv) ·
[Calculation](../studies/shared_range_best_response.py)

The follow-up keeps pay-as-bid and changes the placement score to forecast
utility, with an experiment on same-timestamp retries for jobs that lose their
preferred sites. [Forecast-utility matching](forecast_utility_matching.md)

Run from the repository root with the native simulator's Python interpreter.

```sh
PYTHONPATH=experimental:install/lib/python python -B -m federated_market_new.studies.shared_range_comparison
PYTHONPATH=experimental:install/lib/python python -B -m federated_market_new.studies.shared_range_best_response
```
