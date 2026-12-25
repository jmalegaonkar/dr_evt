"""Frozen-stage prices, public feasibility, and utility across repeated queue passes."""

from math import inf
from tempfile import TemporaryDirectory
from unittest import TestCase

from federated_market_new.job_type_priors import ResourceDemand
from federated_market_new.jobs import Job
from federated_market_new.platforms import CoreHourTariff, Platform
from federated_market_new.queues.native import Site
from federated_market_new.studies.shared_range_comparison import Preferences
from federated_market_new.studies.welfare_placement import (
    WelfarePass, classify_window, clearing_ticks, simulate,
)


class A(Platform):
    name, total_nodes = "a", 2
    hardware, speed = frozenset({"cpu"}), {"cpu": 1}


class B(A):
    name = "b"


def bidder(key, rates):
    job = Job(key, 0, 1, 3600, rates, frozenset({"cpu"}), runtime_s=3600)
    return job, Preferences(ResourceDemand(1, 3600), 1, inf, rates)


class WelfarePlacementTest(TestCase):
    def test_frozen_exact_match_protects_the_job_without_an_alternative(self):
        flex, f = bidder("flex", {"a": 11., "b": 10.})
        local, l = bidder("local", {"a": 9.})
        prefs = {flex.job_id: f, local.job_id: l}
        with TemporaryDirectory() as tmp:
            sites = [Site(cls(tmp, execution_tariff=CoreHourTariff(1., 1))) for cls in (A, B)]
            greedy = WelfarePass(prefs, "welfare_greedy").choose([flex, local], sites, 0)
            exact = WelfarePass(prefs, "welfare_exact_public").choose([flex, local], sites, 0)
        self.assertEqual([(x.job_id, x.platform) for x in greedy], [("flex", "a")])
        self.assertEqual({x.job_id: (x.platform, x.charge) for x in exact},
                         {"flex": ("b", 1.), "local": ("a", 2.)})
        self.assertEqual(classify_window([[10., 9.], [8., None]]), "shared_best_mixed_fallback")

    def test_winning_a_later_pass_can_lower_bill_at_the_same_finish(self):
        high, h = bidder("high", {"a": 10.})
        low, l = bidder("low", {"a": 7.})
        shaded, _ = bidder("high", {"a": 2.})
        prefs = {high.job_id: h, low.job_id: l}
        with TemporaryDirectory() as tmp:
            profiles = {"a": A(tmp, execution_tariff=CoreHourTariff(1., 1))}
            ticks = clearing_ticks([high, low])
            truth, _ = simulate([high, low], prefs, profiles, ticks, "welfare_exact_public")
            changed, _ = simulate([shaded, low], prefs, profiles, ticks, "welfare_exact_public")
        self.assertEqual((truth[0].finish_s, changed[0].finish_s), (3600, 3600))
        self.assertEqual((truth[0].charge, changed[0].charge), (7., 1.))

    def test_optional_nonpositive_job_exits_its_window(self):
        job, pref = bidder("no-gain", {"a": .5})
        with TemporaryDirectory() as tmp:
            profiles = {"a": A(tmp, execution_tariff=CoreHourTariff(1., 1))}
            outcomes, _ = simulate([job], {job.job_id: pref}, profiles,
                                   clearing_ticks([job]), "welfare_exact_public")
        self.assertIsNone(outcomes[0].platform)
