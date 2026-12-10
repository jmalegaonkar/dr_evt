"""One submission changes its report; all utility comparisons use its true type."""

from unittest import TestCase
from unittest.mock import patch

from federated_market_new.completion import DECAY_RATES, CompletionAuction
from federated_market_new.jobs import Job
from federated_market_new.platforms import Platform
from federated_market_new.studies.monetary_reports import target_rows
from federated_market_new.studies.unilateral_reports import (
    ForecastCache,
    ReplaySite,
    Report,
    ReportedAuction,
    evaluate,
    replay_report,
    reports,
    truthful_stream,
)


class TwoNodeSite(Platform):
    name = "two"
    hardware = frozenset({"cpu"})
    total_nodes = 2
    speed = {"cpu": 1}
    price_per_node_hour = 1


class SingleReportTest(TestCase):
    def test_patient_underbid_can_lose_credits_at_posted_rates(self):
        class Cheap(TwoNodeSite):
            name = "A"
            hardware = frozenset({"cpu", "A"})

        class Dear(TwoNodeSite):
            name = "B"
            hardware = frozenset({"cpu", "B"})
            price_per_node_hour = 5

        jobs = [
            Job("target", 0, 1, 3600, {}, user="patient"),
            Job("a1", 0, 1, 3600, {}, requires={"A"}, user="patient"),
            Job("a2", 0, 1, 3600, {}, requires={"A"}, user="patient"),
            Job("b1", 0, 1, 3600, {}, requires={"B"}, user="patient"),
        ]
        values = {"target": 30, "a1": 20, "a2": 18, "b1": 100}
        args = jobs, values, {"A": [], "B": []}, {"patient": 0}
        with patch(
            "federated_market_new.studies.unilateral_reports.federation",
            return_value={"A": Cheap("."), "B": Dear(".")},
        ):
            truth = truthful_stream(*args)
            rows = target_rows(*args, truth, 0, [("shared", 1, jobs[0])])
        half = next(r for r in rows if r["scale"] == 0.5)
        self.assertEqual((half["truthful_site"], half["reported_site"]), ("A", "B"))
        self.assertEqual((half["truthful_pass"], half["reported_pass"]), (1, 2))
        self.assertEqual((half["truthful_value"], half["realized_value"]), (30, 30))
        self.assertEqual(half["delta_posted_utility"], -4)

    def test_quote_reuse_distinguishes_admission_histories(self):
        class OneNodeSite(TwoNodeSite):
            total_nodes = 1

        jobs = [
            Job(name, 0, 1, seconds, {})
            for name, seconds in (("long", 3600), ("short", 30), ("probe", 60))
        ]
        long, short, probe = jobs
        cache = ForecastCache()
        reference = ReplaySite(OneNodeSite("."), [], cache)
        reference.admit(0, [long])
        self.assertEqual(reference.quote_starts(0, [probe]), [3600])
        for previous, expected in ((long, 3600), (short, 30)):
            site = ReplaySite(OneNodeSite("."), [], ForecastCache(cache))
            site.admit(0, [previous])
            self.assertEqual(site.quote_starts(0, [probe]), [expected])

    def test_reporting_changes_only_one_job_and_keeps_its_true_type(self):
        a, b = (Job(key, 0, 1, 3600, {}, user="one-user") for key in ("a", "b"))
        auction = ReportedAuction(
            {"a": 10, "b": 7}, {"one-user": 0}, "a", Report("value", 0.5, 0)
        )
        self.assertEqual(auction.reported_value(a, 3600), 5)
        self.assertEqual(auction.true_value(a, 3600), 10)
        self.assertEqual(auction.reported_value(b, 3600), 7)
        menu = list(reports(DECAY_RATES[0]))
        self.assertEqual(len(menu), 6)
        self.assertEqual(len(set(menu)), 6)
        self.assertTrue(all(r.scale == 1 or r.decay == DECAY_RATES[0] for r in menu))

    def test_changed_report_allows_later_local_backfill_to_delay_target(self):
        class FourNodes(TwoNodeSite):
            total_nodes = 4

        target = Job("target", 0, 2, 2, {}, user="u")
        head = Job("wide", 0, 4, 10, {}, user="u")
        next_window = Job("later", 30, 1, 1, {}, user="u")
        local = [
            Job("long", 0, 2, 10, {}),
            Job("short", 0, 1, 3, {}),
            Job("backfill", 1, 1, 8, {}),
        ]
        values = {"target": 10, "wide": 8, "later": 1}
        report = Report("value", 0.5, 0)
        with patch(
            "federated_market_new.studies.unilateral_reports.federation",
            return_value={"two": FourNodes(".")},
        ):

            def simulate(background):
                args = (
                    [target, head, next_window],
                    values,
                    {"two": background},
                    {"u": 0},
                )
                truth = truthful_stream(*args)
                changed = replay_report(*args, truth, target, report)
                self.assertEqual(
                    changed, replay_report(*args, truth, target, report, full=True)
                )
                return truth.outcomes["target"].start, changed.start

            # When the target leads the queue it reserves two nodes at t=3.
            # Shading puts the wide head first. The later native arrival can
            # now backfill until t=9, leaving the target behind the wide head.
            self.assertEqual(simulate(local), (3, 20))
            self.assertEqual(simulate(local[:2]), (3, 3))

    def test_delaying_until_second_pass_preserves_time_and_changes_vcg_bill(self):
        jobs = [
            Job("target", 0, 1, 3600, {}, user="owner"),
            Job("peer", 0, 1, 3600, {}, user="owner"),
            Job("later", 60, 1, 60, {}, user="owner"),
        ]
        base = {"target": 10, "peer": 9, "later": 1}
        args = jobs, base, {"two": []}, {"owner": 0}
        with patch(
            "federated_market_new.studies.unilateral_reports.federation",
            return_value={"two": TwoNodeSite(".")},
        ):
            truth = truthful_stream(*args)
            target = jobs[0]
            old = truth.outcomes[target.job_id]
            report = Report("value", 0.5, 0)
            sim_args = (*args, truth, target, report)
            changed = replay_report(*sim_args)
            self.assertEqual(changed, replay_report(*sim_args, full=True))
        self.assertEqual(
            truth.stratum_by_job,
            {"target": "shared", "peer": "shared", "later": "unshared"},
        )
        self.assertEqual((old.pass_no, changed.pass_no), (1, 2))
        self.assertEqual((old.vcg, changed.vcg), (9, 1))
        true_value = CompletionAuction(base, {"owner": 0}).true_value
        posted, vcg = (
            evaluate(target, old, [(report, changed)], bill, "any", true_value)
            for bill in ("posted", "vcg")
        )
        self.assertEqual(posted["gain"], 0)
        self.assertEqual(
            (vcg["gain"], vcg["finish_delta"], vcg["bill_delta"]), (8, 0, -8)
        )
