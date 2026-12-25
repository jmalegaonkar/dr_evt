# Running the studies without the LC traces

The recorded LC traces are private and are not in this repository. Neither are the files that list individual recorded jobs, so some notes link to per-job CSVs that you will not find here. A generator writes made-up traces that stand in for them. With those, every trace study runs from a fresh checkout.

The synthetic jobs come from round numbers chosen by hand in [`synthetic_traces.py`](../replay/synthetic_traces.py). Nothing is fitted to the recorded traces. **Results on synthetic data check the code. They do not reproduce the numbers in these notes and say nothing about the real machines.**

## Create the data

From the repository root, with the DR_EVT binding built and SciPy installed:

```sh
export PYTHONPATH="$PWD/install/lib/python:$PWD/experimental"
python -B -m federated_market_new.replay.synthetic_traces
```

This writes the ten trace files the studies expect, about 51,000 jobs in 4 MB, into `lc_traces/` in the package. It takes a few seconds, and the same `--seed` always gives the same files. The command stops without writing anything if any of those files already exist.

To keep synthetic data apart from recorded traces, write it elsewhere and point the studies there:

```sh
python -B -m federated_market_new.replay.synthetic_traces --out /tmp/synthetic
export FEDERATED_MARKET_TRACES=/tmp/synthetic
```

## Try it

The unit tests need no trace data. Two short studies that do:

```sh
python -B -m unittest discover -s experimental/federated_market_new/tests -t experimental
python -B -m federated_market_new.studies.five_platform_replay --pairings A --out /tmp/five
python -B -m federated_market_new.studies.delay_price_replay --out /tmp/delay \
    --streams C --arms fastest average-free average-priced bids-priced --spreads 0 1 --seeds 2
```

## Rebuild the sampled populations

Some studies read a saved population of jobs sampled from the traces. Those job lists are not published either. Build them from whichever traces you have:

```sh
POP=experimental/federated_market_new/populations
python -B -m federated_market_new.replay.three_curve_population --value-model absolute-rate \
    --out $POP/three_curves_5000
python -B -m federated_market_new.replay.three_curve_population --out $POP/three_curves_5000_cost_based
python -B -m federated_market_new.replay.posted_rate_population
python -B -m federated_market_new.replay.population --out $POP/dispatcher_seed0.csv
python -B -m federated_market_new.studies.platform_bid_ranges
python -B -m federated_market_new.studies.shared_range_cohort prepare
```

Run them in this order, because later steps read what earlier ones write. They also replace the published `capacity.csv` and `sources.csv` files, which describe the recorded population; `git checkout -- $POP` restores those. Afterwards, studies such as `three_curve_dispatch`, `population_dispatch` and `tuolumne_capacity` run with their usual commands. `two_job_windows` also needs the output of `tuolumne_capacity --compare-base` first.

## What the generator makes

| Property | Synthetic value |
|---|---|
| Machines | The five in [`platforms.py`](../platforms.py), at their real node counts |
| Offered work | Each day draws 15–50% of the whole machine's node-hours |
| Arrivals | Batches of similar jobs from one of 40 accounts, most starting in working hours |
| Width | Powers of two, mostly 1 to 4 nodes, at most 128 or a quarter of the machine |
| Time limit | 0.5 to 24 hours, short ones most common |
| Run time | A random share of the limit, similar within a batch |
| Outcome | 75% completed; the rest failed, timed out or were cancelled, some before starting |
