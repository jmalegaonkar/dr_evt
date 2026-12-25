"""Checks for the disclosure controls and which earlier finishes are transferable."""

from dataclasses import replace
from math import exp, log
from statistics import fmean
from unittest import TestCase

import numpy as np

from federated_market_new.completion import DECAY_RATES
from federated_market_new.jobs import Job
from federated_market_new.platforms import Dane, Matrix
from federated_market_new.queues.native import Site
from federated_market_new.studies.disclosure_snapshots import (
    GroupMenu,
    contention,
    delay_bin,
)
from federated_market_new.studies.five_platform_information import (
    MODELS,
    POLICIES,
    DisclosureAuction,
)


class DisclosureTest(TestCase):
    def test_transferable_finishes_exclude_needless_delays_and_fixed_losses(self):
        solo = np.array([10, 10])
        self.assertEqual(
            contention(np.array([[10, 40], [40, 10], [10, 10]]), solo), (0, 0)
        )
        self.assertEqual(contention(np.array([[10, 40], [50, 60]]), solo), (30, 0))
        self.assertEqual(
            contention(np.array([[10, 40], [40, 10], [30, 30]]), solo), (20, 3)
        )
        self.assertEqual(
            contention(np.array([[10, 10, 90], [10, 90, 10]]), np.array([10] * 3)),
            (80, 6),
        )
        self.assertEqual(
            [delay_bin(s) for s in (0, 1, 60, 61, 300, 301, 1800, 1801)],
            ["zero", "(0,1]", "(0,1]", "(1,5]", "(1,5]", "(5,30]", "(5,30]", ">30"],
        )

    def test_public_rate_and_patience_expectations_are_independent_of_reports(self):
        p = Matrix(".")
        j = Job("x", 0, 1, 3600, {"matrix": 20.0}, user="u", reference_speed=0.861)
        retained = fmean(exp(-d) for d in DECAY_RATES)
        for model in MODELS:
            scale = p.job_speed(j) if model == "speed-normalized" else 1
            for policy in POLICIES:
                a = DisclosureAuction({"u": log(2)}, model, policy)
                base = (20 if policy in ("rates", "both") else 8 * scale) / p.job_speed(
                    j
                )
                discount = 0.5 if policy in ("patience", "both") else retained
                self.assertAlmostEqual(a.value_on_site(j, p, 3600), base * discount)
                if policy in ("public", "patience"):
                    self.assertEqual(
                        a.value_on_site(j, p, 3600),
                        a.value_on_site(replace(j, bid={"matrix": 1}), p, 3600),
                    )

    def test_snapshot_argmax_matches_the_live_exact_allocator(self):
        sites = [Site(Dane(".", 1 / 1544)), Site(Matrix(".", 1 / 30))]
        sites[1].admit(0, [Job("local", 0, 1, 600, {})])
        jobs = [
            Job(i, 0, 1, 1800, {"dane": d, "matrix": m}, user=i)
            for i, d, m in (("patient", 7, 9), ("urgent", 6, 10), ("other", 8, 7))
        ]
        decay = {"patient": 0, "urgent": log(2) * 6, "other": log(2) / 2}
        menu = GroupMenu.forecast(jobs, sites, 0)
        for policy in POLICIES:
            for model in MODELS:
                a = DisclosureAuction(decay, model, policy)
                chosen = a.joint(jobs, sites, 0, guaranteed=True)
                selected = menu.best(menu.values(jobs, sites, a), len(sites))
                self.assertEqual(
                    [sites[k] for k in menu.routes[selected]],
                    [chosen[j.job_id] for j in jobs],
                )
