"""Construct two five-site arrival streams from local-clock slices of LC samples."""

import csv
from collections import Counter
from dataclasses import dataclass
from datetime import datetime
from random import Random
from zoneinfo import ZoneInfo

from ..jobs import Job
from ..platforms import execution_seconds, federation
from .traces import drop_reason, read_lc

WARMUP_S = 2 * 3600
DURATION_S = 12 * 3600
SHARE = 0.5
PACIFIC = ZoneInfo("America/Los_Angeles")


def slices(trio_day, dane, matrix, hour):
    inputs = {
        "corona": ("corona_9_9_pseudonymized.csv", trio_day),
        "tioga": ("tioga_9_9_pseudonymized.csv", trio_day),
        "tuolumne": ("tuo_9_9_pseudonymized.csv", trio_day),
        "dane": dane,
        "matrix": matrix,
    }
    return {
        k: (filename, datetime.fromisoformat(day).replace(hour=hour, tzinfo=PACIFIC))
        for k, (filename, day) in inputs.items()
    }


PAIRINGS = {
    "A": slices(
        "2026-09-08",
        ("dane_sample_2.csv", "2026-11-28"),
        ("matrix_sample_1.csv", "2026-12-14"),
        0,
    ),
    "B": slices(
        "2026-09-06",
        ("dane_sample_3.csv", "2026-12-05"),
        ("matrix_sample_2.csv", "2026-11-10"),
        2,
    ),
}


# Four more daytime streams for studies that need workload replication. Each
# takes a different trace day per site, picked for coverage before any result.
_FILES = {
    "corona": "corona_9_9_pseudonymized.csv",
    "tioga": "tioga_9_9_pseudonymized.csv",
    "tuolumne": "tuo_9_9_pseudonymized.csv",
}


def _daytime(**days):
    return {
        site: (filename, datetime.fromisoformat(day).replace(hour=8, tzinfo=PACIFIC))
        for site, (filename, day) in days.items()
    }


EXTRA_PAIRINGS = {
    "C": _daytime(
        corona=(_FILES["corona"], "2026-09-04"),
        tioga=(_FILES["tioga"], "2026-09-04"),
        tuolumne=(_FILES["tuolumne"], "2026-09-07"),
        dane=("dane_sample_1.csv", "2026-12-14"),
        matrix=("matrix_sample_1.csv", "2026-12-10"),
    ),
    "D": _daytime(
        corona=(_FILES["corona"], "2026-08-20"),
        tioga=(_FILES["tioga"], "2026-08-07"),
        tuolumne=("tuo_sample_1.csv", "2026-11-10"),
        dane=("dane_sample_2.csv", "2026-11-27"),
        matrix=("matrix_sample_2.csv", "2026-11-09"),
    ),
    "E": _daytime(
        corona=(_FILES["corona"], "2026-08-12"),
        tioga=(_FILES["tioga"], "2026-08-04"),
        tuolumne=("tuo_sample_1.csv", "2026-11-09"),
        dane=("dane_sample_1.csv", "2026-12-12"),
        matrix=("matrix_sample_1.csv", "2026-12-11"),
    ),
    "F": _daytime(
        corona=(_FILES["corona"], "2026-09-03"),
        tioga=(_FILES["tioga"], "2026-09-02"),
        tuolumne=("tuo_sample_2.csv", "2026-12-03"),
        dane=("dane_sample_3.csv", "2026-12-05"),
        matrix=("matrix_sample_2.csv", "2026-11-17"),
    ),
}


@dataclass
class Workload:
    bidders: list
    local: dict
    manifest: list


def load_slice(trace_dir, pairing, rate_model, *, rate_seed=0, profiles=None):
    if profiles is None:
        profiles = federation(".", share=SHARE)
    bidders, local, manifest = [], {name: [] for name in profiles}, []
    slices_by_site = {**PAIRINGS, **EXTRA_PAIRINGS}[pairing]
    for name, (filename, start) in slices_by_site.items():
        path = trace_dir / filename
        source = profiles[name]
        start_s = int(start.timestamp())
        counts = Counter()
        seen = set()
        with path.open(newline="", encoding="utf-8") as stream:
            for row, raw in zip(
                read_lc(name, path), csv.DictReader(stream), strict=True
            ):
                t = row.submit - start_s
                if not 0 <= t < DURATION_S:
                    continue
                counts["rows"] += 1
                reason = drop_reason(row)
                if reason is None and row.nodes > source.exposed_nodes:
                    reason = "source_too_wide"
                if reason:
                    counts[reason] += 1
                    continue
                if row.identity in seen or not row.user:
                    raise ValueError(
                        f"{name}: ambiguous trace identity or missing account"
                    )
                seen.add(row.identity)
                key = f"{name}/{row.identity}"
                enrolled = raw["event.outcome"] == "COMPLETED"
                rates = {}
                if enrolled and rate_model != "none":
                    for k, dest in profiles.items():
                        if row.nodes <= dest.exposed_nodes:
                            label = f"five-rate-v1/{key}/{k}"
                            if rate_seed:
                                label = f"{label}/draw/{rate_seed}"
                            rate = Random(label).uniform(6, 10)
                            if rate_model == "speed-normalized":
                                rate *= dest.speed["cpu"] / source.speed["cpu"]
                            rates[k] = rate
                job = Job(
                    key,
                    t,
                    row.nodes,
                    row.limit,
                    rates,
                    runtime_s=row.runtime,
                    source=name,
                    user=f"{name}/{row.user}",
                    reference_speed=source.speed["cpu"],
                )
                expected = min(row.limit, row.runtime)
                if (
                    source.run_time(job) != row.limit
                    or execution_seconds(job, source) != expected
                ):
                    raise AssertionError(
                        "source duration or wall limit did not round-trip"
                    )
                if enrolled:
                    bidders.append(job)
                else:
                    local[name].append(job)
                cohort = "enrolled" if enrolled else "local"
                phase = "warm" if t < WARMUP_S else "measured"
                counts[f"{phase}_{cohort}"] += 1
                counts[f"runtime_capped_{cohort}"] += int(row.runtime > row.limit)
        if not counts["rows"]:
            raise ValueError(f"{name}: no arrivals in the slice from {start}")
        local[name].sort(key=lambda j: j.submit_s)
        manifest.append(
            dict(
                pairing=pairing,
                site=name,
                file=filename,
                start=start.isoformat(),
                nodes=source.exposed_nodes,
                tariff=source.price_per_node_hour,
                cpu_speed=source.speed["cpu"],
                **{
                    key: counts[key]
                    for key in (
                        "rows",
                        "no_nodes",
                        "no_limit",
                        "no_start",
                        "bad_runtime",
                        "source_too_wide",
                        "warm_enrolled",
                        "warm_local",
                        "measured_enrolled",
                        "measured_local",
                        "runtime_capped_enrolled",
                        "runtime_capped_local",
                    )
                },
            )
        )
    # Preserve file order for same-site ties and use public site order across sites.
    bidders.sort(key=lambda j: (j.submit_s, j.source))
    return Workload(bidders, local, manifest)
