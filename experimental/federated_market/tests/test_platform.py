################################################################################
#         Copyright 2023 Lawrence Livermore National Security, LLC             #
#         See the top-level LICENSE file for details.                          #
#                                                                              #
#         SPDX-License-Identifier: MIT                                         #
################################################################################

"""Tests for the platform class and the five machines."""

import os
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path
from types import SimpleNamespace

from federated_market import (
    Corona,
    Dane,
    DEFAULT_FEDERATION,
    Matrix,
    PLATFORMS,
    Platform,
    Tioga,
    Tuolumne,
    federation,
)

_ROOT = Path(__file__).resolve().parents[3]


def _job(
    num_nodes: int, limit_s: int, *requires: str, requested_s=None, runtime_s=None
) -> SimpleNamespace:
    """Build the minimal job shape accepted by a platform."""
    return SimpleNamespace(
        num_nodes=num_nodes,
        limit_s=limit_s,
        requires=frozenset(requires),
        requested_s=requested_s,
        runtime_s=runtime_s,
    )


class _TwiceAsFast(Platform):
    """A small test profile with one speed for both hardware types."""

    name = "twice"
    total_nodes = 2
    price_per_node_hour = 4.0
    hardware = frozenset({"cpu", "gpu"})
    speed = {"cpu": 2.0, "gpu": 2.0}


class PlatformTests(unittest.TestCase):
    """Exercise platform profiles and their streaming simulations."""

    def test_profiles_expose_a_share_and_validate_it(self) -> None:
        """Each profile sizes its simulation from a share, which may be zero."""
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            for profile in PLATFORMS:
                with self.subTest(profile=profile.name):
                    platform = profile(root / profile.name, share=0.05)
                    expected = round(profile.total_nodes * 0.05)
                    self.assertEqual(platform.exposed_nodes, expected)

            closed = Dane(root / "zero", share=0)
            closed.advance_to(0)
            self.assertEqual((closed.exposed_nodes, closed.free_nodes()), (0, 0))
            self.assertFalse(closed.fits(_job(1, 60)))
            with self.assertRaises(ValueError):
                Dane(root / "large", share=1.5)
            with self.assertRaises(ValueError):
                Dane(root / "negative", share=-0.1)

    def test_jobs_start_together_and_release_nodes(self) -> None:
        """Jobs start together and release at their platform run times."""
        with tempfile.TemporaryDirectory() as directory:
            platform = Tuolumne(directory, share=0.1)
            platform.advance_to(0)
            self.assertEqual(platform.free_nodes(), platform.exposed_nodes)

            jobs = [_job(20, 10, "gpu"), _job(30, 10, "cpu")]
            platform.submit(jobs, 0)
            platform.advance_to(0)
            self.assertEqual(platform.waiting(), 0)
            self.assertEqual(platform.free_nodes(), platform.exposed_nodes - 50)

            platform.advance_to(7)
            self.assertEqual(platform.free_nodes(), platform.exposed_nodes - 30)

            platform.advance_to(8)
            self.assertEqual(platform.free_nodes(), platform.exposed_nodes)

    def test_a_job_holds_its_nodes_for_its_run_not_its_limit(self) -> None:
        """A job that carries a shorter run releases its nodes when the run ends."""
        with tempfile.TemporaryDirectory() as directory:
            platform = Tuolumne(directory, share=0.1)
            short = _job(20, 100, "cpu", runtime_s=14)
            self.assertEqual(
                (platform.run_time(short), platform.hold_time(short)), (72, 10)
            )
            # A run past the limit counts as reaching it.
            late = _job(20, 100, "cpu", runtime_s=500)
            self.assertEqual(platform.hold_time(late), platform.run_time(late))
            platform.submit([short], 0)
            platform.advance_to(9)
            self.assertEqual(platform.free_nodes(), platform.exposed_nodes - 20)
            platform.advance_to(10)
            self.assertEqual(platform.free_nodes(), platform.exposed_nodes)

    def test_waiting_job_starts_when_nodes_return(self) -> None:
        """A queued job starts as soon as a running job releases enough nodes."""
        with tempfile.TemporaryDirectory() as directory:
            platform = Matrix(directory, share=0.1)
            jobs = [_job(2, 10, "cpu"), _job(2, 20, "gpu")]
            platform.submit(jobs, 0)
            platform.advance_to(0)
            self.assertEqual(platform.waiting(), 1)
            self.assertEqual(platform.free_nodes(), platform.exposed_nodes - 2)

            platform.advance_to(4)
            self.assertEqual(platform.waiting(), 0)
            self.assertEqual(platform.free_nodes(), platform.exposed_nodes - 2)

            platform.advance_to(10)
            self.assertEqual(platform.free_nodes(), platform.exposed_nodes)

    def test_fits_and_cost_use_capacity_hardware_and_price(self) -> None:
        """Fit checks tags and exposed nodes, while cost uses the profile price."""
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            corona = Corona(root / "corona", share=0.1)
            dane = Dane(root / "dane", share=0.1)
            matrix = Matrix(root / "matrix", share=0.1)
            gpu_job = _job(2, 3600, "gpu")

            self.assertTrue(corona.fits(gpu_job))
            self.assertFalse(dane.fits(gpu_job))
            self.assertTrue(matrix.fits(gpu_job))
            self.assertFalse(matrix.fits(_job(matrix.exposed_nodes + 1, 1)))
            self.assertAlmostEqual(matrix.cost(gpu_job), 3.2 / 3.695)
            self.assertEqual(
                [profile.hardware for profile in PLATFORMS],
                [
                    frozenset({"cpu", "gpu"}),
                    frozenset({"cpu"}),
                    frozenset({"cpu", "gpu"}),
                    frozenset({"cpu", "gpu"}),
                    frozenset({"cpu", "gpu"}),
                ],
            )

    def test_federation_preserves_profile_order(self) -> None:
        """The federation contains one instance of each named profile in order."""
        with tempfile.TemporaryDirectory() as directory:
            platforms = federation(directory, share=0.1)
            self.assertEqual(tuple(platforms), DEFAULT_FEDERATION)
            self.assertEqual(
                [type(platform) for platform in platforms.values()],
                [Corona, Dane, Matrix, Tioga, Tuolumne],
            )
            self.assertEqual(
                {name: value.exposed_nodes for name, value in platforms.items()},
                {
                    "corona": 12,
                    "dane": 154,
                    "matrix": 3,
                    "tioga": 3,
                    "tuolumne": 115,
                },
            )
            self.assertEqual(
                {name: value.price_per_node_hour for name, value in platforms.items()},
                {
                    "corona": 1.5,
                    "dane": 0.18,
                    "matrix": 1.6,
                    "tioga": 2.7,
                    "tuolumne": 0.19,
                },
            )
            self.assertEqual(
                {name: value.speed for name, value in platforms.items()},
                {
                    "corona": {"cpu": 1.0, "gpu": 1.0},
                    "dane": {"cpu": 0.861},
                    "matrix": {"cpu": 2.574, "gpu": 3.695},
                    "tioga": {"cpu": 1.594, "gpu": 7.042},
                    "tuolumne": {"cpu": 1.401, "gpu": 3.313},
                },
            )
            selected = federation(directory, share=0.05, names=("dane", "corona"))
            self.assertEqual(list(selected), ["dane", "corona"])
            self.assertEqual(
                [type(value) for value in selected.values()], [Dane, Corona]
            )
            with self.assertRaises(ValueError):
                federation(directory, names=("unknown",))

    def test_federation_accepts_a_share_per_platform(self) -> None:
        """A share mapping sizes named platforms and defaults missing ones."""
        with tempfile.TemporaryDirectory() as directory:
            platforms = federation(
                directory,
                share={"corona": 0.2, "dane": 0.5},
                names=("corona", "dane", "matrix"),
            )
        self.assertEqual(
            {name: platform.exposed_nodes for name, platform in platforms.items()},
            {"corona": 24, "dane": 772, "matrix": 30},
        )

    def test_speed_halves_run_time_and_runtime_cost(self) -> None:
        """Speed two halves both node occupancy and run-time cost."""
        with tempfile.TemporaryDirectory() as directory:
            platform = _TwiceAsFast(directory)
            job = _job(1, 10, "gpu", requested_s=20)
            self.assertEqual(platform.run_time(job), 5)
            self.assertAlmostEqual(platform.cost(job), 4.0 * 10 / 2.0 / 3600)

            platform.submit([job], 0)
            platform.advance_to(0)
            self.assertEqual(platform.free_nodes(), 1)
            platform.advance_to(4)
            self.assertEqual(platform.free_nodes(), 1)
            platform.advance_to(5)
            self.assertEqual(platform.free_nodes(), 2)

    def test_platform_facts_need_no_simulation(self) -> None:
        """A federation's prices, sizes and costs load without dr_evt."""
        completed = subprocess.run(
            [
                sys.executable,
                "-c",
                "import sys; sys.modules['dr_evt'] = None\n"
                "from federated_market import Job, federation\n"
                "platforms = federation('unused', share=0.1)\n"
                "job = Job('a', 0, 2, 3600, 1.0)\n"
                "print(platforms['tuolumne'].exposed_nodes,"
                " round(platforms['dane'].cost(job), 4))",
            ],
            capture_output=True,
            text=True,
            env={
                **os.environ,
                "PYTHONPATH": os.pathsep.join(
                    (str(_ROOT / "install/lib/python"), str(_ROOT / "experimental"))
                ),
            },
        )
        self.assertEqual(completed.stdout.split(), ["115", "0.4181"], completed.stderr)


if __name__ == "__main__":
    unittest.main()
