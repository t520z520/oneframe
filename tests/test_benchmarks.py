from pathlib import Path
import tempfile
import unittest

from benchmarks.compare import gpu_delta
from benchmarks.report import load


class CounterTest(unittest.TestCase):
    def test_timer_uses_interval(self):
        self.assertAlmostEqual(gpu_delta({"a": (50, 100)}, {"a": (53, 300)}), 1.5)

    def test_missing_and_reset_are_not_zero(self):
        start = {"a": (50, 100)}
        for end in [{}, {"b": (60, 200)}, {"a": (10, 200)}, start]:
            self.assertIsNone(gpu_delta(start, end))

    def test_reject_incomplete_pair(self):
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "raw.jsonl"
            path.write_text('{"case":"fifo","trial":1,"backend":"weston"}')
            with self.assertRaisesRegex(ValueError, "Unpaired"):
                load(path)
