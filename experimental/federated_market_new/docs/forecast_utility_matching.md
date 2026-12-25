# Ranking repeated queue admissions by forecast utility

The greedy auction previously ranked each eligible job–platform pair by its
reported rate per core-hour. It sent 3,696 of the 9,822 admitted jobs to Tioga
and Matrix, each with six federated nodes. The arrival-time forecast dispatcher
sent 715 to those two queues. Average execution took 0.87 hours under both
policies. Average waiting took 38.81 hours under the auction and 2.20 under
the dispatcher.

## What the federation scores

For reported rate $b_{jk}$ on platform $k$, public reference work $Q_j^*$
in core-hours, reference duration $d_j^*$, known patience time constant $H_j$
and predicted local execution work $Q_{jk}$ in core-hours, the score is

$$
\widehat U_{jk}=b_{jk}Q_j^*
\exp[(d_j^*-\widehat T_{jk})/H_j]-b_{jk}Q_{jk}.
$$

Predicted turnaround includes time since arrival, a wait forecast from the
live queue and the destination's speed-adjusted execution duration. The
forecaster and the simulator share the modeled runtime. The federation
recomputes scores after each pass. The reported rate enters both terms, and
the bidder still pays that rate for the core-hours actually used. All jobs
with an affordable compatible site receive a placement, including jobs whose
best estimated utility is negative. This keeps the job cohort fixed.

The all-sites rule greedily accepts the highest remaining eligible scores,
using each job and platform at most once per pass. A job can therefore fill
its second or third choice while its highest-scoring platform is taken.
The best-site rule keeps only the highest-scoring platform for each job in that
pass. The federation computes that preference. When several jobs want the
same platform, the highest scorer takes it and the rest compete again at the
same timestamp, after the queues update. The time controls use negative
forecast turnaround as the score under these same matching rules.

## Realized results on the shared-range replay

All rows use the same 9,822 completed jobs out of 10,000 arrivals. Bills and
utility below are credits per completed job, charging each its own bid.

| Score | Eligible destinations per job in each pass | Mean turnaround (h) | Mean gross value | Mean bill | Mean net utility |
|---|---|---:|---:|---:|---:|
| Bid rate | All | 39.68 | 55.51 | 74.31 | −18.80 |
| Forecast turnaround | All | 25.79 | 43.00 | 52.92 | −9.93 |
| Forecast turnaround | Best | 3.01 | 49.36 | 55.78 | −6.43 |
| Forecast user utility | All | 20.83 | 42.15 | 44.61 | −2.46 |
| Forecast user utility | Best | 7.41 | 37.55 | 38.31 | −0.76 |

The unit of comparison is a full-day replay, with each policy producing its
own congestion. Under best-site utility matching 4,751 jobs realized negative
utility, compared with 6,255 under bid ranking. Gross value and payments both
fell. The larger decline in payments explains the mean user-utility gain.
[Per-job results](../results/forecast_utility_matching.csv)

## Incentives

With all eligible pairs in each pass, 6,781 jobs can bid the floor on their
assigned site, omit the other bids, and pay less with exactly the same finish.
Including the option to withdraw gives a profitable deviation for at least
8,254 of the 10,000 arrivals under this rule.

For 6,138 of the 10,000 arrivals under best-site utility matching, bidding just
the original destination's price floor and dropping the other bids preserves
every winner in every pass through that job's admission. Consequently all
queues, later dispatch decisions and finish times follow the identical path.
These jobs strictly reduce their payments. Together with withdrawal at zero
utility, this certifies a profitable deviation for at least 7,788 arrivals.

We also sampled 64 jobs uniformly from the 10,000 (seed 0). For each, we
compared truth, withdrawal, and a bid at the floor on any single compatible
site, holding all other reports fixed. Each changed route recomputes the
entire forecast-based policy and local queue trajectory. Identical schedules
can use the original finish. A floor bid may also be ruled out when even
immediate local service cannot improve on a known alternative. The same
jobs and reports have already been evaluated under raw-bid matching.

## Forecast dispatcher and matching on the same 64 jobs

The basic dispatcher sends a job on arrival to the eligible platform with
the shortest predicted wait plus runtime. Its normal bill is the posted
rate times local execution core-hours. Repricing those same routes at the
job's reported rate lets us compare placement rules with billing held fixed.
All columns below use the same 64 sampled arrivals, including one with zero
utility under truthful reporting because none of its rates cleared a floor.
Regret is the gain over truthful net utility from the best tested unilateral
report. Utility and regret are in credits per sampled job.

| Placement | Billing | Mean truthful utility | Mean regret | Median regret | Jobs gaining |
|---|---|---:|---:|---:|---:|
| Forecast dispatcher at arrival | Posted rate | 16.92 | 19.44 | 0.02 | 34/64 |
| Forecast dispatcher at arrival | Pay-as-bid | −2.43 | 38.79 | 4.14 | 64/64 |
| Greedy matching by bid rate | Pay-as-bid | −21.13 | 42.12 | 2.66 | 64/64 |
| Greedy matching by forecast utility, all eligible sites | Pay-as-bid | 1.53 | 23.79 | 2.55 | 64/64 |

At the posted rate, changing the amount while keeping the same eligible
platforms gives the same route and bill. Of the 34 jobs that gained, 33
steered themselves to a different platform by reporting only its floor,
and one originally unplaced job gained admission. Charging the dispatcher
pay-as-bid lets jobs lower their bills even on an unchanged route.
The 64 jobs averaged 16.92 credits under the normal dispatcher. The mean
over all 9,822 completed jobs was 45.40 credits.
[Dispatcher deviations](../results/forecast_dispatcher_regret.csv) ·
[Full replay](../results/shared_range_comparison.csv)

The separately tested best-site matching variant had mean regret 29.27
and median regret 3.12 on these 64 jobs. All 64 had a profitable deviation.

These menu gains give lower bounds for arbitrary reports. The raw auction's
exact threshold search uses queue-independent bid rankings. Forecast-utility
rankings change when a bid changes the state of a queue. Moreover, under
pay-as-bid a higher bid lowers the utility score whenever the extra bill exceeds
the extra reported value. Ranking by utility can improve placements while
users still gain by shading. Across the entire 10,000-job cohort the original
raw-bid auction's exact mean regret was 79.41 credits and its median was 1.15.
[All-sites deviations](../results/forecast_utility_all_sites_deviations.csv) ·
[Best-site deviations](../results/forecast_utility_deviations.csv) ·
[Exact raw-auction regret](shared_range_utility_regret.md)

## Standalone 1,000-job replay

We selected 1,000 consecutive arrivals from the saved 10,000-job stream.
Seed 0 selected jobs 3,925 through 4,924 from blocks that start and end
between clearing windows. The block spans 3 h 7 min of arrivals. The five
queues start empty and drain after the last arrival. This estimates behavior
on one shorter workload. The earlier 64-job sample experienced the congestion
of the full 10,000-job replay.

The input includes 62 Corona, 131 Dane, 261 Matrix, 182 Tioga and 364
Tuolumne source jobs. Each retains its hardware requirement, arrival time,
patience, duration and per-platform true rates from the shared-range dataset.
All jobs use exponential decay. Truthful rates were originally drawn per
compatible platform from a common log-uniform range of 0.00285 to 1.203
credits per core-hour. The federation exposes 22, 290, 6, 6 and 150 nodes,
respectively. [Job dataset](../populations/shared_range_1000/jobs.csv) ·
[Platform capacities and tariffs](../populations/shared_range_1000/capacity.csv)

Each rule placed and completed the same 980 jobs under truthful reports.
The other 20 had no bid meeting a compatible platform's floor and received
zero gross value and zero truthful utility. Gross value uses the job's true
rate on its assigned platform and its actual finish time. Subtracting the
bill gives net utility. Value, utility and regret use all 1,000 arrivals.
Turnaround uses the 980 completions. For each job we held the other 999 reports fixed,
allowed withdrawal or a single compatible platform at its floor, and
evaluated the target's true value at its resulting finish. These gains
lower-bound regret over unrestricted reports.

| Placement | Billing | Mean gross value | Mean truthful net utility | Mean regret | Median regret | Jobs gaining | Mean turnaround (min) |
|---|---|---:|---:|---:|---:|---:|---:|
| Forecast dispatcher at arrival | Posted rate | 33.60 | 31.60 | 21.70 | 0.12 | 587/1,000 | 58.8 |
| Forecast dispatcher at arrival | Pay-as-bid | 33.60 | 6.75 | 46.55 | 2.10 | 990/1,000 | 58.8 |
| Greedy matching by bid rate | Pay-as-bid | 47.42 | 4.58 | 44.48 | 1.70 | 991/1,000 | 163.6 |
| Greedy matching by forecast utility, all eligible sites | Pay-as-bid | 35.11 | 7.65 | 41.75 | 1.63 | 991/1,000 | 125.3 |

Greedy matching by bid rate delivered the most gross value on this stream
and charged an average of 42.84 credits per arrival. The two dispatcher rows
have the same gross value because each job has the same platform and finish.

Under posted pricing, 572 jobs gained by switching platforms, 10 gained by
qualifying for admission and 5 gained by withdrawing. The ten largest gains
accounted for 38.3% of that dispatcher's total regret. Among the two auctions,
scoring by forecast utility saved 38.3 minutes per completion and reduced
mean tested regret by 2.73 credits per arrival. [Per-job outcomes and best
tested alternatives](../results/shared_range_1000/per_job.csv) ·
[Summary](../results/shared_range_1000/summary.csv)

The follow-up on this cohort compares a placement score using platform cost,
FIFO dispatch using the same score, three platform-preference models and
per-pass VCG pricing. [Welfare placement and incentives](welfare_placement_1000.md)

To reproduce the dataset and replay from the repository root, use the Python
interpreter linked to the native simulator.

```sh
PYTHONPATH=experimental:install/lib/python python -B -m federated_market_new.studies.shared_range_cohort prepare
PYTHONPATH=experimental:install/lib/python python -B -m federated_market_new.studies.shared_range_cohort run
```

## Reproducing the 10,000-job replay

Run the studies from the repository root using the native simulator's Python.

```sh
PYTHONPATH=experimental:install/lib/python python -B -m federated_market_new.studies.forecast_utility_matching
PYTHONPATH=experimental:install/lib/python python -B -m federated_market_new.studies.forecast_utility_deviations
PYTHONPATH=experimental:install/lib/python python -B -m federated_market_new.studies.forecast_utility_deviations --all-sites
PYTHONPATH=experimental:install/lib/python python -B -m federated_market_new.studies.forecast_dispatcher_regret
```
