# Job type priors

## Per-platform values for the greedy first-price experiment

Each compatible job–platform pair has a private value in credits per allocated
core-hour and bids that rate. Both experiments use the same 10,000 jobs and the
same random percentile for each pair. The shared log-uniform range is
`[0.5 × min(platform rates), 10 × max(platform rates)]`. The platform-specific
range is `[0.5 × platform rate, 10 × platform rate]`. Rates and billable cores
come from the saved population's `capacity.csv`.

Every 30 seconds up to 32 jobs enter a window in arrival order. Each pass takes
the highest eligible bid whose job and platform are both free in that pass,
repeating until it has exhausted the available pairs. Winners enter the local
queues. Another pass places remaining eligible jobs at the same timestamp.
Each winner pays its bid times its actual allocated core-hours. A job with
no bid at or above the corresponding platform's floor receives no placement.
Each output CSV records every arrival. Blank bid cells indicate incompatible
hardware or a job too wide for the federated share.

```sh
PYTHONPATH=experimental:install/lib/python python -B -m federated_market_new.studies.platform_bid_ranges
```

[Shared-range CSV](../results/platform_bid_ranges/shared_range.csv) ·
[Platform-specific CSV](../results/platform_bid_ranges/platform_specific_ranges.csv)

The shared-range follow-up evaluates source-normalized exponential utility at
realized completion and tests unilateral changes to the reported bid vector.
[Forecast routing and bidder regret](../docs/shared_range_utility_regret.md)

## Earlier single reference value for the exponential utility model

Draw one private value rate per job, log-uniform from 0.0008 to 1.426 credits
per reference core-hour. The bounds are 0.25 times the cheapest platform cost
(0.0032) and 10 times the most expensive (0.1426). Use the same seed and
source-qualified job ID across dispatch policies. Supply the billable cores per
node of the machine used to define the job's reference runtime.

```python
from federated_market_new.job_type_priors import ReferenceValueRate, ResourceDemand

rate = ReferenceValueRate.sample_for_job("corona/42", reference_cores_per_node=64, seed=7)
demand = ResourceDemand(num_nodes=2, reference_runtime_s=3 * 3600)
a_star = rate.a_star  # Credits per reference node-hour, shared across destinations.
value_at_reference = rate.zero_wait_reference_value(demand)
```

A private rate of 0.05 on a 64-core reference node gives an `a_star` of 3.2.
For the two-node, three-hour job above, completion with zero wait on the
reference machine is worth 19.2 credits before payment.

## Fixed population for the dispatcher

The [dispatcher population CSV](../populations/dispatcher_seed0.csv) contains one
row per enrolled job in the two five-platform streams. Join it to the replay on
`pairing` and `job_id`. Keep the 1,688 warm-up arrivals for queue initialization
and use the 9,672 rows labeled `measured` when reporting outcomes. Local
background jobs enter through the existing trace loader.

Seed 0 reproduces the first draw of the mixed-population study. Each job
independently draws a short (1–4 hours) or long (24–100 hours) patience cutoff
and a low (0.10–0.30) or high (0.70–0.90) value rate per reference node-hour.
The two bands in each draw are equally likely. The exact rate and cutoff are
uniform within their respective bands. The saved hardware flag records the
separate GPU-requirement draw. The value rate is a synthetic preference for
evaluating dispatch decisions. For example, an instant value of 8 credits and
a cutoff of 4 hours give a completion value of 4 credits at 2 hours.

Regenerate the file from the repository root with the same trace inputs.

```sh
PYTHONPATH=experimental python -m federated_market_new.replay.population \
  --seed 0 --out experimental/federated_market_new/populations/dispatcher_seed0.csv
```

## Drawing a new population

Start with `build_population` in [prior.py](prior.py). It implements the
simplified model in Section 3 of *Job Type Prior Distributions*. For each job,
it does four things.

1. Pick one completed trace job. Keep its node count and runtime together.
2. Flip a fair coin to decide whether the generated job requires a GPU.
3. Draw a value rate uniformly from the supplied range. Multiply the rate by
   the job's reference node-hours to get the value of an instant result.
4. Independently draw a patience cutoff uniformly from its own range. The job's
   value falls in a straight line from its initial value to zero at that cutoff.

For example, 8 reference node-hours at $0.50 per node-hour give an initial
value of $4. With a four-hour cutoff, a result delivered in two hours is worth
$2 before the bill. The value rate represents the user's true preference.

## Build a population

Times are in seconds and rates are per node-hour. The example ranges come from
the PDF.

```python
from federated_market_new.job_type_priors import build_population

jobs = build_population(
    "lc_traces",  # From the federated_market_new directory.
    100,
    rate_range=(0.001, 1.0),
    patience_range_s=(3600, 100 * 3600),
    seed=17,
)
utility = jobs[0].utility(
    has_gpu=True, wait_s=900, runtime_s=1800, price_per_node_hour=0.18
)
```

The generator splits the job count equally among the CSV files in `lc_traces/`.
For 1,000 jobs and the current ten files, it draws 100 jobs per file. If the
count doesn't divide evenly, randomly selected files receive one extra job.
Within each file it samples completed jobs with positive node counts and runtimes
with replacement, then shuffles the population. `job.demand.source_trace` records
the source filename. These fixed file totals make this a stratified sample.

| Machine | Trace files |
| --- | --- |
| Corona | `corona_9_9_pseudonymized.csv` |
| Dane | `dane_sample_1.csv`, `dane_sample_2.csv`, `dane_sample_3.csv` |
| Matrix | `matrix_sample_1.csv`, `matrix_sample_2.csv` |
| Tioga | `tioga_9_9_pseudonymized.csv` |
| Tuolumne | `tuo_9_9_pseudonymized.csv`, `tuo_sample_1.csv`, `tuo_sample_2.csv` |

To combine runtimes, the generator multiplies each observed duration by the
source platform's modeled CPU speed relative to the common reference. The
recorded traces do not identify accelerator requirements. A separate fair coin
flip sets the sampled job's GPU requirement. Passing a single CSV uses that
machine as the runtime reference.

Keep the same population when comparing scheduling policies. Each policy should
see the same jobs and arrival times, so differences reflect the policy. To test
how sensitive the results are to the population, repeat with other seeds and
patience ranges.

The sampled rate scales by **reference** node-hours to give total baseline value.
The job retains some fraction of that value after the quoted wait plus runtime.
The charge uses **local** node-hours. The caller supplies those local timing
estimates and checks capacity when constructing feasible placements.

## Configurable model

- `curve_probabilities` sets the proportions of linear, exponential, and hard
  cutoff jobs, in that order. Exponential jobs retain `exp(-time / patience)`.
  Linear and hard cutoff jobs reach zero value at the patience threshold.
- `cpu_probability` accepts a constant or a function of the sampled curve and
  demand. CPU jobs are compatible with either hardware type.
- `value_and_patience` accepts a callable for conditional or correlated draws.
  `IndependentValueAndPatience` supplies independent scaled beta draws. Set
  `value_is_rate=False` if the callable returns a total job value in its first
  result.
