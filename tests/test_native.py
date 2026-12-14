"""Integration with standard, unmodified Wayland clients."""
import shutil
import subprocess
import tempfile
import time
import unittest
from pathlib import Path

from oneframe import Display


@unittest.skipUnless(all(shutil.which(x) for x in
                         ["grim", "wlrctl", "foot", "wtype", "wl-copy", "wl-paste"]),
                     "install the Wayland tools from nix develop")
class NativeDesktop(unittest.TestCase):
    def test_terminal(self):
        with tempfile.TemporaryDirectory() as tmp, Display(640, 480) as d:
            output = Path(tmp) / "typed"
            def command(*args):
                return subprocess.check_output(args, env=d.env, timeout=5)

            d.launch("foot", "-o", "workers=1", "-f", "DejaVu Sans Mono:size=10",
                     "-T", "OneFrameTest", "-w", "640x480", "sh", "-c",
                     'read value; printf "%s" "$value" > "$1"; sleep 10', "sh", str(output))
            d.wait_mapped()
            self.assertIn(b"OneFrameTest", command("wlrctl", "toplevel", "list"))
            before = d.stats()["callbacks"]
            png = command("grim", "-")
            self.assertTrue(png.startswith(b"\x89PNG"))
            self.assertGreater(d.stats()["callbacks"], before)
            command("wlrctl", "pointer", "move", "80", "90")
            command("wlrctl", "pointer", "click", "left")
            command("wtype", "hello", "-k", "Return")
            for _ in range(100):
                if output.exists() and output.read_text():
                    break
                time.sleep(.01)
            self.assertEqual(output.read_text(), "hello")
            self.assertNotEqual(png, command("grim", "-"))
            d.launch("wl-copy", "-f", "clipboard")
            for _ in range(100):
                if subprocess.run(["wl-paste", "-l"], stdout=subprocess.DEVNULL,
                                  stderr=subprocess.DEVNULL, env=d.env, timeout=2).returncode == 0:
                    break
                time.sleep(.01)
            self.assertEqual(command("wl-paste", "-n"), b"clipboard")

    def test_raise_close_and_resume(self):
        with Display(640, 480) as d:
            def active(title):
                for _ in range(100):
                    res = subprocess.run(["wlrctl", "toplevel", "list", "state:active"],
                                         env=d.env, capture_output=True, timeout=2, text=True)
                    if title in res.stdout:
                        return
                    time.sleep(.02)
                self.fail(f"Expected {title} in {res.stdout!r} ({res.stderr!r})")

            def launch(title):
                return d.launch("foot", "-o", "workers=1", "-f", "DejaVu Sans Mono:size=10",
                                "-T", title, "sleep", "60")

            first = launch("First")
            active("First")
            launch("Second")
            active("Second")
            subprocess.run(["wlrctl", "toplevel", "focus", "title:First"],
                           env=d.env, check=True, timeout=3)
            active("First")
            subprocess.run(["wlrctl", "toplevel", "close", "title:First"],
                           env=d.env, check=True, timeout=3)
            first.wait(timeout=3)
            active("Second")
