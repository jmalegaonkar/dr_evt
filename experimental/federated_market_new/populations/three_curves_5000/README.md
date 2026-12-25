# Five-platform population with three completion-value curves

The population contains 5,000 distinct completed jobs sampled without replacement from 63,181 usable jobs across the ten LC trace files. Every eligible job in the pooled files had the same selection probability. Files contribute in proportion to their usable job counts. The sample contains 527 jobs from Corona, 1,694 from Dane, 1,068 from Matrix, 445 from Tioga and 1,266 from Tuolumne. These proportions describe the supplied files. The files span different intervals and do not establish the centre's long-run submission mix. [Job records](jobs.csv) · [Sampling counts by file](sources.csv)

## What is recorded and what is assigned

Each row keeps the original source, trace filename, one-based data-row index, submission epoch, width, runtime and requested wall limit. Two repeated records were removed from the Matrix sampling frame. Rows require positive width, runtime and limit, and the width must fit the recorded source. A source's modeled CPU speed converts its recorded runtime to reference seconds. The sampled demand totals 15,742.85 reference node-hours. Accelerator portability and speed on other machines are modeling assumptions.

With seed 0, each job independently draws one of the three curves with probability one third each. The private value rate is uniform on [0.001, 1] credits per reference node-hour. The patience parameter is independently uniform on [1, 100] hours. We held these two distributions common across the curve families to make the different curve shapes interpretable. The PDF also allows correlated preferences and type-specific ranges. These choices use illustrative ranges from the note. The traces supply no observations of private values or patience. [Model note](../../JobTypePriors%201.pdf)

| Stored curve | Value at time T for instant value a | Jobs |
|---|---|---:|
| `linear` | `a × max(0, 1 − T/β)` | 1,613 |
| `exponential` | `a × exp(−T/β)` | 1,646 |
| `cutoff` | `a` before β, zero at or after β | 1,741 |

Instant value equals the sampled rate times the job's reference node-hours. For an exponential job, β is a time constant. At β it retains about 37% of its instant value. A future cutoff success metric should cover the linear and hard-deadline jobs or report those two groups separately. All three groups can be scored by retained completion value. An independent fair coin assigned 2,502 GPU-required and 2,498 CPU-portable jobs.

## Capacity for one modeled day

We used a constructed 24-hour arrival window to size an exclusive federation partition on each site. `replay_submit_s` is the original Pacific local clock time expressed as seconds after midnight. Folding dates together retains time-of-day information while creating synthetic overlaps. The busiest hour has 491 arrivals and the quietest 58. `recorded_submit_s` preserves the full original epoch for rebuilding a different timeline. We budgeted the partition for the 5,000 sampled jobs. Additional local traffic sharing those same nodes would require including its work in the budget.

| Site | Whole platform | Recommended nodes | Federated share | Planned share load |
|---|---:|---:|---:|---:|
| Corona | 121 | 22 | 18.18% | 69.1% |
| Dane | 1,544 | 290 | 18.78% | 74.8% |
| Matrix | 30 | 6 | 20.00% | 48.8% |
| Tioga | 32 | 6 | 18.75% | 52.0% |
| Tuolumne | 1,152 | 300 | 26.04% | 74.8% |

For planning, we calculate each job's destination-specific local node-hours `e[j,k]` from its width, hardware requirement and speed-scaled local execution seconds. For eligible sites the planning weight is proportional to `physical_nodes[k] / e[j,k]`. These normalized weights allocate expected work for sizing. Each real dispatcher decision still places a rigid job wholly on one site.

We first estimate work with the full fleets available. Divide each site's expected node-hours by `24 × 0.75` and round up to whole nodes. The 75% daily planning target leaves room for uneven arrivals. If a job loses every eligible share, expand the largest compatible share to its width. Recalculate the expected work over the eligible shares and grow any share above target until the counts hold. Initial whole-node allocations are retained when eligibility changes shift work away, which explains the extra headroom on Matrix and Tioga. The combined recommendation is 624 nodes. These daily work budgets do not predict realized queue waits or utilization under a particular placement policy. [Full-precision shares and planned work](capacity.csv)

All 5,000 jobs fit a compatible share and 4,986 fit at least two. The widest CPU-portable job needs 144 nodes and the widest GPU-required job needs 128. One 144-node job contributes **27.7%** of the cohort's reference node-hours. As a sizing sensitivity check, removing only this job would change Dane's recommendation from 290 nodes to 163 and Tuolumne's from 300 to 205. The released population and capacity recommendation include it.

## Reproduce and reuse

Run from the repository root with the five platforms' ten LC CSV files in the package's `lc_traces` directory.

```sh
PYTHONPATH=experimental python -m federated_market_new.replay.three_curve_population \
  --value-model absolute-rate --count 5000 --seed 0 --out experimental/federated_market_new/populations/three_curves_5000
```

Use `read_samples(path_to_jobs_csv)` to restore the job records and their true value curves. The `share` column in `capacity.csv` gives the fractions accepted by the existing `federation(..., share=...)` API. [Sampler, loader and sizing calculation](../../replay/three_curve_population.py)
