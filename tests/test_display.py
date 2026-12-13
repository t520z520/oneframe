import os
from pathlib import Path
import struct
import time
import unittest

from oneframe import Display


class DisplayTest(unittest.TestCase):
    def assert_png(self, data, size=(320, 320)):
        self.assertEqual(data[:8], b"\x89PNG\r\n\x1a\n")
        self.assertEqual(struct.unpack(">II", data[16:24]), size)
        self.assertEqual(data[-8:], b"IEND\xaeB`\x82")

    def test_idle_then_one_batch(self):
        with Display(320, 320) as display:
            display.launch("weston-simple-shm")
            display.wait_mapped()
            first = display.capture()
            self.assert_png(first)
            idle = display.stats()
            self.assertEqual(idle["pending"], 1)
            time.sleep(.25)
            self.assertEqual(idle, display.stats())
            self.assertEqual(first, display.capture())
            self.assertTrue(display.step(timeout=1))
            self.assertEqual(display.stats()["captures"], 2)
            self.assertEqual(display.stats()["callbacks"], 1)
            self.assertEqual(display.stats()["buffers"], idle["buffers"] + 1)
            self.assertNotEqual(first, display.capture())

    def test_transformed_damage(self):
        with Display(320, 320) as display:
            display.launch("weston-simple-damage", "--rotating-transform",
                           "--use-damage-buffer", "--width=160", "--height=120")
            display.wait_mapped()
            for _ in range(5):
                png, updated = display.observe(timeout=1)
                self.assertTrue(updated)
                self.assert_png(png)
            self.assertEqual(display.stats()["captures"], 5)

    def test_empty_display_and_cleanup(self):
        original = os.getenv("WAYLAND_DISPLAY")
        with Display(321, 240) as display:
            socket = Path(display.env["XDG_RUNTIME_DIR"]) / display.env["WAYLAND_DISPLAY"]
            self.assertTrue(socket.is_socket())
            self.assertEqual(os.getenv("WAYLAND_DISPLAY"), original)
            with self.assertRaises(TimeoutError):
                display.wait_mapped(.01)
            png, updated = display.observe(.01)
            self.assertFalse(updated)
            self.assert_png(png, (321, 240))
        self.assertFalse(socket.exists())

    def test_sessions_are_independent(self):
        with Display() as a, Display() as b:
            a.launch("weston-simple-shm")
            b.launch("weston-simple-shm")
            a.wait_mapped()
            b.wait_mapped()
            before = b.stats()
            self.assertTrue(a.step(1))
            self.assertEqual(before, b.stats())

    def test_disconnect(self):
        with Display() as display:
            proc = display.launch("weston-simple-shm")
            display.wait_mapped()
            proc.terminate()
            proc.wait(timeout=2)
            deadline = time.monotonic() + 1
            while display.stats()["mapped"] and time.monotonic() < deadline:
                time.sleep(.01)
            self.assertEqual(display.stats()["mapped"], 0)
            self.assertFalse(display.step(.01))
