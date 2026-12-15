################################################################################
#         Copyright 2023 Lawrence Livermore National Security, LLC             #
#         See the top-level LICENSE file for details.                          #
#                                                                              #
#         SPDX-License-Identifier: MIT                                         #
################################################################################

"""Tests for the market loop, its outputs and the command line."""

import collections
import csv
import json
import math
import os
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

from federated_market.cli import _parser
from federated_market import (
    Decision,
    FirstFit,
    FirstPrice,
    Job,
    MarketError,
    Mechanism,
    Vcg,
    federation,
    read_jobs,
    run,
    write_outputs,
)

_DATA = Path(__file__).with_name("data")
_ROOT = Path(__file__).resolve().parents[3]


class _BadMechanism(Mechanism):
    """Return an outside-batch or over-capacity decision."""

    name = "bad"

    def __init__(self, mode: str) -> None:
        self.mode = mode

    def decide(self, jobs, platforms, free_nodes) -> list[Decision]:
        """Return the selected invalid decision set."""
        if self.mode == "outside":
            return [Decision("outside", next(iter(platforms)), 0.0)]
        return [
            Decision(job.job_id, "corona", platforms["corona"].cost(job))
            for job in jobs[:2]
        ]


class _Decline(Mechanism):
    """Place nothing, which the market forbids while a job fits."""

    name = "decline"

    def decide(self, jobs, platforms, free_nodes) -> list[Decision]:
        """Return no decisions."""
        return []


class MarketTests(unittest.TestCase):
    """Exercise routing, output stability, prefixes and guarantees."""

    def _fixture(self, root: Path, *, prefix: int = 32, max_prefix: int = 256):
        jobs = read_jobs(_DATA / "jobs.csv")
        platforms = federation(root / "platforms", share=0.1)
        result = run(jobs, platforms, Vcg(), prefix=prefix, max_prefix=max_prefix)
        return jobs, result

    def test_command_line_parses_a_share_per_platform(self) -> None:
        """The share option accepts a comma-separated platform mapping."""
        arguments = _parser().parse_args(
            [
                "run",
                "--jobs",
                "jobs.csv",
                "--out",
                "results",
                "--share",
                "corona=0.2,dane=0.5,matrix=0.5,tioga=0.5,tuolumne=0.05",
            ]
        )
        self.assertEqual(
            arguments.share,
            {
                "corona": 0.2,
                "dane": 0.5,
                "matrix": 0.5,
                "tioga": 0.5,
                "tuolumne": 0.05,
            },
        )

    def test_fixture_routes_at_windows_and_keeps_one_waiting(self) -> None:
        """The fixture routes nineteen jobs; the one that cannot fit still waits."""
        with tempfile.TemporaryDirectory() as directory:
            jobs, result = self._fixture(Path(directory))
        by_id = {job.job_id: job for job in jobs}
        self.assertEqual(len(result.routed), 19)
        self.assertEqual(
            [(row.job_id, row.reason, row.submit_s) for row in result.waiting],
            [("j000014", "oversize", 180)],
        )
        # j000015 bids under Corona's price, wins it anyway, and pays its whole bid.
        # j000003 displaces nobody, so it pays exactly its cost.
        premiums = {row.job_id: row.premium for row in result.routed}
        self.assertEqual(premiums["j000003"], 0.0)
        under = [row for row in result.routed if row.value < row.cost]
        self.assertEqual(
            [(row.job_id, row.platform) for row in under], [("j000015", "corona")]
        )
        self.assertAlmostEqual(under[0].charge, under[0].value)
        self.assertEqual(
            [row.job_id for row in result.routed if row.window == 0],
            ["j000001", "j000002", "j000003", "j000005"],
        )
        self.assertEqual(
            {row.platform for row in result.routed},
            {"corona", "dane", "matrix", "tioga", "tuolumne"},
        )
        for row in result.routed:
            self.assertEqual(row.begin_s, row.window * result.configuration["window_s"])
            job = by_id[row.job_id]
            hardware = "gpu" if "gpu" in job.requires else "cpu"
            speed = result.configuration["platforms"][row.platform]["speed"][hardware]
            self.assertEqual(
                row.end_s,
                row.begin_s + max(1, math.ceil(job.limit_s / speed)),
            )
        self.assertTrue(
            any(row.begin_s > row.submit_s for row in result.routed),
            "the contended fixture must make at least one job wait",
        )

    def test_routed_output_has_pinned_hash(self) -> None:
        """The fixture's routed ledger has its pinned digest."""
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            _, result = self._fixture(root)
            outputs = write_outputs(result, root / "out")
        # This changes only when the fixture or the model changes.
        self.assertEqual(
            outputs["sha256"],
            "31714f24a7dbd193f00e6399906e14fd21fe722244d7078251a8c9c160e941d6",
        )

    def test_routed_output_is_byte_identical(self) -> None:
        """Two independent fixture runs produce the same routed ledger."""
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            _, first = self._fixture(root / "first")
            _, second = self._fixture(root / "second")
            first_paths = write_outputs(first, root / "first-out")
            second_paths = write_outputs(second, root / "second-out")
            self.assertEqual(
                Path(first_paths["routed"]).read_bytes(),
                Path(second_paths["routed"]).read_bytes(),
            )

    def test_service_has_one_row_per_routed_source(self) -> None:
        """The service table covers every routed source and the aggregate."""
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            jobs, result = self._fixture(root)
            paths = write_outputs(result, root / "out")
            with Path(paths["service"]).open(newline="", encoding="utf-8") as stream:
                rows = list(csv.DictReader(stream))
            summary = json.loads(Path(paths["summary"]).read_text(encoding="utf-8"))
        routed = {row.job_id for row in result.routed}
        communities = sorted({job.source for job in jobs if job.job_id in routed})
        self.assertEqual([row["community"] for row in rows], [*communities, "all"])
        self.assertEqual(set(summary["service"]), {*communities, "all"})

    def test_all_service_matches_the_routed_mean(self) -> None:
        """The all row averages every routed job rather than communities."""
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            jobs, result = self._fixture(root)
            paths = write_outputs(result, root / "out")
            summary = json.loads(Path(paths["summary"]).read_text(encoding="utf-8"))
        by_id = {job.job_id: job for job in jobs}
        waits = [row.begin_s - row.submit_s for row in result.routed]
        weights = [
            by_id[row.job_id].num_nodes * (row.end_s - row.begin_s) / 3600
            for row in result.routed
        ]
        service = summary["service"]["all"]
        self.assertEqual(service["count"], len(result.routed))
        self.assertAlmostEqual(service["mean_wait_s"], sum(waits) / len(waits))
        self.assertAlmostEqual(
            service["node_hour_weighted_mean_wait_s"],
            sum(wait * weight for wait, weight in zip(waits, weights)) / sum(weights),
        )

    def test_service_uses_bounded_slowdown_with_a_ten_second_floor(self) -> None:
        """One short job has a hand-checked bounded slowdown."""
        job = Job("short", 7, 2, 5, 2.0, {"gpu"})
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            platforms = federation(root / "platforms", share=0.1, names=("corona",))
            result = run([job], platforms, Vcg(), window_s=60)
            paths = write_outputs(result, root / "out")
            summary = json.loads(Path(paths["summary"]).read_text(encoding="utf-8"))
        self.assertEqual(result.routed[0].begin_s - job.submit_s, 53)
        self.assertEqual(result.routed[0].end_s - result.routed[0].begin_s, 5)
        self.assertAlmostEqual(summary["service"][""]["mean_bounded_slowdown"], 5.8)

    def test_prefix_two_limits_each_window(self) -> None:
        """A window fixed at two drains the stream with at most two winners each."""
        with tempfile.TemporaryDirectory() as directory:
            _, result = self._fixture(Path(directory), prefix=2, max_prefix=2)
        per_window = collections.Counter(row.window for row in result.routed)
        self.assertEqual(len(result.routed), 19)
        self.assertTrue(all(count <= 2 for count in per_window.values()))

    def test_a_burst_fills_free_nodes_in_one_window(self) -> None:
        """A burst past the prefix fills free nodes in one window, two jobs an auction."""
        decided = []

        class _Counting(Vcg):
            def decide(self, jobs, platforms, free_nodes):
                decided.append(len(jobs))
                return super().decide(jobs, platforms, free_nodes)

        jobs = [Job(f"a{i}", 0, 1, 600, 2.0, {"gpu"}) for i in range(6)]
        jobs += [Job(f"b{i}", 60, 1, 600, 2.0, {"gpu"}) for i in range(3)]
        with tempfile.TemporaryDirectory() as directory:
            platforms = federation(Path(directory), share=0.1, names=("corona",))
            result = run(jobs, platforms, _Counting(), prefix=2)
        # Twelve free nodes: the first window auctions the burst two at a time on the
        # nodes left, and the second starts over with the three that arrived.
        self.assertEqual(decided, [2, 2, 2, 2, 1])
        self.assertEqual(
            {row.job_id: row.begin_s for row in result.routed},
            {job.job_id: job.submit_s for job in jobs},
        )

    def test_a_filled_window_takes_no_later_job(self) -> None:
        """When a window's winners fill the free nodes, a higher bid behind it waits."""
        jobs = [
            Job("first", 0, 6, 600, 2.0, {"gpu"}),
            Job("second", 0, 6, 600, 2.0, {"gpu"}),
            Job("rich", 0, 6, 600, 9.0, {"gpu"}),
        ]
        with tempfile.TemporaryDirectory() as directory:
            platforms = federation(Path(directory), share=0.1, names=("corona",))
            result = run(jobs, platforms, Vcg(), prefix=2)
        self.assertEqual(
            {row.job_id: row.begin_s for row in result.routed},
            {"first": 0, "second": 0, "rich": 600},
        )

    def test_a_cap_below_the_prefix_raises(self) -> None:
        """The window cannot be capped below the size it opens at."""
        with tempfile.TemporaryDirectory() as directory:
            platforms = federation(Path(directory), share=0.1, names=("corona",))
            with self.assertRaisesRegex(ValueError, "max_prefix"):
                run([], platforms, Vcg(), prefix=4, max_prefix=2)

    def test_an_idle_stretch_is_skipped(self) -> None:
        """With nothing queued, the loop goes straight to the next arrival's window."""
        decided = []

        class _Counting(Vcg):
            def decide(self, jobs, platforms, free_nodes):
                decided.append(len(jobs))
                return super().decide(jobs, platforms, free_nodes)

        jobs = [Job("early", 0, 1, 60, 2.0), Job("late", 10_000_000, 1, 60, 2.0)]
        with tempfile.TemporaryDirectory() as directory:
            platforms = federation(Path(directory), share=0.1, names=("corona",))
            result = run(jobs, platforms, _Counting())
        self.assertEqual(decided, [1, 1])
        self.assertEqual(
            {row.job_id: row.begin_s for row in result.routed},
            {"early": 0, "late": 10_000_020},
        )

    def test_wide_head_job_does_not_block_prefix(self) -> None:
        """A temporarily wide head job does not hide a placeable job."""
        jobs = [
            Job("running", 0, 10, 120, 2.0, {"gpu"}),
            Job("wide", 0, 3, 60, 2.0, {"gpu"}),
            Job("narrow", 0, 2, 60, 2.0, {"gpu"}),
        ]
        with tempfile.TemporaryDirectory() as directory:
            platforms = federation(
                Path(directory) / "platforms", share=0.1, names=("corona",)
            )
            result = run(jobs, platforms, Vcg(), window_s=60, prefix=1, max_prefix=1)
        self.assertEqual(
            {row.job_id: row.begin_s for row in result.routed},
            {"running": 0, "wide": 120, "narrow": 60},
        )

    def test_a_bid_under_the_price_takes_part_and_wins_free_nodes(self) -> None:
        """The batch is public, and a bid under the price wins nodes nobody else wants."""
        jobs = [
            Job("big", 0, 115, 168, {"tuolumne": 1.0}),
            Job("poor", 0, 1, 60, {"corona": 0.5, "tuolumne": 1.0}),
            Job("rich", 0, 1, 60, {"corona": 5.0}),
        ]
        with tempfile.TemporaryDirectory() as directory:
            platforms = federation(
                Path(directory), share=0.1, names=("corona", "tuolumne")
            )
            result = run(jobs, platforms, Vcg(), window_s=60, prefix=1, max_prefix=1)
        # At 60 s only Corona has room: poor takes the one place in the batch, though
        # rich behind it bids more, and wins Corona under its price, paying its bid.
        self.assertEqual(
            {row.job_id: (row.begin_s, row.platform) for row in result.routed},
            {"big": (0, "tuolumne"), "poor": (60, "corona"), "rich": (120, "corona")},
        )
        poor = next(row for row in result.routed if row.job_id == "poor")
        self.assertLess(poor.charge, poor.cost)
        self.assertAlmostEqual(poor.charge, poor.value)

    def test_bids_under_the_price_can_be_turned_off(self) -> None:
        """Without `under_price`, a bid under the price is no offer: a job that never
        covers a price waits outside, unless aging can lift it over the price."""
        jobs = [
            Job("poor", 0, 1, 60, {"corona": 0.5}),
            Job("mixed", 0, 1, 60, {"corona": 0.5, "tuolumne": 1.0}),
        ]
        runs = {}
        for key, options in (
            ("on", {}),
            ("off", {"under_price": False}),
            ("aged", {"under_price": False, "aging": 0.01}),
            ("capped", {"under_price": False, "aging": 0.01, "aging_cap": 0.01}),
        ):
            with tempfile.TemporaryDirectory() as directory:
                platforms = federation(
                    Path(directory), share=0.1, names=("corona", "tuolumne")
                )
                runs[key] = run(jobs, platforms, Vcg(), **options)
        placed = {
            key: {row.job_id: (row.platform, row.begin_s) for row in result.routed}
            for key, result in runs.items()
        }
        # Corona's price is 1.5 a node-hour: poor's 0.5 is under it, so it wins
        # Corona's free nodes only while such bids count. Mixed covers Tuolumne's.
        self.assertEqual(
            placed["on"], {"poor": ("corona", 0), "mixed": ("tuolumne", 0)}
        )
        self.assertEqual(placed["off"], {"mixed": ("tuolumne", 0)})
        self.assertEqual(
            [(row.job_id, row.reason) for row in runs["off"].waiting],
            [("poor", "under_price")],
        )
        # Poor loses its first auction at 0; two credits of 0.01, after 30 minutes,
        # lift its bid to 1.7. A cap of 0.01 cannot.
        self.assertEqual(placed["aged"]["poor"], ("corona", 1800))
        self.assertEqual(placed["capped"], placed["off"])
        self.assertIs(runs["off"].configuration["under_price"], False)

    def test_aging_lets_a_long_wait_outbid_a_newcomer(self) -> None:
        """Fifteen minutes after a lost auction raise a bid, and the federation pays
        the credit."""
        jobs = [
            Job("blocker", 0, 12, 900, 3.0, {"gpu"}),
            Job("old", 0, 12, 60, 1.5, {"gpu"}),
            Job("new", 870, 12, 60, 2.0, {"gpu"}),
        ]
        routed = {}
        for aging in (0.0, 0.15):
            with tempfile.TemporaryDirectory() as directory:
                platforms = federation(Path(directory), share=0.1, names=("corona",))
                result = run(jobs, platforms, Vcg(), aging=aging)
            routed[aging] = {row.job_id: row for row in result.routed}
        # When Corona frees up at 900 s, the newcomer outbids the job that waited.
        self.assertEqual(routed[0.0]["new"].begin_s, 900)
        self.assertEqual(routed[0.0]["old"].begin_s, 960)
        # Fifteen minutes earn the old job a credit of 0.15, more than the newcomer's
        # surplus of 0.1, so it wins. Corona gets its cost plus that surplus, 0.4, the
        # federation pays the credit, and the job pays 0.25 of the 0.3 it is worth.
        old = routed[0.15]["old"]
        self.assertEqual((old.begin_s, routed[0.15]["new"].begin_s), (900, 960))
        self.assertAlmostEqual(old.value, 0.3)
        self.assertAlmostEqual(old.charge, 0.4)
        self.assertAlmostEqual(old.subsidy, 0.15)

    def test_a_job_that_never_entered_an_auction_earns_nothing(self) -> None:
        """A job that never fits the free nodes never loses an auction, so it does not
        age."""
        jobs = [
            Job("blocker", 0, 12, 1800, 3.0, {"gpu"}),
            Job("early", 30, 12, 60, 1.5, {"gpu"}),
            Job("late", 1770, 12, 60, 2.0, {"gpu"}),
        ]
        with tempfile.TemporaryDirectory() as directory:
            platforms = federation(Path(directory), share=0.1, names=("corona",))
            result = run(jobs, platforms, Vcg(), aging=0.15)
        begins = {row.job_id: row.begin_s for row in result.routed}
        # Early waited half an hour, but always behind a full machine: the later and
        # higher bid wins when Corona frees up.
        self.assertEqual((begins["late"], begins["early"]), (1800, 1860))

    def test_a_credit_stops_at_its_cap(self) -> None:
        """A credit grows every period up to its cap, and it cannot be negative."""
        jobs = [
            Job("blocker", 0, 115, 6000, 1.0, {"gpu"}),
            Job("waiter", 0, 115, 3600, 0.19, {"gpu"}),
        ]
        # After two periods the waiter has earned 10. Alone when Tuolumne frees up,
        # it is charged its cost, 6.6, and the federation pays the credit up to the cap,
        # but never more than the charge.
        for cap in (1.0, 10.0):
            with self.subTest(cap=cap), tempfile.TemporaryDirectory() as directory:
                platforms = federation(Path(directory), share=0.1, names=("tuolumne",))
                result = run(jobs, platforms, Vcg(), aging=5.0, aging_cap=cap)
                cost = platforms["tuolumne"].cost(jobs[1])
                waiter = next(row for row in result.routed if row.job_id == "waiter")
                self.assertEqual(waiter.begin_s, 1830)
                self.assertAlmostEqual(waiter.charge, cost)
                self.assertAlmostEqual(waiter.subsidy, min(cap, cost))
        with tempfile.TemporaryDirectory() as directory:
            platforms = federation(Path(directory), share=0.1, names=("tuolumne",))
            with self.assertRaisesRegex(ValueError, "aging"):
                run(jobs, platforms, Vcg(), aging=-0.1)

    def test_a_platform_with_no_nodes_takes_no_jobs(self) -> None:
        """A share of zero exposes no nodes, and the market routes around it."""
        jobs = read_jobs(_DATA / "jobs.csv")
        with tempfile.TemporaryDirectory() as directory:
            platforms = federation(Path(directory), share={"tuolumne": 0.0})
            result = run(jobs, platforms, Vcg())
        self.assertEqual(
            result.configuration["platforms"]["tuolumne"]["exposed_nodes"], 0
        )
        self.assertTrue(result.routed)
        self.assertNotIn("tuolumne", {row.platform for row in result.routed})
        self.assertEqual(
            set(result.statistics["tuolumne"]),
            {"jobs_completed", "utilization", "makespan"},
        )

    def test_invalid_mechanism_decisions_raise(self) -> None:
        """Outside-batch and over-capacity decisions violate the guarantee."""
        jobs = read_jobs(_DATA / "jobs.csv")
        for mode in ("outside", "capacity"):
            with self.subTest(mode=mode), tempfile.TemporaryDirectory() as directory:
                platforms = federation(Path(directory) / "platforms", share=0.1)
                with self.assertRaises(MarketError):
                    run(jobs, platforms, _BadMechanism(mode))

    def test_cpu_only_federation_reports_gpu_hardware_waiting(self) -> None:
        """A GPU job waits for hardware in a CPU-only federation."""
        jobs = [Job("gpu", 0, 1, 60, 1.0, {"gpu"})]
        with tempfile.TemporaryDirectory() as directory:
            platforms = federation(Path(directory), share=0.1, names=("dane",))
            result = run(jobs, platforms, Vcg())
        self.assertEqual(
            [(row.job_id, row.reason) for row in result.waiting],
            [("gpu", "hardware")],
        )
        self.assertFalse(result.routed)

    def test_leaving_a_job_waiting_on_free_nodes_raises(self) -> None:
        """A mechanism must place every batch job that fits the nodes left over."""
        jobs = [Job("fits", 0, 1, 60, 3.0, {"gpu"})]
        with tempfile.TemporaryDirectory() as directory:
            platforms = federation(Path(directory) / "platforms", share=0.1)
            with self.assertRaisesRegex(MarketError, "fits: left waiting"):
                run(jobs, platforms, _Decline())

    def test_first_price_revenue_is_routed_value(self) -> None:
        """Pay what you bid gives the routed surplus to the center."""
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            jobs = read_jobs(_DATA / "jobs.csv")
            platforms = federation(root / "platforms", share=0.1)
            result = run(jobs, platforms, FirstPrice())
            paths = write_outputs(result, root / "out")
            summary = json.loads(Path(paths["summary"]).read_text(encoding="utf-8"))
        self.assertEqual(len(result.routed), 19)
        self.assertEqual(result.configuration["mechanism"], "firstprice")
        self.assertAlmostEqual(
            summary["revenue"], sum(row.value for row in result.routed)
        )

    def test_first_fit_routes_every_fixture_job_that_vcg_routes(self) -> None:
        """The no-market baseline covers every fixture winner under VCG."""
        jobs = read_jobs(_DATA / "jobs.csv")
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            vcg = run(
                jobs,
                federation(root / "vcg", share=0.1),
                Vcg(),
            )
            first_fit = run(
                jobs,
                federation(root / "firstfit", share=0.1),
                FirstFit(),
            )
        vcg_jobs = {row.job_id for row in vcg.routed}
        first_fit_jobs = {row.job_id for row in first_fit.routed}
        self.assertLessEqual(vcg_jobs, first_fit_jobs)
        self.assertIn("j000015", first_fit_jobs)

    def test_command_line_runs_and_prepares(self) -> None:
        """The command line runs the fixture and prepares two trace sources."""
        environment = os.environ.copy()
        environment["PYTHONPATH"] = os.pathsep.join(
            (str(_ROOT / "install/lib/python"), str(_ROOT / "experimental"))
        )
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            completed = subprocess.run(
                [
                    sys.executable,
                    "-m",
                    "federated_market",
                    "run",
                    "--jobs",
                    str(_DATA / "jobs.csv"),
                    "--out",
                    str(root / "run"),
                    "--share",
                    "0.1",
                    "--platforms",
                    "corona,dane,matrix,tioga,tuolumne",
                ],
                check=True,
                capture_output=True,
                text=True,
                env=environment,
            )
            self.assertIn("windows=11", completed.stdout.splitlines())
            self.assertIn("routed=19", completed.stdout.splitlines())
            self.assertIn("waiting=1", completed.stdout.splitlines())
            self.assertEqual(
                sorted(path.name for path in (root / "run").iterdir()),
                ["routed.csv", "service.csv", "summary.json", "waiting.csv"],
            )
            self.assertIn(
                "routed_sha256="
                "31714f24a7dbd193f00e6399906e14fd21fe722244d7078251a8c9c160e941d6",
                completed.stdout.splitlines(),
            )
            first_price = subprocess.run(
                [
                    sys.executable,
                    "-m",
                    "federated_market",
                    "run",
                    "--jobs",
                    str(_DATA / "jobs.csv"),
                    "--out",
                    str(root / "first-price"),
                    "--share",
                    "0.1",
                    "--mechanism",
                    "firstprice",
                ],
                check=True,
                capture_output=True,
                text=True,
                env=environment,
            )
            self.assertIn("routed=19", first_price.stdout.splitlines())

            prepared_path = root / "prepared.csv"
            prepared = subprocess.run(
                [
                    sys.executable,
                    "-m",
                    "federated_market",
                    "prepare",
                    "--trace",
                    f"corona={_DATA / 'trace.csv'}",
                    "--trace",
                    f"tioga={_DATA / 'trace.csv'}",
                    "--out",
                    str(prepared_path),
                    "--start",
                    "1000",
                    "--hours",
                    "0.05",
                    "--platforms",
                    "corona,matrix",
                    "--gpu-fraction",
                    "0",
                ],
                check=True,
                capture_output=True,
                text=True,
                env=environment,
            )
            self.assertIn("kept=10", prepared.stdout.splitlines())
            jobs = read_jobs(prepared_path)
            self.assertEqual(len(jobs), 10)
            self.assertEqual({job.source for job in jobs}, {"corona", "tioga"})
            self.assertTrue(all(not job.requires for job in jobs))
            # Multi bids are the default: one bid on each listed platform.
            self.assertTrue(all(list(job.bid) == ["corona", "matrix"] for job in jobs))


if __name__ == "__main__":
    unittest.main()
