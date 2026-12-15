# federated_market

A market that routes HPC jobs across a federation of LLNL machines, built on dr_evt.
Each machine shows the federation a share of its nodes, simulated by its own dr_evt
instance. Every 30 seconds the market auctions the jobs waiting in its queue, starts the
winners on the machines they won, and records what each paid and how long it waited.
The jobs come from real LC traces; the traces carry no bids, so a persona rule draws
them.

## Running it

The market needs Python 3.10 or newer and dr_evt's Python bindings, built into
`install/lib/python`. Preparing traces needs NumPy, VCG needs SciPy, and RegretFormer
needs torch; the package itself imports without any of them. From the repository root:

```bash
export PYTHONPATH=install/lib/python:experimental
python -m federated_market prepare --trace corona=corona.csv --trace tioga=tioga.csv \
  --out jobs.csv --hours 24
python -m federated_market run --jobs jobs.csv --out results --share 0.1
```

`prepare` turns traces into a jobs file with a bid on each platform. With `--bids
bargain`, a user keeps one persona on every platform and only bargain users, a tenth of
them, bid under the price. With `--limits requested`, a job asks for, and pays for, its
requested limit and holds its nodes only for its run. To draw new days
instead, `fit` merges the traces into one stream and keeps their days as light, medium or
busy, and `generate` draws new days of the types you choose, at a chosen load and node
range:

```bash
python -m federated_market fit --trace corona=corona.csv --trace tioga=tioga.csv \
  --out profile.json
python -m federated_market generate --profile profile.json --out jobs.csv \
  --days light,busy,busy --nodes 1,10 --load 0.5 --share 0.1
```

`run` routes the jobs through one mechanism, `vcg`, `firstprice`, `posted`, `firstfit`
or `regretformer`, and writes `routed.csv`, `waiting.csv`, `service.csv` and
`summary.json`. With `--aging`, a job that lost an auction earns that much every
`--aging-period` minutes (15 by default), with no cap unless `--aging-cap` sets one, and
the federation pays that credit. With `--no-under-price`, a bid under a platform's price is
no offer there, and nodes nobody else wants stay free for the next window.

To train RegretFormer, harvest windows from market runs, then train on them wherever
torch runs; training needs neither dr_evt nor the traces:

```bash
python -m federated_market harvest --jobs jobs.csv --out windows.jsonl.gz --share 0.1 \
  --mechanism vcg --mechanism firstprice --mechanism firstfit
python -m federated_market train --windows windows.jsonl.gz --out network.pt --device cuda
python -m federated_market run --jobs jobs.csv --out results --share 0.1 \
  --mechanism regretformer --checkpoint network.pt
```

`./tests/run_market_tests.sh` runs the suite from the repository root. It picks a
`python3` or `python` that can import dr_evt, from `PYTHONPATH` or from a binding built
for that interpreter under the install prefix (`lib/python` or `lib64/python`) or in
`build/`; set `PYTHON_EXECUTABLE` to choose the interpreter.

## What is where

| path | what it holds |
|---|---|
| `jobs/` | the job record and jobs file, the trace readers, the persona bids, preparation, and the workload model that fits and generates days |
| `platforms.py` | a platform over one dr_evt simulation, the five machines, and `federation` |
| `mechanism/` | the mechanism contract and the leftover fill, VCG and the affine maximizer, pay what you bid, posted prices, FirstFit, and RegretFormer with its training and regret estimates |
| `market.py` | the window loop, its checks, and the output files |
| `harvest.py` | windows recorded from market runs, and the files that carry them to training |
| `cli.py` | the six commands |
| `tests/` | the suite, with a small trace and jobs file in `tests/data/` |
| `learn/` | the guides and the fixture notebook |

## Reading on

`learn/master_overview.md` walks through the market end to end, and one page per step
goes into the detail, from `learn/01_jobs.md` to `learn/07_outputs.md`.
`learn/market.ipynb` runs the fixture from bids to outputs.
