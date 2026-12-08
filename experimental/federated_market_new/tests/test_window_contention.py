"""Window labels distinguish a preference collision from a native queue delay."""

from dataclasses import replace
from tempfile import TemporaryDirectory
from unittest import TestCase

from federated_market_new.completion import CompletionAuction
from federated_market_new.jobs import Job
from federated_market_new.platforms import Corona
from federated_market_new.queues.snapshot import KnownDurationSite
from federated_market_new.replay.recorded import DAY
from federated_market_new.studies.window_contention import (
    classify_window,
    coalesce_arrivals,
    run_case,
)


class WindowContentionTest(TestCase):
    def test_two_free_nodes_separate_pair_and_group_only_delays(self):
        jobs = [Job(str(i), 0, 1, 60, {}, user="u") for i in range(3)]
        truth = CompletionAuction({j.job_id: 10 for j in jobs}, {"u": 0})
        with TemporaryDirectory() as work:
            site = KnownDurationSite(Corona(work, share=2 / Corona.total_nodes))
            self.assertEqual(classify_window(jobs[:1], [site], 0, truth), "singleton")
            self.assertEqual(
                classify_window(jobs[:2], [site], 0, truth), "collision_without_delay"
            )
            self.assertEqual(
                classify_window(jobs, [site], 0, truth), "group_only_delay"
            )
            wide = replace(jobs[0], num_nodes=2)
            self.assertEqual(
                classify_window([wide, jobs[1]], [site], 0, truth), "pair_delay"
            )
            self.assertFalse(site.admissions)

    def test_coalescing_preserves_day_order_and_every_other_field(self):
        jobs = [
            Job(str(t), t, 1, 60, {}, user="u")
            for t in (0, 119, 120, DAY - 1, DAY, DAY + 5)
        ]
        shifted = coalesce_arrivals(jobs, 120)
        self.assertEqual(
            [j.submit_s for j in shifted],
            [119, 119, 239, DAY - 1, DAY + 119, DAY + 119],
        )
        self.assertEqual(
            [replace(b, submit_s=a.submit_s) for a, b in zip(jobs, shifted)], jobs
        )
        self.assertEqual(coalesce_arrivals(jobs, 0), jobs)

    def test_all_policies_pair_boundary_job_to_its_out_of_period_tick(self):
        job = Job("enrolled", 4 * DAY - 1, 1, 60, {}, user="u", source="corona")
        local = replace(job, job_id="local", submit_s=DAY)
        background = {"corona": [local], "tioga": [], "tuolumne": []}
        outcomes, queues, windows, stream = run_case(
            [job], {"enrolled": 10}, background, "recorded", 0, {}
        )
        self.assertEqual([r["jobs"] for r in outcomes if r["bin"] == "all"], [1, 1, 1])
        self.assertEqual([r["local_jobs"] for r in queues], [1, 1, 1])
        by_bin = {r["bin"]: r for r in windows}
        self.assertEqual(by_bin["singleton"]["measured_ticks"], 0)
        self.assertEqual(by_bin["singleton"]["cohort_jobs_admitted_after_period"], 1)
        self.assertEqual(by_bin["empty"]["measured_ticks"], 8640)
        self.assertEqual(stream["mean_shift_s"], 0)
