# Federated queue admission

A user submits a rigid job once with hardware requirements and a time limit. The static baseline accepts per-platform bids. The completion auction uses a job value in credits and a user-specific patience parameter. The federation selects one platform and submits the job to its ordinary queue. Each queue accepts any number of compatible jobs. That platform's DR_EVT scheduler determines the start and finish.

## Run the four-job example

From the repository root, use Python with the built DR_EVT binding. In the existing project environment, run

```sh
PYTHONPATH=install/lib/python:experimental experimental/federated_market/.venv/bin/python -m federated_market_new \
  experimental/federated_market_new/example_jobs.csv --platform corona --platform dane \
  --share 0.1 --until 120
```

Here the share gives Corona 12 nodes and Dane 154.

| Job | Arrives (s) | Enters queue (s) | Platform | Starts (s) | Finishes (s) |
|---|---:|---:|---|---:|---:|
| gpu-run | 0 | 0 | Corona | 0 | 120 |
| flex | 16 | 30 | Corona | 120 | 180 |
| gpu-only | 18 | 30 | Corona | 120 | 180 |
| gpu-later | 26 | 30 | Corona | 120 | 180 |

At 30 seconds all 12 Corona nodes are busy. Both GPU jobs bid on Corona. Flex bids 6 on Corona and 3.30 on Dane and has higher reported surplus on Corona. All three enter Corona's queue at 30 seconds. When the running job releases its nodes at 120 seconds, all three one-node jobs start. Dane stayed idle throughout this example.

The command prints one CSV row per job submitted through `--until`. Empty placement fields identify jobs still at the federation at cutoff. The simulator drains admitted jobs to get their start and finish times. The example uses synthetic arrivals and per-site bids in the [existing job CSV format](../federated_market/jobs/job.py).

## Where the code lives

| When you want to change… | Start here |
|---|---|
| Window timing, retries, or the handoff to a platform | [Federation clearing loop](market.py) |
| How the platform runs admitted jobs and forecasts start times | [Native queue](queues/native.py) · [Known-duration replay forecast](queues/snapshot.py) |
| The score for wait or turnaround, or the search over joint destinations | [Placement objectives](placement.py) · [Assignment search](assignment.py) |
| Completion values, joint placement, or repeated matching | [Completion auction](completion.py) · [Fixed-stage matching and pivot charges](matching.py) |
| The inputs or eligibility rules for a replay | [Synthetic workloads](replay/synthetic.py) · [Recorded LC stream](replay/recorded.py) · [Optional](replay/optional.py) and [guaranteed](replay/guaranteed.py) admission |
| A study design, write-up, or saved measurement | [Study commands](studies/) · [Write-ups](docs/) · [Result tables](results/) |

The example and tests use the local DR_EVT Python binding. Matching uses SciPy. Recorded-stream studies also require the three pseudonymized LC CSVs in the sibling project's `lc_traces/` directory or a directory supplied with `--trace-dir`. Each study's reproduction command appears in its write-up.

Run the regression tests from the repository root with the same environment as the example.

```sh
PYTHONPATH=install/lib/python:experimental experimental/federated_market/.venv/bin/python -B \
  -m unittest discover -s experimental/federated_market_new/tests
```

## The static bid baseline

1. Every 30 seconds the federation takes the first `--prefix` waiting jobs in arrival order. Simultaneous arrivals retain CSV order.
2. For each job, the federation considers sites with the required hardware and enough nodes in their share to run the job eventually. All those nodes can be busy at clearing time.
3. The federation selects the eligible site with the greatest reported bid value less its posted compute charge. For a per-platform bid, both bid and tariff are rates per node-hour, multiplied by the job's width and its speed-adjusted requested hours on that platform. An assignment requires a positive bid whose value covers the charge. Ties follow platform argument order. Each assigned job pays the posted charge once.
4. The federation appends each site's assigned jobs together in prefix order. The demo sites run FCFS with EASY backfill. Unassigned jobs keep their federation queue order for the next clearing. A whole prefix with no acceptable placement can hold up the jobs behind it.

With unlimited queue entry and fixed bids and tariffs, this baseline computes each job's placement independently. Jobs sent to the same site can still delay one another during execution.

## Placement using queue forecasts

Pass `--objective turnaround` or `--objective utility` to use each site's forecast for a proposed group. The site evaluates its native scheduler with known durations and the jobs already admitted. The federation first seeks to admit the most jobs at tariffs their reported values cover. Among such assignments it minimizes predicted total turnaround or maximizes predicted total user utility for this clearing. A site that receives zero jobs remains available at every subsequent clearing.

For total zero-wait bid value `a`, the user's reported value at native queue wait `w` hours is `a * exp(-lambda_per_hour * w)`. An optional CSV column `lambda_per_hour` sets the decay for each job and defaults to zero. Both objectives use the same posted tariff and affordability check. The output adds realized turnaround in seconds and realized net utility under the submitted curve. The paper's public-duration assumption applies to both the queued work and the new jobs.

| Command option | When placements are made |
|---|---|
| `--dispatch arrival` | Dispatch one job at each arrival. Retry deferred jobs in arrival order at subsequent arrival events and clock ticks. |
| `--dispatch window-joint --prefix 1` | Consider just the front job at each 30-second tick. |
| `--dispatch window-sequential` | Take the prefix at each tick and commit placements one at a time, refreshing site state between jobs. |
| `--dispatch window-joint` | Evaluate assignments of the prefix together at each tick. Each site's assigned jobs enter in original arrival order. |

The small-window solver enumerates up to 4,096 candidate assignments, including deferral. Above that size it uses successive single-job moves that improve the joint objective. [Comparison protocol, measurements and reproduction command](docs/comparison.md)

## Completion value and patience per user

Use `--objective completion` with CSV fields `user` and `base_value`. The latter is the job's value in total credits for instantaneous completion, common across hardware-compatible sites. The federation values the full elapsed time from original submission to predicted completion and subtracts the site's posted tariff. This objective maximizes total reported net value, with zero current value for deferral.

`--patience-seed` gives each user a reproducible random half-life shared across all their jobs. The four equally likely values are 3 minutes, 10 minutes, 2 hours and infinite. `--population-patience` lets the router see only that distribution. The output always evaluates utility using the individual draw and the observed finish time.

Choose `--dispatch arrival` for immediate dispatch, `window-joint` for joint placement in arrival order at each site, or `window-matching` for the team's successive one-job-per-site matching passes. All passes in a window use the same clearing timestamp and refresh the local queues after each commit. The matching option uses SciPy. The bundled example contains both the completion model's input fields and the older per-site bid columns.

```sh
PYTHONPATH=install/lib/python:experimental experimental/federated_market/.venv/bin/python -B \
  -m federated_market_new experimental/federated_market_new/example_jobs.csv \
  --platform corona --platform dane --share 0.1 --until 120 \
  --objective completion --dispatch window-matching --patience-seed 17
```

The timing-only study compares these rules on paired workloads and measures the effect of sharing individual patience. [Results and reproduction command](docs/timing_study.md)

The recorded-stream replay uses the same placement rules on three days of Corona, Tioga and Tuolumne submissions, with a preceding warm-up day and a comparison with local background load. [Recorded-stream results](docs/trace_timing.md)

The guaranteed-placement replay requires every enrolled job to enter a compatible queue and measures how routing changes user surplus and local queue wait. [Study and reproduction command](docs/guaranteed_placement.md)

For the team's fixed-stage VCG auction, add `--payment stage-vcg --stage-cost zero` to the completion matching command. Each winner pays the effect of its admission on other bidders in that pass. Use `--stage-cost tariff` to reproduce the earlier matching objective that deducts the compute tariff. Add `--guaranteed` to keep assigning the selected batch until it is empty. The output's `charge` is the full bill in credits. [Formulation, worked example and recorded-stream comparison](docs/stage_vcg.md)
