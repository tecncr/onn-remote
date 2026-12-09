import unittest

from onn_remote import lemode

STOCK = """\
[General]

# Default adapter name
#Name = BlueZ

# Restricts all controllers to the specified transport.
#ControllerMode = dual

# Default privacy setting.
# discoverable, and Network Privacy Mode for scanning.
#Privacy = off

[Policy]
#AutoEnable=true
"""


class MakeLeConfTest(unittest.TestCase):
    def test_replaces_commented_defaults(self):
        out = lemode.make_le_conf(STOCK).splitlines()
        self.assertIn("ControllerMode = le", out)
        self.assertIn("Privacy = device", out)
        self.assertNotIn("#ControllerMode = dual", out)
        # prose mentioning "Privacy" must not be touched
        self.assertIn("# discoverable, and Network Privacy Mode for scanning.",
                      out)
        self.assertIn("[Policy]", out)

    def test_inserts_into_general_when_missing(self):
        out = lemode.make_le_conf("[General]\nName = box\n").splitlines()
        self.assertEqual(out[0], "[General]")
        self.assertIn("ControllerMode = le", out[1:3])
        self.assertIn("Privacy = device", out[1:3])

    def test_empty_config(self):
        out = lemode.make_le_conf("").splitlines()
        self.assertEqual(out[0], "[General]")
        self.assertIn("ControllerMode = le", out)

    def test_overrides_explicit_values(self):
        out = lemode.make_le_conf(
            "[General]\nControllerMode = bredr\nPrivacy=off\n").splitlines()
        self.assertIn("ControllerMode = le", out)
        self.assertIn("Privacy = device", out)

    def test_dropin_points_to_le_conf(self):
        text = lemode.dropin_text("/usr/libexec/bluetooth/bluetoothd")
        self.assertIn("ExecStart=\n", text)
        self.assertIn(f"-f {lemode.LE_CONF}", text)


if __name__ == "__main__":
    unittest.main()
