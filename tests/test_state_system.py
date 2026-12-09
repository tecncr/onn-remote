import os
import tempfile
import unittest

from onn_remote import fifo, lemode, state, system


class BoxesTest(unittest.TestCase):
    def test_remember_and_forget(self):
        with tempfile.TemporaryDirectory() as d:
            path = os.path.join(d, "sub", "boxes.json")
            self.assertEqual(state.load_boxes(path), {})
            state.remember_box("AA:BB", "GoogleTV1", path)
            state.remember_box("CC:DD", "GoogleTV2", path)
            self.assertEqual(state.load_boxes(path),
                             {"AA:BB": "GoogleTV1", "CC:DD": "GoogleTV2"})
            state.forget_boxes(["AA:BB"], path)
            self.assertEqual(state.load_boxes(path), {"CC:DD": "GoogleTV2"})

    def test_corrupt_file_is_ignored(self):
        with tempfile.TemporaryDirectory() as d:
            path = os.path.join(d, "boxes.json")
            with open(path, "w") as f:
                f.write("{not json")
            self.assertEqual(state.load_boxes(path), {})


class LockTest(unittest.TestCase):
    def test_second_lock_fails_with_pid(self):
        with tempfile.TemporaryDirectory() as d:
            path = os.path.join(d, "lock")
            fd = state.acquire_lock(path)
            try:
                # flock locks are per open file description, so a second
                # open in the same process conflicts like another process.
                with self.assertRaises(state.AlreadyRunning) as cm:
                    state.acquire_lock(path)
                self.assertEqual(cm.exception.pid, os.getpid())
            finally:
                os.close(fd)
            os.close(state.acquire_lock(path))


class RfkillTest(unittest.TestCase):
    def make(self, root, name, kind, soft, hard):
        d = os.path.join(root, name)
        os.makedirs(d)
        for fname, value in (("type", kind), ("soft", soft), ("hard", hard)):
            with open(os.path.join(d, fname), "w") as f:
                f.write(f"{value}\n")

    def test_reads_bluetooth_switches_only(self):
        with tempfile.TemporaryDirectory() as root:
            self.make(root, "rfkill0", "wlan", 1, 0)
            self.make(root, "rfkill1", "bluetooth", 1, 0)
            self.make(root, "rfkill2", "bluetooth", 0, 1)
            self.assertEqual(system.rfkill_bluetooth(root),
                             [("rfkill1", True, False),
                              ("rfkill2", False, True)])

    def test_parse_version(self):
        self.assertEqual(system.parse_version("5.88\n"), (5, 88))
        self.assertEqual(system.parse_version("bluetoothctl: 5.66"), (5, 66))
        self.assertIsNone(system.parse_version("garbage"))


class ConfCurrentTest(unittest.TestCase):
    def test_current_and_stale(self):
        main = "[General]\n#ControllerMode = dual\n"
        self.assertTrue(lemode.conf_is_current(lemode.make_le_conf(main), main))
        old = "[General]\nControllerMode = le\nPrivacy = device\n"
        self.assertFalse(lemode.conf_is_current(old, main))
        self.assertFalse(lemode.conf_is_current(None, main))


class FakeController:
    def __init__(self):
        from onn_remote import hid
        self.buttons = hid.BUTTONS
        self.pressed, self.typed, self.logs = [], [], []

    def press(self, name, long=False):
        self.pressed.append((name, long))

    def type_text(self, text):
        self.typed.append(text)
        return 0

    def log(self, msg):
        self.logs.append(msg)


class FifoTest(unittest.TestCase):
    def test_commands(self):
        ctl = FakeController()
        fifo.handle_line(ctl, "down*2 right long:home ok")
        self.assertEqual(ctl.pressed, [("down", False), ("down", False),
                                       ("right", False), ("home", True),
                                       ("ok", False)])

    def test_type_and_unknown(self):
        ctl = FakeController()
        fifo.handle_line(ctl, "type:Hello World")
        fifo.handle_line(ctl, "jump down*x")
        self.assertEqual(ctl.typed, ["Hello World"])
        self.assertEqual(ctl.pressed, [])
        self.assertEqual(sum("unknown" in m for m in ctl.logs), 2)


if __name__ == "__main__":
    unittest.main()
