import unittest

from oneframe_hermes import open_session


class SessionTest(unittest.TestCase):
    def test_capture_and_close(self):
        with open_session("weston-simple-shm") as capture:
            for _ in range(2):
                png, updated = capture()
                self.assertTrue(png.startswith(b"\x89PNG\r\n\x1a\n"))
                self.assertIsInstance(updated, bool)
        with self.assertRaisesRegex(RuntimeError, "closed"):
            capture()


if __name__ == "__main__":
    unittest.main()
