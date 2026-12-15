# Step 1: jobs, from a trace to `jobs.csv`

Step 1 turns raw traces into the job stream that the market runs. It reads each trace,
merges the sources on one clock, keeps one interval, drops the rows that cannot be
simulated, and writes one row per job. The bids that the same pass attaches are step 2.
Instead of a trace, the jobs can come from days generated from a model of it (1.7). The
overview of all steps is `master_overview.md`.

Code: `jobs/traces.py` (`read_lc`, `read_simple`), `jobs/prepare.py` (`prepare`,
`_drop_reason`) and `jobs/job.py` (`Job`, `read_jobs`, `write_jobs`). The command is
`python -m federated_market prepare`.

## 1.1 What goes in

Two formats:

- **LC**, the pseudonymized LC traces. The reader uses `user.name`, `job.id`,
  `t_submit`, `t_run`, `t_inactive`, `job.node.count`, `time_limit` and
  `user_time_limit`. It ignores the other columns, such as `event.outcome`, `job.queue`
  and `job.name`.
- **simple**, dr_evt's own format: `job_submit_time`, `num_nodes` and `time_limit`, and
  optionally `actual_run_time`, `user` and `job_id`. Every row counts as having run.

Each trace is named on the command line (`--trace corona=PATH`). The name becomes the
jobs' `source`: a community label for analysis. It does not choose a platform or the
job's hardware.

## 1.2 How each field is parsed

| field | LC rule | edge cases |
|---|---|---|
| submit | `floor(t_submit)` | floored before the interval check |
| nodes | `int(float(job.node.count))` | blank or `-` means no nodes |
| ran | `t_run` is not `-` | simple rows always ran |
| run time | `floor(t_inactive) - floor(t_run)` | each end is floored: 1125.2 to 1175.8 gives 50 |
| request | `user_time_limit` if numeric, else `time_limit`, floored | a blank or `-` user limit falls back |
| identity | `job:<job.id>`, or `row:<position in the file>` | keys the job's draws |
| user | `user.name` | blank or `-` means no user |

A simple trace reads `job_submit_time`, `num_nodes`, `time_limit`, `job_id` and `user`
the same way. Its run time is `actual_run_time`, floored, and a blank cell means the row
has no run time.

## 1.3 Merge, interval and clock

- **Merge.** All sources go into one list, sorted by submit time, then source name,
  then file position, so ties are deterministic.
- **Interval.** One interval `[start, start + hours x 3600)` is kept, its end excluded.
  `start` defaults to the earliest submission of any row, including rows dropped later.
  It is read in the traces' own clock, which is epoch seconds for LC traces. Without
  `hours`, the interval runs to the end of the traces.
- **Clock.** After cleaning, times are shifted so that the first kept job arrives at 0.

## 1.4 Cleaning

A row outside the interval is counted as `outside_interval` and not examined further.
Inside it, the first matching reason drops the row:

1. `no_nodes`: no node count, or fewer than one node;
2. `no_limit`: a request under 1 s;
3. `no_start`: the job never ran;
4. `bad_runtime`: a run time under 1 s, including an end before the start.

The summary that `prepare` returns, and the command prints, counts each reason, the
jobs kept from each source, and the kept jobs of each persona (step 2).

Not cleaned:

- oversize jobs. They are kept, and the market lists a job that no platform's share can
  hold as waiting, with reason `oversize` (step 5);
- jobs that failed, timed out or were cancelled after starting. They ran, so they are
  kept with the time they used;
- jobs still running when the interval ends. They keep their full run time;
- repeated submissions. There is no de-duplication.

## 1.5 Building each job

- **Id.** `j000001`, `j000002`, and so on, in merged order.
- **Submit.** `submit_s` is the shifted submit time.
- **Limit.** `limit_s` is the recorded run time, or the request when the trace has no
  run time. The market prices and values a job on its limit (steps 3 and 4), so a job
  pays for the time it used. `runtime_s` and `requested_s` carry both originals. With
  `limits="requested"` (`--limits requested`), `limit_s` is the request instead: a job
  asks and pays for it, and holds its nodes only for its run (step 3).
- **Hardware.** A job requires `gpu` with probability `gpu_fraction` (`--gpu-fraction`,
  0.5 by default). Otherwise it has no requirement and runs on CPUs. `--requires` sets
  one requirement for every job instead.
- **Labels.** `source` is the trace's name, `user` is the trace's user (empty when it
  has none), and `persona` comes from the bid rule (step 2).

Every random draw comes from a generator seeded by a SHA-256 hash of the seed, the
source and a key; step 2 (`02_bids.md`) lists them all. The hardware is the first draw
of the row's generator, keyed by the row's identity, and it is made even when
`--requires` overrides it, so no other draw moves. No key contains the job number, so a
row keeps its draws whatever interval is selected. The source is part of every key, so
the same user name in two traces is two users.

`write_jobs` writes the jobs file with fixed columns, plus one `bid:<platform>` column
per platform when bids are per platform. `read_jobs` reads it back in row order and
rejects a repeated `job_id`. It needs `job_id`, `job_submit_time`, `num_nodes`,
`time_limit` and `bid`; `requires`, `runtime`, `requested`, `source`, `user`, `persona`
and the `bid:<platform>` columns are optional, and other columns are ignored. When any
`bid:<platform>` cell of a row is filled, the job bids on those platforms only and its
`bid` cell is ignored; a row with no bid at all bids on no platform. A hand-written jobs
file follows the same rules, so the market runs any stream, prepared or not.

## 1.6 The fixture trace, row by row

`tests/data/trace.csv` holds twelve made-up LC rows. Prepared as source `tioga` with
`start=1000`, `hours=0.05` and seed 0, the interval is `[1000, 1180)`. The table is in
merged order, and a row's file position counts data rows from 0.

| file position | name | what matters | submit / request / run | outcome |
|---:|---|---|---|---|
| 1 | before | submitted at 990.7 | 990 / 45 / 30 | `outside_interval` |
| 3 | bravo | user limit blank, system limit 120.9 | 1005 / 120 / 40 | **j000001** at 0 s, GPU |
| 5 | missing-nodes | nodes `-` | 1010 / 30 / 20 | `no_nodes` |
| 6 | never-one | `t_run` is `-` | 1020 / 300 / none | `no_start` |
| 4 | never-two | `t_run` is `-` | 1030 / 300 / none | `no_start` |
| 0 | alpha | user limit 60.9 | 1040 / 60 / 40 | **j000002** at 35 s, GPU |
| 8 | no-limit | user limit 0 | 1050 / 0 / 20 | `no_limit` |
| 9 | bad-runtime | ended before it started | 1060 / 30 / -1 | `bad_runtime` |
| 7 | foxtrot | | 1090 / 80 / 70 | **j000003** at 85 s, GPU |
| 2 | echo | ran from 1125.2 to 1175.8 | 1120 / 90 / 50 | **j000004** at 115 s, CPU |
| 10 | golf | submitted at 1179.9 | 1179 / 20 / 15 | **j000005** at 174 s, GPU |
| 11 | boundary | submitted at 1180.1 | 1180 / 50 / 20 | `outside_interval` |

The summary reads 12 rows and keeps 5, all from `tioga`: `no_nodes` 1, `no_limit` 1,
`no_start` 2, `bad_runtime` 1, `outside_interval` 2. Golf is inside because its submit
time is floored before the check, and boundary is outside because the end is excluded.
The kept jobs are 1 sticker, 3 tier and 1 value job.

From the repository's `experimental/` directory,

```bash
python -m federated_market prepare --trace tioga=federated_market/tests/data/trace.csv \
  --out jobs.csv --start 1000 --hours 0.05 --seed 0
```

writes

```text
job_id,job_submit_time,num_nodes,time_limit,bid,bid:corona,bid:dane,bid:matrix,bid:tioga,bid:tuolumne,requires,runtime,requested,source,user,persona
j000001,0,6,40,,1.9144,,1.3676,2.6244,0.1757,gpu,40,120,tioga,2,tier
j000002,35,4,40,,0.8425,,1.7616,4.1175,0.2943,gpu,40,60,tioga,1,sticker
j000003,85,3,70,,9.4598,,7.8678,3.4612,1.2708,gpu,70,80,tioga,6,value
j000004,115,8,50,,1.1332,0.9895,1.1972,4.7211,0.2847,,50,90,tioga,5,tier
j000005,174,1,15,,1.1469,,1.5255,3.06,0.1977,gpu,15,20,tioga,10,tier
```

Each limit is the run time: j000001 asked for 120 s and ran 40 s. The bids are step 2
(`02_bids.md`): by default one `bid:<platform>` column per platform, empty where the job
cannot run (Dane has no GPUs), and a single `bid` column with `--bids single`.

## 1.7 Generated days

`fit` and `generate` make new days of jobs from a model of the traces, instead of the
traces themselves. `fit` reads the traces and writes one profile; `generate` draws days of
jobs from it. Code: `jobs/workload.py` (`fit_profile`, `generated_rows`,
`daily_node_hours`) and `generate` in `jobs/prepare.py`. `tests/data/workload.json` is a
small profile, made up by hand.

**What a profile holds.**

1. **One stream.** The traces' jobs are merged into one stream, as the market sees them,
   over the days that every trace covers in whole; without an interval, a trace runs
   from its first submit to its last. Each job keeps its source, its second of the day,
   read at `--utc-offset` from UTC, its node count and its run time.
2. **Day types.** The days are split into thirds by the work they hold: light, medium
   and busy. Each type keeps its days' streams.

Users play no part, and a profile holds no job identity and no date.

**How a day is drawn.**

1. **Its type.** `--days 10` draws ten days of random types; `--days light,busy,busy`
   gives the types, in order.
2. **Its stream.** The day replays one of its type's streams, at random: every job
   arrives from its source at its second. Bursts, one source's jobs at most a minute
   apart, shift together by a random offset of up to `--jitter` seconds, so their
   spacing stays as it was.
3. **Refills.** Each job is refilled by a random real job of the same source and kind,
   from any day: the same quarter of the day, node class (1, 2-4, 5-16, 17-64 or wider)
   and decade of work in node-hours. It takes that job's node count and run time, and
   the run time is also its limit.
4. **Then as usual.** Ids, hardware and bids follow as in 1.5, with each burst one
   bidder. Day d starts at d x 86400 s, at midnight of the profile's hours.

**Settings.**

- `--volume`: overlays that many streams of the type a day; 2.5 overlays two, and a
  third with each of its jobs kept half the time.
- `--load`: sets the volume so that the mean day's work, in node-hours at speed 1.0, is
  that fraction of the exposed nodes over 24 hours. The mean comes from the profile
  itself, not from sampled days.
- `--spread`: varies each day's volume, log-normally; 0 by default.
- `--jitter`: how far a burst may shift, in seconds; 600 by default, and 0 replays the
  seconds as they were.
- `--nodes LOW,HIGH`: refills come only from jobs in the range. A job outside it is
  stood in for by one inside, of its source, quarter of the day and decade of work when
  there is one, at its own second; a day keeps its arrivals, and `--load` sets how busy
  it is.
- `--seed`: fixes the days. The types, streams and times come from their own generator,
  so a node range leaves them as they are.

The summary has `jobs`, `jobs:<source>` for each source and `days:<type>` for each type.

Why this shape: the market sees one stream, so the model is one stream, and a busy day is
busy for the whole federation. Jobs arrive as scripts send them, in bursts of seconds,
so every job keeps the second it arrived. Days differ in what they hold, not only in how
much: refilling each job with another of its kind makes each day new and keeps its work.

## 1.8 Modelling choices

These choices are open to revision:

- **Run time as reference work.** A recorded run time is taken as work on a machine of
  speed 1.0, the Quartz reference that the platform speeds are measured against,
  whatever machine the job ran on.
- **Every job that started is load.** Failed, timed-out and cancelled-after-start jobs
  count, with the time they used.
- **Hardware is drawn.** The traces do not say which jobs used GPUs, so hardware is
  drawn per job, with the same probability for every source.
- **The request is only carried.** A job that ran past its request runs its recorded
  time.
- **Generated days.** A day's stream comes whole from a real day of its type, refills
  match the source, quarter of the day, node class and decade of work, and bursts shift
  by up to 10 minutes. Only days that every trace covers count.
