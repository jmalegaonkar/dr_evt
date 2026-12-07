"""Paired synthetic streams use the same jobs, values and patience draws."""

from collections import Counter
from unittest import TestCase

from federated_market_new.completion import draw_patience
from federated_market_new.replay.synthetic import timing_workload


class SyntheticWorkloadTest(TestCase):
    def test_paired_user_types(self):
        jobs, values, types = timing_workload(17, "spread")
        burst, other_values, other_types = timing_workload(17, "burst")
        self.assertEqual(values, other_values)
        self.assertEqual(types, other_types)
        self.assertEqual([j.user for j in jobs], [j.user for j in burst])
        self.assertEqual(set(Counter(j.user for j in jobs).values()), {4})
        self.assertEqual(types, draw_patience(reversed(list(types)), 17))
        self.assertNotEqual(types, draw_patience(types, 18))
        with self.assertRaises(ValueError):
            draw_patience([""], 17)
