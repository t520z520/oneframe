import os
import shutil
import subprocess
import tempfile
import unittest
from unittest.mock import patch
from pathlib import Path
from oneframe import Display


class PacingTest(unittest.TestCase):
    def test_confined_to_native_clients(self):
        with patch.dict(os.environ, {"MESA_VK_WSI_PRESENT_MODE": "mailbox"}):
            original = os.environ.copy()
            with Display() as paced, Display(pacing=False) as plain:
                self.assertEqual(paced.env["MESA_VK_WSI_PRESENT_MODE"], "fifo")
                self.assertEqual(paced.env["ONEFRAME_FORCE_INTERVAL"], "1")
                self.assertTrue(Path(paced.env["LD_PRELOAD"].split(":")[0]).is_file())
                self.assertTrue(
                    (
                        Path(paced.env["LD_LIBRARY_PATH"].split(":")[0]) / "libEGL.so"
                    ).is_file()
                )
                for key in (
                    "MESA_VK_WSI_PRESENT_MODE",
                    "ONEFRAME_FORCE_INTERVAL",
                    "LD_PRELOAD",
                    "LD_LIBRARY_PATH",
                ):
                    self.assertEqual(plain.env.get(key), original.get(key))
                self.assertEqual(os.environ.copy(), original)

    @unittest.skipUnless(shutil.which("cc"), "C compiler required for mock EGL")
    def test_driver_receives_interval(self):
        # Supply a tiny EGL implementation so both symbol lookup paths can be
        # checked without a physical GPU. Its return value reports the argument.
        with tempfile.TemporaryDirectory() as temp:
            fake = Path(temp) / "libEGL.so.1"
            subprocess.run(
                [
                    "cc",
                    "-shared",
                    "-fPIC",
                    "-Wl,-soname,libEGL.so.1",
                    "-x",
                    "c",
                    "-",
                    "-o",
                    str(fake),
                ],
                input=b"unsigned eglSwapInterval(void *d, int i) { return 100+i; }",
                check=True,
            )
            for pacing in (False, True):
                with self.subTest(pacing=pacing), Display(pacing=pacing) as d:
                    env = d.env.copy()
                    env["LD_PRELOAD"] = ":".join(
                        filter(None, (env.get("LD_PRELOAD"), str(fake)))
                    )
                    code = """
import ctypes, sys
expected = int(sys.argv[1])
libraries = [ctypes.CDLL(None)]
if expected:
    libraries.append(ctypes.CDLL("libEGL.so"))
for lib in libraries:
    assert lib.eglSwapInterval(None, 0) == 100 + expected
    assert lib.eglSwapInterval(None, 2) == 102
"""
                    subprocess.run(
                        ["python3", "-c", code, str(int(pacing))],
                        env=env,
                        check=True,
                    )
