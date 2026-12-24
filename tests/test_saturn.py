from pathlib import Path
import unittest

from host.mac import decode
from host.saturn import Assembler, fragments, Message, TIMEOUT_US


class SaturnTest(unittest.TestCase):
    def test_beacon(self):
        raw = bytes.fromhex(Path("fixtures/neolab.hex").read_text())
        self.assertEqual(decode(raw)["name"], "NeoLab")
        self.assertTrue(decode(raw)["checksum_ok"])
        self.assertFalse(decode(raw[:-1] + b"\0")["checksum_ok"])

    def test_observed_headers(self):
        parts = list(fragments(bytes(102), 1, 1))
        self.assertEqual(parts[0][:8].hex(), "1801021c01000000")
        self.assertEqual(parts[1][:8].hex(), "18010179015e0000")

    def test_reordering_and_duplicates(self):
        for length in (1, 94, 95, 256, 2048, 65536):
            data = bytes(i % 256 for i in range(length))
            parts = list(fragments(data, 1, 45))
            a = Assembler()
            for part in reversed(parts[1:]):
                self.assertIsNone(a.add("dev", part, 1))
                self.assertIsNone(a.add("dev", part, 2))
            self.assertEqual(a.add("dev", parts[0], 3), data)
            self.assertFalse(a.active)

    def test_corruption_and_timeout(self):
        first, last = list(fragments(bytes(100), 1, 2))
        a = Assembler()
        for bad in (first[:7], first[:-1], first[:3] + b"\0" + first[4:]):
            with self.assertRaises(ValueError):
                a.add("dev", bad, 0)
        self.assertIsNone(a.add("dev", first, 0))
        self.assertIsNone(a.add("other", last, 1))
        self.assertIsNone(a.add("dev", last, TIMEOUT_US))
        with self.assertRaises(ValueError):
            a.add("dev", last[:-1] + b"X", TIMEOUT_US + 1)

    def test_sdtp(self):
        head = b"SDTP/1.0 /asdev\r\nri:515\r\ncl:4\r\n\r\n"
        msg = Message.parse(head + b"{di}")
        self.assertEqual(msg.response(), b"SDTP/1.0 200\r\nri:515\r\ncl:0\r\n\r\n")
        for bad in (head, head + b"{di}z", head[:-2] + b"ri:4\r\n\r\n{di}"):
            with self.assertRaises(ValueError):
                Message.parse(bad)
