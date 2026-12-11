"""Check that scenario contrasts change only their intended workload inputs."""

from collections import Counter
from dataclasses import replace
from math import exp
from unittest import TestCase

from federated_market_new.completion import DECAY_RATES
from federated_market_new.market import CLEARING_SECONDS
from federated_market_new.platforms import Tioga, execution_seconds
from federated_market_new.replay.scenarios import (
    JOBS_PER_BLOCK,
    LOCAL_SECONDS,
    MEASURED_BLOCKS,
    MEASURE_FROM,
    SOLVER,
    Scenario,
    patience_by_user,
    scenario_profiles,
    scenario_workload,
)
from federated_market_new.studies.synthetic_utility import PopulationAuction, run_case


class SyntheticUtilityTest(TestCase):
    def setUp(self):
        self.profiles = scenario_profiles()
        self.base = Scenario("spread", "light", "broad", 0.25)

    def workload(self, **changes):
        return scenario_workload(5, replace(self.base, **changes), self.profiles)

    def test_arrival_pairing_and_measurement_cohort(self):
        spread, values, local = self.workload()
        burst, other_values, other_local = self.workload(arrivals="burst")
        self.assertEqual(other_values, values)
        self.assertEqual(local, other_local)
        self.assertEqual(
            [replace(j, submit_s=b.submit_s) for j, b in zip(spread, burst)], burst
        )
        for jobs, per_tick in ((spread, 1), (burst, JOBS_PER_BLOCK)):
            measured = [j for j in jobs if j.submit_s >= MEASURE_FROM]
            self.assertEqual(len(measured), MEASURED_BLOCKS * JOBS_PER_BLOCK)
            self.assertEqual(set(Counter(j.user for j in measured).values()), {6})
            ticks = Counter(-(-j.submit_s // CLEARING_SECONDS) for j in measured)
            self.assertEqual(set(ticks.values()), {per_tick})

    def test_eligibility_and_local_load_are_separate(self):
        broad, values, local = self.workload()
        jobs, other_values, other_local = self.workload(eligibility="restricted")
        self.assertEqual(other_values, values)
        self.assertEqual(other_local, local)
        self.assertNotIn(SOLVER, Tioga.hardware)
        self.assertEqual([replace(j, requires=frozenset()) for j in jobs], broad)
        options = Counter(
            tuple(name for name, p in self.profiles.items() if p.fits(j)) for j in jobs
        )
        half = len(jobs) // 2
        self.assertEqual(options, {tuple(self.profiles): half, ("tioga",): half})
        heavy_jobs, heavy_values, heavy = self.workload(local_load="heavy")
        self.assertEqual((heavy_jobs, heavy_values), (broad, values))
        for name, profile in self.profiles.items():
            for a, b in zip(local[name], heavy[name], strict=True):
                self.assertEqual(replace(a, limit_s=b.limit_s), b)
                self.assertEqual(execution_seconds(a, profile), LOCAL_SECONDS["light"])
                self.assertEqual(execution_seconds(b, profile), LOCAL_SECONDS["heavy"])

    def test_blind_prior_matches_population_and_type_is_fixed_per_user(self):
        jobs, values, _ = self.workload()
        job = jobs[0]
        for short_fraction in (0.25, 0.75):
            decay = patience_by_user(5, short_fraction)
            self.assertEqual(set(decay), {j.user for j in jobs})
            counts = Counter(decay.values())
            self.assertEqual(counts[DECAY_RATES[0]], counts[DECAY_RATES[1]])
            self.assertEqual(counts[DECAY_RATES[2]], counts[DECAY_RATES[3]])
            self.assertEqual(2 * counts[DECAY_RATES[0]] / len(decay), short_fraction)
            blind = PopulationAuction(values, short_fraction)
            self.assertFalse(blind.user_decay)
            expected = sum(exp(-r / 2) for r in decay.values()) / len(decay)
            self.assertAlmostEqual(
                blind.reported_value(job, 1800), values[job.job_id] * expected
            )

    def test_singleton_clearing_charges_tariff_even_with_a_local_backlog(self):
        case = replace(self.base, local_load="heavy", eligibility="restricted")
        _, arms, effects = run_case((case, 0))
        for row in arms:
            self.assertEqual(row["jobs"], MEASURED_BLOCKS * JOBS_PER_BLOCK)
            self.assertEqual(row["local_jobs"], MEASURED_BLOCKS * len(self.profiles))
            self.assertGreater(row["local_wait_min"], 0)
            self.assertEqual((row["above_tariff"], row["below_tariff"]), (0, 0))
        comparison = next(
            r for r in effects
            if r["before"] == "sequential/posted" and r["half_life_min"] == "all"
        )
        self.assertEqual(comparison["switched"], 0)
        self.assertEqual(comparison["utility_delta"], 0)
