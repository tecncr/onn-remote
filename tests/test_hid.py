import unittest

from onn_remote import hid


class ReportMapTest(unittest.TestCase):
    def test_collections_are_balanced(self):
        rm = hid.REPORT_MAP
        opens = closes = 0
        i = 0
        while i < len(rm):
            prefix = rm[i]
            size = {0: 0, 1: 1, 2: 2, 3: 4}[prefix & 0x03]
            if prefix & 0xFC == 0xA0:
                opens += 1
            elif prefix & 0xFC == 0xC0:
                closes += 1
            i += 1 + size
        self.assertEqual(i, len(rm), "report map items overrun the buffer")
        self.assertEqual(opens, 2)
        self.assertEqual(closes, 2)

    def test_report_ids_present(self):
        rm = hid.REPORT_MAP
        self.assertIn(bytes([0x85, hid.KBD_REPORT_ID]), rm)
        self.assertIn(bytes([0x85, hid.CONSUMER_REPORT_ID]), rm)


class ReportsTest(unittest.TestCase):
    def test_keyboard_report(self):
        kind, down, up = hid.reports(hid.kbd(hid.K_UP))
        self.assertEqual(kind, "kbd")
        self.assertEqual(down, bytes([0, 0, 0x52, 0, 0, 0, 0, 0]))
        self.assertEqual(up, bytes(8))

    def test_consumer_report_is_little_endian(self):
        kind, down, up = hid.reports(hid.BUTTONS["home"][1])
        self.assertEqual(kind, "cc")
        self.assertEqual(down, bytes([0x23, 0x02]))
        self.assertEqual(up, bytes(2))

    def test_consumer_dpad_variant(self):
        table = hid.buttons_for("consumer")
        self.assertEqual(table["ok"][1], hid.cc(0x0041))
        self.assertEqual(table["home"], hid.BUTTONS["home"])
        self.assertEqual(hid.buttons_for()["ok"][1], hid.kbd(hid.K_ENTER))


class TextTest(unittest.TestCase):
    def test_shift_for_uppercase_and_symbols(self):
        self.assertEqual(hid.ASCII_MAP["a"], (0, 0x04))
        self.assertEqual(hid.ASCII_MAP["A"], (hid.SHIFT, 0x04))
        self.assertEqual(hid.ASCII_MAP["!"], (hid.SHIFT, 0x1E))
        self.assertEqual(hid.ASCII_MAP["0"], (0, 0x27))

    def test_all_printable_ascii_supported(self):
        for code in range(0x20, 0x7F):
            self.assertIn(chr(code), hid.ASCII_MAP, repr(chr(code)))

    def test_text_actions_skip_unsupported(self):
        actions, skipped = hid.text_actions("Hi ñ\n")
        self.assertEqual(skipped, 1)
        self.assertEqual(actions[0], hid.kbd(0x0B, hid.SHIFT))
        self.assertEqual(actions[-1], hid.kbd(hid.K_ENTER))


if __name__ == "__main__":
    unittest.main()
