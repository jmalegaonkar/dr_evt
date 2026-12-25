"""Check that forecast and objective can each change the same arrival's route."""

from types import SimpleNamespace
from unittest import TestCase

from federated_market_new.completion import CompletionAuction
from federated_market_new.jobs import Job
from federated_market_new.platforms import Corona
from federated_market_new.studies.forecast_objective import choose_arrival
from federated_market_new.studies.performance_dispatch import dispatch_by_turnaround


def site(name, price, native_wait, dispatcher_wait):
    profile = Corona(".")
    profile.name = name
    profile.price_per_node_hour = price
    window = SimpleNamespace(
        current_time=0,
        shadow_time=0,
        available_nodes=0,
        releases=[SimpleNamespace(nodes_released=1, time=dispatcher_wait)],
    )
    return SimpleNamespace(
        profile=profile,
        quote_starts=lambda now, jobs: [now + native_wait],
        sim=SimpleNamespace(
            get_backfill_window=lambda: window,
            get_prediction_horizon=lambda efficiency: 0,
        ),
    )


class ForecastObjectiveTest(TestCase):
    def test_forecast_and_objective_each_change_destination(self):
        job = Job("job", 0, 1, 3600, {}, user="patient")
        auction = CompletionAuction({"job": 1}, {"patient": 0})
        cheap = site("cheap", 2, 100, 10)
        expensive = site("expensive", 3, 10, 100)
        sites = [expensive, cheap]
        for forecast, fastest in [("native", expensive), ("dispatcher", cheap)]:
            with self.subTest(forecast=forecast):
                self.assertEqual(
                    choose_arrival(
                        [job],
                        sites,
                        0,
                        forecast=forecast,
                        objective="turnaround",
                        auction=None,
                    ),
                    {"job": fastest},
                )
                # Both predicted surpluses are negative; guaranteed service picks the larger one.
                self.assertEqual(
                    choose_arrival(
                        [job],
                        sites,
                        0,
                        forecast=forecast,
                        objective="surplus",
                        auction=auction,
                    ),
                    {"job": cheap},
                )
        self.assertEqual(dispatch_by_turnaround([job], sites, 0), {"job": cheap})
        self.assertEqual(
            auction.joint([job], sites, 0, guaranteed=True), {"job": cheap}
        )

    def test_personalized_surplus_values_the_selected_forecast(self):
        job = Job("urgent", 0, 1, 60, {}, user="u")
        auction = CompletionAuction({"urgent": 4}, {"u": 1})
        left, right = site("left", 1, 0, 3600), site("right", 1, 3600, 0)
        for forecast, expected in [("native", left), ("dispatcher", right)]:
            with self.subTest(forecast=forecast):
                route = choose_arrival(
                    [job],
                    [left, right],
                    0,
                    forecast=forecast,
                    objective="surplus",
                    auction=auction,
                )
                self.assertEqual(route, {"urgent": expected})

    def test_cheapest_breaks_bill_ties_by_finish(self):
        job = Job("job", 0, 1, 60, {})
        expensive = site("expensive", 2, 0, 0)
        slow = site("slow", 1, 400, 400)
        fast = site("fast", 1, 100, 100)
        sites = [expensive, slow, fast]
        self.assertEqual(
            choose_arrival([job], sites, 0, forecast="dispatcher", objective="cheapest"),
            {"job": fast},
        )

    def test_completion_utility_pays_a_higher_tariff_only_for_higher_score(self):
        job = Job("job", 0, 1, 60, 0.0)
        expensive = site("expensive", 2, 0, 0)
        cheap = site("cheap", 1, 120, 120)
        for deadline, expected in [(100, expensive), (200, cheap), (50, cheap)]:
            with self.subTest(deadline=deadline):
                chosen = choose_arrival(
                    [job],
                    [expensive, cheap],
                    0,
                    forecast="dispatcher",
                    objective="retention",
                    completion_value=lambda _, elapsed: float(elapsed < deadline),
                )
                self.assertEqual(chosen, {"job": expected})

    def test_equal_scores_follow_platform_order_and_exclude_incompatible_sites(self):
        job = Job("gpu", 0, 1, 60, {}, requires={"gpu"}, user="u")
        auction = CompletionAuction({"gpu": 3}, {"u": 1})
        incompatible = site("cpu", 0, 0, 0)
        incompatible.profile.hardware = {"cpu"}
        first, second = site("first", 1, 20, 20), site("second", 1, 20, 20)
        for forecast in ["native", "dispatcher"]:
            for objective in ["turnaround", "surplus"]:
                with self.subTest(forecast=forecast, objective=objective):
                    route = choose_arrival(
                        [job],
                        [incompatible, first, second],
                        0,
                        forecast=forecast,
                        objective=objective,
                        auction=auction,
                    )
                    self.assertEqual(route, {"gpu": first})
