"""Load the paired enrolled and background streams from the recorded LC traces."""

import csv
import os
from datetime import datetime
from math import floor
from pathlib import Path
from random import Random
from zoneinfo import ZoneInfo

from ..jobs import Job
from ..platforms import execution_seconds, federation
from .traces import drop_reason, read_lc

TRACE_STEMS = {"corona": "corona", "tioga": "tioga", "tuolumne": "tuo"}
# Every study reads its traces here unless told otherwise. Set the variable to use
# another folder, such as one written by replay.synthetic_traces.
TRACE_DIR = Path(
    os.environ.get("FEDERATED_MARKET_TRACES")
    or Path(__file__).resolve().parents[1] / "lc_traces"
)
START = int(datetime(2026, 9, 5, tzinfo=ZoneInfo("America/Los_Angeles")).timestamp())
DAY = 86400


def load_workload(trace_dir):
    """Return enrolled jobs, instantaneous-completion values, and local attempts by site."""
    selected = []
    profiles = federation(".", names=TRACE_STEMS)
    for site, stem in TRACE_STEMS.items():
        path = trace_dir / f"{stem}_9_9_pseudonymized.csv"
        with path.open(newline="") as stream:
            for row, raw in zip(
                read_lc(site, path), csv.DictReader(stream), strict=True
            ):
                if START <= row.submit < START + 4 * DAY and drop_reason(row) is None:
                    selected.append((row, raw["event.outcome"] == "COMPLETED"))
    jobs, base, background = [], {}, {k: [] for k in TRACE_STEMS}
    selected.sort(key=lambda entry: (entry[0].submit, entry[0].source, entry[0].order))
    for row, success in selected:
        if not row.user:
            raise ValueError("recorded user required for per-user patience")
        key = f"{row.source}/{row.identity}"
        speed = profiles[row.source].speed["cpu"]
        work_s = floor(row.runtime * speed)
        job = Job(
            key,
            row.submit - START,
            row.nodes,
            work_s,
            {},
            runtime_s=work_s,
            user=f"{row.source}/{row.user}",
            source=row.source,
        )
        if execution_seconds(job, profiles[row.source]) != row.runtime:
            raise ValueError(
                "reference duration does not reproduce the recorded runtime"
            )
        if not success:
            background[row.source].append(job)
            continue
        jobs.append(job)
        rate = Random(f"trace-completion-value/{key}").uniform(6, 10)
        base[key] = rate * job.num_nodes * work_s / 3600
    if not jobs:
        raise ValueError("no successful jobs in the replay interval")
    return jobs, base, background
