import csv
from math import ceil
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest import TestCase

from federated_market_new.job_type_priors import (
    CompletionCurve,
    JobType,
    ResourceDemand,
)
from federated_market_new.jobs import Job
from federated_market_new.platforms import federation
from federated_market_new.replay.posted_rate_population import extend_day
from federated_market_new.replay.three_curve_population import (
    Sample,
    TARGET_LOAD,
    calibrate_starting_values,
    read_samples,
    sample_traces,
    size_federation,
    write_csv,
)


class ThreeCurvePopulationTest(TestCase):
    def test_cost_plus_uses_cheapest_compatible_execution_and_freezes_value(self):
        job = Job("gpu", 0, 2, 7200, 0.0, requires={"gpu"}, runtime_s=3600)
        demand = ResourceDemand(2, 3600, "fixture.csv")
        typ = JobType(demand, True, 4.0, 36000, CompletionCurve.LINEAR)
        raw = Sample(job, typ, "fixture.csv", 1, 0)
        capacity = [
            dict(platform="dane", share=1.0),  # CPU only
            dict(platform="tuolumne", share=1 / 1152),  # too narrow
            dict(platform="corona", share=1.0),
            dict(platform="tioga", share=1.0),
        ]
        (calibrated,) = calibrate_starting_values([raw], capacity)
        bill = 0.1203 * 64 * 2 * ceil(3600 / 7.042) / 3600
        self.assertAlmostEqual(calibrated.reference_bill_credits, bill)
        self.assertAlmostEqual(calibrated.typ.baseline_value, bill + 4)
        self.assertEqual(raw.typ.baseline_value, 4)
        with TemporaryDirectory() as tmp:
            path = Path(tmp) / "jobs.csv"
            write_csv(path, [calibrated.to_row()])
            self.assertEqual(read_samples(path), [calibrated])
            with self.assertRaisesRegex(ValueError, "already calibrated"):
                calibrate_starting_values(read_samples(path), capacity)

    def test_sample_uses_distinct_jobs_and_round_trips_all_three_curves(self):
        header = (
            "event.outcome",
            "t_submit",
            "t_run",
            "t_inactive",
            "time_limit",
            "job.node.count",
            "job.id",
            "user.name",
        )
        with TemporaryDirectory() as tmp:
            folder = Path(tmp)
            for group, indices in ((1, range(25)), (2, range(20, 50))):
                with (folder / f"corona_{group}.csv").open("w", newline="") as stream:
                    writer = csv.writer(stream)
                    writer.writerow(header)
                    for i in indices:
                        writer.writerow(
                            (
                                "COMPLETED",
                                86400 + i,
                                86500 + i,
                                86600 + i,
                                200,
                                25,
                                i,
                                "user",
                            )
                        )
            profiles = federation(".")
            samples, sources = sample_traces(folder, profiles, 50, 0)
            self.assertEqual(len({s.job.job_id for s in samples}), 50)
            self.assertEqual(sum(f["duplicates"] for f in sources), 5)
            self.assertEqual(
                {s.typ.curve.name for s in samples}, {"LINEAR", "CUTOFF", "EXPONENTIAL"}
            )
            saved = folder / "saved"
            saved.mkdir()
            path = saved / "jobs.csv"
            write_csv(path, [s.to_row() for s in samples])
            self.assertEqual(read_samples(path), samples)
            cap = size_federation(samples, profiles)
            shares = federation(".", share={r["platform"]: r["share"] for r in cap})
            self.assertTrue(
                all(any(p.fits(s.job) for p in shares.values()) for s in samples)
            )
            self.assertTrue(all(r["planned_load"] <= TARGET_LOAD for r in cap))

            # A larger time-only cohort must retain each original arrival and type.
            write_csv(path, [s.to_row() for s in samples[:10]])
            extended, files = extend_day(path, folder, profiles, 25, 0)
            by_id = {s.job.job_id: s.to_row(time_only=True) for s in extended}
            self.assertEqual(len(by_id), 25)
            self.assertEqual(sum(f["added"] for f in files), 15)
            self.assertTrue(
                all(
                    by_id[s.job.job_id] == s.to_row(time_only=True)
                    for s in samples[:10]
                )
            )
            write_csv(path, list(by_id.values()))
            self.assertEqual(read_samples(path, time_only=True), extended)
            self.assertFalse(
                any(
                    "credit" in key or "value" in key
                    for key in next(iter(by_id.values()))
                )
            )
