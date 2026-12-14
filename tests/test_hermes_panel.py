import unittest
from contextlib import ExitStack
from tempfile import TemporaryDirectory

from oneframe import Display
from runtime.oneframe.hermes import Panel


class HermesPanelTest(unittest.TestCase):
    def setUp(self):
        stack = ExitStack()
        self.addCleanup(stack.close)
        home = stack.enter_context(TemporaryDirectory())
        self.display = stack.enter_context(Display(320, 320))
        self.panel = Panel(
            stack, self.display, dict(self.display.env, HERMES_HOME=home), 320, 320
        )

    def send(self, op, **args):
        return self.panel.dispatch(
            dict(op=op, session=self.panel.session, **args), False
        )

    def test_only_live_advances_animation(self):
        self.display.launch("weston-simple-shm")
        self.display.wait_mapped()
        self.display.capture()
        before = self.display.stats()
        for _ in range(10):
            self.send("agent")
        self.assertEqual(self.display.stats(), before)
        self.assertTrue(self.send("live")["frame"].startswith("data:image/png;base64,"))
        after = self.display.stats()
        for counter in ("callbacks", "captures"):
            self.assertEqual(after[counter], before[counter] + 1)
        self.send("agent")
        self.assertEqual(self.display.stats(), after)

    def test_disconnect_releases_held_buttons(self):
        p = self.panel
        self.assertIn("error", p.dispatch({"op": "take", "session": p.session}, True))
        self.assertIn("error", p.dispatch({"op": "take", "session": "old"}, False))
        token = self.send("take")["token"]
        event = {"kind": "down", "button": 1, "x": 25, "y": 75}
        self.assertIn("error", self.send("input", event=event))
        self.send("input", event=event, token=token)
        self.assertEqual(p.buttons, {1})
        with self.assertRaises(ValueError):
            self.send("input", event=dict(event, x=320), token=token)
        p.expires = 0
        p.expire()
        self.assertFalse(p.buttons)
        self.assertIn("error", self.send("live", token=token))
        self.assertNotEqual(token, self.send("take")["token"])
