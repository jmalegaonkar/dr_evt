# Single-job dispatch and 30-second clearing

We replayed 24 paired synthetic streams through DR_EVT. Each contained 32 jobs. Every policy ran the same jobs twice, once with arrivals spread out and once with those arrivals clustered into groups of four. Every job finished under every policy. A platform remained available after any number of clearings in which it received no jobs.

## Can a 30-second window pay for the wait it introduces?

The table gives mean seconds from user submission to native completion. All rows choose placements for turnaround. The first row calls the mentor's existing `choose_system` function in process with its EASY wait estimator and native queue snapshots. It sees the eligible machines, known speeds and durations. The pilot records what the job would pay at the site's tariff. The other rows use the same DR_EVT group forecast and affordability rule as one another. [Existing dispatcher](../../multi-cluster/grpc_performance_dispatch.py#L328)

| Dispatch policy | Spread arrivals | Bursts of four |
|---|---:|---:|
| Mentor's dispatcher on arrival | 188.7 | 213.4 |
| One job on arrival, shared forecast | 186.3 | 204.9 |
| One job per 30-second tick | 198.7 | 247.7 |
| Whole prefix per tick, placed one at a time | 198.7 | 219.8 |
| Whole prefix per tick, placed jointly | 198.7 | 208.8 |

On bursts, joint placement saved **10.9 seconds per job** against placing the same batch one at a time. The paired 95% bootstrap interval for seconds saved was **5.3 to 16.2**. Limiting each tick to one job raised mean federation wait from **15.4 to 60.4 seconds**. Against immediate dispatch with the shared forecast, joint clearing took **3.9 seconds longer** on average, with a difference interval of **−4.2 to +11.3**. Against the mentor's dispatcher it took **4.6 seconds less**, with a difference interval of **−14.3 to +3.6**. The immediate comparisons leave the direction uncertain. With spread arrivals the largest window contained one job. All three clocked variants then produced identical results.

## What did users' bids change?

Both objectives used the same windows, native forecasts, order within each site's queue, service prices and admission priority. With each user reporting their modeled values, the utility objective chose placements to maximize the sum of users' estimated values less posted charges. Realized utility uses observed native starts.

| Joint placement | Mean turnaround, spread | Mean net credits per job, spread | Mean turnaround, bursts | Mean net credits per job, bursts |
|---|---:|---:|---:|---:|
| Minimize turnaround | 198.7 s | 1.394 | 208.8 s | 1.361 |
| Maximize user utility | 251.5 s | 1.508 | 270.8 s | 1.491 |

On bursts, the utility objective changed **33.2%** of destinations. Users gained **0.1295 credits per job** on average (paired 95% interval **0.1009 to 0.1607**), with **62.0 seconds** of added mean turnaround (**48.2 to 75.5**). Individually, 39.6% of jobs gained utility and 28.1% lost utility. Even a job sent to the same site can face a different wait when other placements change.

A controlled test changes only Flex's Corona bid, holding its patience, the other bids and the queue state fixed. With a one-minute value half-life, raising that bid from 6 to 18 credits per node-hour moves Flex from Dane to Corona. Its posted tariff on each site stays fixed. A second test sends all the jobs in one window to Corona and sends the next window's job to Dane. [Controlled placement tests](../tests/test_market.py)

The origin of the wait clock matters. With utility-based dispatch on bursts, clearing one job per tick yielded 1.502 credits per job if time decay began at native admission and 1.403 if it began at federation submission. Joint windows yielded 1.491 and 1.462 respectively. Counting the time users spent waiting at the federation reversed that comparison. The second clock is an evaluation of the same placements.

## What the pilot assumes

- Corona and Dane each contribute eight nodes. Both native schedulers use FCFS/EASY. Queues have unlimited entry. Profiles supply machine speeds and posted tariffs.
- Each stream has eight three-minute periods with four jobs per period. In the spread version arrivals occupy separate ticks. In the burst version all four arrive within the first 29 seconds of the period. Job order, widths, durations, requirements and bidder types match across the two versions.
- Jobs request 2, 4 or 8 nodes for 45 to 180 reference seconds. A quarter of jobs are GPU-only in expectation. CPU jobs can use either machine. A synthetic bidder values one eligible platform 50% more at zero wait. Value half-lives are three minutes, ten minutes, two hours or infinite. Bills use the speed-adjusted requested hours. Runtime equals the declared duration in this pilot. Submitted and true values coincide.
- Both experimental objectives prioritize the number of affordable admissions, then optimize the sum for the jobs in this clearing. They allow deferral when the predicted value fails to cover the tariff. The mentor's original ranking uses its own wait estimate and does not apply that affordability test. All queues start empty. The forecasts know prior placements and public durations. Later arrivals can change the eventual wait.
- The largest studied group had four jobs. Every joint assignment in these results was solved by enumeration. The timing comparison includes simulated federation and queue delays. It excludes network and solver wall time. Intervals resample whole paired seeds 2,000 times. These figures describe this workload and user model.

## Reproduce

From the repository root, run

```sh
PYTHONPATH=install/lib/python:experimental experimental/federated_market/.venv/bin/python -B \
  -m federated_market_new.compare --seeds 24 --runs-csv /tmp/federation-comparison.csv
```

Each replay has an entry with its completed cohort size, largest decision group, mean turnaround, both utility clocks and mean federation wait. [Per-stream results](../results/dispatch_comparison/runs.csv) · [Workload](../replay/synthetic.py) · [Comparison code](../studies/compare.py)
