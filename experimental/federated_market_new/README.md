# Federated queue admission

A user submits a rigid job once with hardware requirements and a time limit. The static baseline accepts per-platform bids. The completion auction uses a job value in credits and a user-specific patience parameter. The federation selects one platform and submits the job to its ordinary queue. Each queue accepts any number of compatible jobs. That platform's DR_EVT scheduler determines the start and finish.

## Setup

This directory is an installable Python package. It contains the five platform profiles, job and bid types, trace reader, and the dispatch policy used as a comparison. The runtime uses SciPy and the native DR_EVT Python binding. Use a Python interpreter matching the binding's build (Python 3.12 for the current local build).

From this directory, in your chosen Python environment, run

```sh
python -m pip install -e .
```

If the DR_EVT binding is in a simulator installation prefix, add its Python directory to the environment. For the standard in-repository build, run this from the DR_EVT repository root.

```sh
export PYTHONPATH="$PWD/install/lib/python${PYTHONPATH:+:$PYTHONPATH}"
python -c "import dr_evt"
```

Only the recorded-stream studies need external job data. Their default input directory is `lc_traces/` inside this package. It contains local copies of `corona_9_9_pseudonymized.csv`, `tioga_9_9_pseudonymized.csv`, and `tuo_9_9_pseudonymized.csv` in this workspace. Raw traces are private and Git-ignored. On a fresh checkout, create synthetic stand-ins with `python -m federated_market_new.replay.synthetic_traces`. [Running the studies without the LC traces](docs/synthetic_data.md)

## Run the four-job example

From this package directory, run

```sh
python -m federated_market_new \
  example_jobs.csv --platform corona --platform dane \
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

The command prints one CSV row per job submitted through `--until`. Empty placement fields identify jobs still at the federation at cutoff. The simulator drains admitted jobs to get their start and finish times. The example uses synthetic arrivals and per-site bids in the [existing job CSV format](jobs.py).

## Where the code lives

| When you want to change… | Start here |
|---|---|
| Machine capacity, hardware, relative speed, or posted tariff | [Platform profiles](platforms.py) |
| Window timing, retries, or the handoff to a platform | [Federation clearing loop](market.py) |
| How the platform runs admitted jobs and forecasts start times | [Native queue](queues/native.py) · [Known-duration replay forecast](queues/snapshot.py) |
| The score for wait or turnaround, or the search over joint destinations | [Placement objectives](placement.py) · [Assignment search](assignment.py) |
| Completion values, joint placement, or repeated matching | [Completion auction](completion.py) · [Fixed-stage matching and pivot charges](matching.py) |
| The inputs or eligibility rules for a replay | [Synthetic workloads](replay/synthetic.py) · [Recorded LC stream](replay/recorded.py) · [Synthetic traces](replay/synthetic_traces.py) · [Optional](replay/optional.py) and [guaranteed](replay/guaranteed.py) admission |
| A study design, write-up, or saved measurement | [Study commands](studies/) · [Write-ups](docs/) · [Result tables](results/) |

Run the regression tests in the same environment.

```sh
python -B -m unittest discover -s federated_market_new.tests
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
python -B \
  -m federated_market_new example_jobs.csv \
  --platform corona --platform dane --share 0.1 --until 120 \
  --objective completion --dispatch window-matching --patience-seed 17
```

The timing-only study compares these rules on paired workloads and measures the effect of sharing individual patience. [Results and reproduction command](docs/timing_study.md)

The recorded-stream replay uses the same placement rules on three days of Corona, Tioga and Tuolumne submissions, with a preceding warm-up day and a comparison with local background load. [Recorded-stream results](docs/trace_timing.md)

The guaranteed-placement replay requires every enrolled job to enter a compatible queue and measures how routing changes user surplus and local queue wait. [Study and reproduction command](docs/guaranteed_placement.md) · [Three-platform comparison with the turnaround dispatcher](docs/recorded_dispatcher.md)

The utility study fixes the completion matching command at `--dispatch window-matching --objective completion --prefix 32 --guaranteed --stage-cost tariff --payment stage-vcg`. Every winner pays its signed pivot bill for the pass in which it enters a queue. The matched control uses `--payment posted`. The earlier gross-value comparison uses `--stage-cost zero`. [Locked reference auction](docs/reference_auction.md) · [Payment derivation and earlier comparisons](docs/stage_vcg.md)

## Questions about the recorded replay

| Question | Experiment |
|---|---|
| How much does the choice of queue forecast matter when the placement objective is held fixed? | [Immediate placement with two forecasts and two objectives](docs/forecast_objective.md) |
| When several jobs prefer the same platform, does clearing them together improve their outcomes? | [Sequential placement, joint placement, and repeated matching on recorded and burstier arrivals](docs/window_contention.md) |
| Can one job gain by misstating its value or patience, after accounting for its actual completion time and bill? | [Unilateral reports under posted and stage-VCG billing](docs/unilateral_reports.md) |
| How much does disclosing a patience class buy, and which users gain or lose when billed the stage pivot? | [Utility under the locked auction](docs/reference_utility.md) |

The paired synthetic study varies arrival bursts, local traffic, platform eligibility and user patience independently. It compares repeated matching with FIFO placement and measures how bids and patience disclosure change the bill. [Synthetic scenarios, results and reproduction](docs/synthetic_utility.md)

The busy-queue study compares free urgency declarations, a tuned posted premium and a queue-placement auction while both platforms have running and waiting work. It also measures queue state at admission on the recorded stream. [Placement into busy queues](docs/queue_competition.md)
