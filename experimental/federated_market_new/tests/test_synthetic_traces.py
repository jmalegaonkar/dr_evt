"""Synthetic traces must stand in for the recorded ones everywhere."""

from pathlib import Path
from tempfile import TemporaryDirectory
from unittest import TestCase

from federated_market_new.platforms import federation
from federated_market_new.replay.five_platforms import EXTRA_PAIRINGS, PAIRINGS, load_slice
from federated_market_new.replay.posted_rate_population import FEDERATED_NODES
from federated_market_new.replay.recorded import load_workload
from federated_market_new.replay.synthetic_traces import write_traces
from federated_market_new.replay.three_curve_population import sample_traces


class SyntheticTracesTest(TestCase):
    @classmethod
    def setUpClass(cls):
        tmp = TemporaryDirectory()
        cls.addClassCleanup(tmp.cleanup)
        cls.folder = Path(tmp.name)
        cls.counts = write_traces(cls.folder)

    def test_every_stream_loads_with_enrolled_and_local_jobs(self):
        for pairing in (*PAIRINGS, *EXTRA_PAIRINGS):
            load = load_slice(self.folder, pairing, "none")
            self.assertGreater(len(load.bidders), 200)
            self.assertTrue(any(load.local.values()))
        jobs, base, background = load_workload(self.folder)
        self.assertEqual(len(jobs), len(base))
        self.assertTrue(all(background.values()))

    def test_the_sampled_populations_can_be_built(self):
        population, _ = sample_traces(self.folder, federation("."), 5000, 0)
        self.assertEqual(len({s.job.job_id for s in population}), 5000)
        # A job that needs a GPU must fit the largest GPU machine's fixed share there.
        widest = max(s.job.num_nodes for s in population)
        self.assertLessEqual(widest, FEDERATED_NODES["tuolumne"])
        # The posted-rate population extends 5,000 sampled jobs to 10,000.
        self.assertGreater(sum(self.counts.values()), 20_000)

    def test_a_seed_fixes_the_files_and_nothing_is_overwritten(self):
        name = "matrix_sample_1.csv"
        with TemporaryDirectory() as tmp:
            same, other = Path(tmp) / "same", Path(tmp) / "other"
            write_traces(same)
            write_traces(other, seed=1)
            self.assertEqual((same / name).read_bytes(), (self.folder / name).read_bytes())
            self.assertNotEqual((other / name).read_bytes(), (self.folder / name).read_bytes())
            for path in other.iterdir():
                if path.name != name:
                    path.unlink()
            kept = (other / name).read_bytes()
            with self.assertRaises(FileExistsError):
                write_traces(other)
            self.assertEqual([p.name for p in other.iterdir()], [name])
            self.assertEqual((other / name).read_bytes(), kept)
