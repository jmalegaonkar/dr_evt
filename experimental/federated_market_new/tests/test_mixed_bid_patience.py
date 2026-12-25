"""Check the hidden-type expectation and the physical competition test."""

from unittest import TestCase

import numpy as np

from federated_market_new.studies.mixed_bid_patience import (
    CUTOFF_BANDS_S,
    incompatible_pairs,
    placement_values,
)


class MixedBidTest(TestCase):
    def test_same_patience_different_bids_change_the_value_of_a_faster_site(self):
        times = np.array([[3600], [10800]])
        hours = np.array([10.0])
        cutoff = np.array([4 * 3600])
        bill = np.array([[3.0], [1.0]])
        low = placement_values(times, hours, cutoffs=cutoff, bids=np.array([0.2]))
        high = placement_values(times, hours, cutoffs=cutoff, bids=np.array([0.8]))
        np.testing.assert_allclose(low[:, 0], [1.5, 0.5])
        np.testing.assert_allclose(high[:, 0], [6, 2])
        self.assertEqual(int((low - bill).argmax()), 1)
        self.assertEqual(int((high - bill).argmax()), 0)
        np.testing.assert_allclose(
            placement_values(times, hours, cutoffs=cutoff), (low + high) / 2
        )

    def test_public_expectation_integrates_the_two_cutoff_bands(self):
        times = np.array([[0], [2 * 3600], [10 * 3600], [30 * 3600], [101 * 3600]])
        grid = np.array([])
        for lo, hi in CUTOFF_BANDS_S:
            endpoints = np.linspace(lo, hi, 2001)
            grid = np.concatenate((grid, (endpoints[1:] + endpoints[:-1]) / 2))
        expected = np.maximum(0, 1 - times / grid).mean(axis=1)
        # Two reference node-hours times the public mean of 0.5 is one credit.
        np.testing.assert_allclose(
            placement_values(times, np.array([2.0]))[:, 0], expected, atol=1e-7
        )

    def test_trade_requires_better_finishes_that_cannot_coexist(self):
        times = np.array([[30, 5, 20], [10, 15, 20]])
        measured = np.array([True, True, True])
        self.assertEqual(incompatible_pairs(times, 0, 1, measured), [(0, 1)])
        self.assertEqual(
            incompatible_pairs(times, 0, 1, np.array([True, False, True])), []
        )
        both_can_finish_early = np.vstack((times, [9, 5, 40]))
        self.assertEqual(incompatible_pairs(both_can_finish_early, 0, 1, measured), [])
