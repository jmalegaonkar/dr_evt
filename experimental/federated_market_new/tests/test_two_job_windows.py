from pathlib import Path
from tempfile import TemporaryDirectory
from types import SimpleNamespace
from unittest import TestCase

from federated_market_new.jobs import Job
from federated_market_new.job_type_priors import CompletionCurve
from federated_market_new.platforms import Corona
from federated_market_new.studies.two_job_windows import (
    ReferenceSite,
    analyze_pair,
    summarize,
)


class TwoJobWindowTest(TestCase):
    def test_a_shared_queue_and_a_deadline_tradeoff_on_the_same_snapshot(self):
        with TemporaryDirectory() as tmp:
            sites = []
            for name in ("fast", "busy"):
                p = Corona(".", share=1 / Corona.total_nodes)
                p.name = name
                sites.append(ReferenceSite(p, Path(tmp)))
            sites[1].admit(0, [Job("prior", 0, 1, 1800, 0, runtime_s=1800)])
            pair = [
                SimpleNamespace(
                    job=Job(name, t, 1, 600, 0, runtime_s=600),
                    typ=SimpleNamespace(
                        curve=CompletionCurve.CUTOFF, patience_s=deadline
                    ),
                )
                for name, t, deadline in (("patient", 1, 3600), ("urgent", 2, 900))
            ]
            window, routes = analyze_pair(pair, sites, 30)
            self.assertEqual(len(routes), 4)
            (fast,) = [r for r in routes if r["chosen_turnaround"]]
            (utility,) = [r for r in routes if r["chosen_utility"]]
            self.assertEqual((fast["platform_a"], fast["platform_b"]), ("fast", "fast"))
            self.assertEqual(
                (utility["platform_a"], utility["platform_b"]), ("busy", "fast")
            )
            self.assertEqual((fast["turn_a_s"], fast["turn_b_s"]), (629, 1228))
            self.assertEqual((utility["turn_a_s"], utility["turn_b_s"]), (2399, 628))
            self.assertEqual(window["exchangeable_earliest"], 1)
            self.assertEqual(window["incompatible_best_scores"], 0)
            self.assertEqual(window["extra_hard_deadlines"], 1)
            self.assertEqual(window["max_hard_deadlines"], 2)
            self.assertEqual(
                [r["hard_deadlines_met"] for r in summarize([window], routes)], [1, 2]
            )
            self.assertEqual([len(s.admissions) for s in sites], [0, 1])
