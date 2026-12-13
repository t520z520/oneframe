import json
import struct
import tempfile
import unittest
import zlib
from pathlib import Path

from benchmarks.chromium.report import load, summarize
from benchmarks.chromium.run import inspect_png


class ChromiumResultTests(unittest.TestCase):
    def test_marker_channel_and_dimensions(self):
        def chunk(name, body):
            return (
                struct.pack(">I", len(body))
                + name
                + body
                + struct.pack(">I", zlib.crc32(name + body))
            )

        def png(w, green):
            header = struct.pack(">IIBBBBB", w, 600, 8, 2, 0, 0, 0)
            pixels = (bytes([0]) + bytes([17, green, 202]) * w) * 600
            return (
                b"\x89PNG\r\n\x1a\n"
                + chunk(b"IHDR", header)
                + chunk(b"IDAT", zlib.compress(pixels))
                + chunk(b"IEND", b"")
            )

        self.assertEqual(inspect_png(png(800, 101)), 17)
        with self.assertRaises(ValueError):
            inspect_png(png(810, 101))
        with self.assertRaises(ValueError):
            inspect_png(png(800, 100))

    def test_missing_gpu_and_median(self):
        rows = [
            dict(
                gpu_pct=gpu,
                cpu_pct=cpu,
                browser_pct=1,
                latency_ms=[12, 13],
                raf=10,
                seconds=2,
                distinct=2,
            )
            for cpu, gpu in [(2, 0.01), (9, None), (4, 0.01)]
        ]
        summary = summarize(rows)
        self.assertEqual(summary["cpu"], 4)
        self.assertEqual(summary["fps"], 5)
        self.assertIsNone(summary["gpu"])

    def test_stale_animation_is_rejected(self):
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "test.jsonl"
            row = dict(
                case="canvas",
                backend="oneframe",
                version="a",
                trial=1,
                markers=[23, 23],
                latency_ms=[4, 5],
            )
            path.write_text(json.dumps(row))
            with self.assertRaisesRegex(ValueError, "marker"):
                load(path)
