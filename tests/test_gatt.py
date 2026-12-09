import unittest

try:
    import dbus  # noqa: F401
    from onn_remote import gatt, hid
except ImportError:  # dbus-python not installed
    gatt = None


@unittest.skipIf(gatt is None, "dbus-python not available")
class ReadSliceTest(unittest.TestCase):
    def test_long_value_read_in_chunks(self):
        rm = hid.REPORT_MAP
        chunks, offset = [], 0
        while offset < len(rm):
            chunk = bytes(gatt.read_slice(rm, {"offset": offset})[:22])
            chunks.append(chunk)
            offset += len(chunk)
        self.assertEqual(b"".join(chunks), rm)

    def test_no_options(self):
        self.assertEqual(bytes(gatt.read_slice(b"abc", {})), b"abc")
        self.assertEqual(bytes(gatt.read_slice(b"abc", {"offset": 3})), b"")


if __name__ == "__main__":
    unittest.main()
