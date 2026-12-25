"""Check core-hour billing and the information available to each cutoff policy."""

from dataclasses import replace
from unittest import TestCase
from unittest.mock import patch

import numpy as np

from federated_market_new.job_type_priors.model import (
    CompletionCurve,
    JobType,
    ResourceDemand,
)
from federated_market_new.jobs import Job
from federated_market_new.platforms import LC_CORE_HOUR_TARIFFS, federation
from federated_market_new.queues.native import Site
from federated_market_new.replay.five_platforms import WARMUP_S, Workload
from federated_market_new.studies.cutoff_replay import (
    CUTOFF_RANGE_S,
    forecast_values,
    public_retention,
    replay_task,
)


class CutoffReplayTest(TestCase):
    def test_all_policies_keep_the_same_measured_cohort(self):
        local = {s: [] for s in LC_CORE_HOUR_TARIFFS}
        local["dane"].append(Job("local", WARMUP_S, 1, 60, 0, runtime_s=20))
        jobs = [
            Job(str(i), t, 1, 900, {}, runtime_s=120, source="corona")
            for i, t in enumerate((0, WARMUP_S, WARMUP_S, WARMUP_S + 1))
        ]
        with patch(
            "federated_market_new.studies.cutoff_replay.load_slice",
            return_value=Workload(jobs, local, []),
        ):
            runs, queues, pairs, checks, draws = replay_task(None, "fixture", 0)
        self.assertEqual([row["jobs"] for row in runs], [3] * 4)
        self.assertEqual(sum(row["local_jobs"] for row in queues), 4)
        self.assertEqual(draws[0]["jobs"], 3)
        self.assertEqual(checks[0]["groups"], 2)
        for phase in ("realized", "forecast"):
            self.assertEqual(
                sum(
                    row["jobs"]
                    for row in pairs
                    if row["phase"] == phase and row["baseline"] == "slope"
                ),
                3,
            )

    def test_whole_node_bill_uses_destination_cores_and_actual_runtime(self):
        profiles = federation(".", execution_tariffs=LC_CORE_HOUR_TARIFFS)
        expected = dict(
            tioga=7.6992, tuolumne=0.7584, corona=2.9136, matrix=7.2688, dane=0.6384
        )
        for site, p in profiles.items():
            # Four nodes for half an hour, with a four-hour wall limit.
            j = Job("j", 0, 4, 14400, 0, runtime_s=1800, reference_speed=p.speed["cpu"])
            self.assertAlmostEqual(p.cost(j), 2 * expected[site])
            native = Site(p)
            native.admit(120, [j])
            (row,) = native.outcomes(120)
            self.assertEqual(row.finish_s - row.start_s, 1800)
            self.assertAlmostEqual(row.charge, 2 * expected[site])
        self.assertEqual(federation(".")["tioga"].price_per_node_hour, 2.7)

    def test_public_expectation_matches_uniform_integration(self):
        low, high = CUTOFF_RANGE_S
        endpoints = np.linspace(low, high, 10001)
        beta = (endpoints[:-1] + endpoints[1:]) / 2
        for elapsed in (0, low / 2, low, (high + low) / 2, high, high * 2):
            numeric = np.maximum(0, 1 - elapsed / beta).mean()
            self.assertAlmostEqual(
                public_retention(np.array([elapsed]))[0], numeric, places=6
            )

    def test_identical_disclosed_slopes_hide_different_cutoffs(self):
        first = JobType(ResourceDemand(1, 3600), False, 2, 7200, CompletionCurve.LINEAR)
        second = replace(first, baseline_value=3, patience_s=10800)
        t = np.array([[3600], [9000]])
        for policy in ("slope", "public"):
            np.testing.assert_allclose(
                forecast_values(t, [first], policy),
                forecast_values(t, [second], policy),
            )
        for typ, wanted in ((first, [1, 0]), (second, [2, 0.5])):
            np.testing.assert_allclose(forecast_values(t, [typ], "full")[:, 0], wanted)
