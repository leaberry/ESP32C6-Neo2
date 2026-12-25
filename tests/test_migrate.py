"""Exercise the USB migration with synthetic IDF tables and SPIFFS blocks."""
import hashlib
import struct
import unittest

from host.migrate import BLOCK, CHIP, MIB, RECORDS, SECOND, TABLE, changes, relocate
from host.littlefs import filenames, plan


def layout(size, littlefs=False, usb=False):
    start = SECOND if size == MIB else RECORDS
    entries = [
        (0x9000, 1, 2, 0x4000, b"nvs"),
        (0xd000, 1, 0, 0x2000, b"otadata"),
        (0xf000, 1, 1, 0x1000, b"phy_init"),
        (0x10000, 0, 16, size, b"ota_0"),
        (0x110000 if size == MIB else SECOND, 0, 17, size, b"ota_1"),
        (0x210000, 1, 2, 0x20000, b"settings"),
        (start, 1, 130, CHIP-start, b"records"),
    ]
    if usb:
        entries = [(0x9000, 1, 2, 0x6000, b"nvs"), entries[2],
                   (0x10000, 0, 0, 2*MIB, b"factory"), entries[5],
                   (SECOND, 1, 130, 4*MIB-SECOND, b"records")]
    if littlefs:
        at, kind, _, length, name = entries[-1]
        entries[-1] = (at, kind, 131, length, name)
    data = b"".join(struct.pack("<HBBII16sI", 0x50aa, kind, sub, at, length, name, 0)
                    for at, kind, sub, length, name in sorted(entries))
    checksum = hashlib.md5(data, usedforsecurity=False).digest()
    return (data + b"\xeb\xeb" + b"\xff"*14 + checksum).ljust(3072, b"\xff")


class TestLittleFS(unittest.TestCase):
    def test_markers_preserve_ids_and_bytes(self):
        rows = [b'{"text":"a\\rb","id":1,"type":"inbox"}', b'{"id":2,"type":"deleted"}']
        self.assertEqual(filenames(rows), {"r1": rows[0], "d2": rows[1]})
        with self.assertRaises(ValueError):
            filenames(rows[1:])

    def test_conversion_preserves_settings_and_boot_selection(self):
        for size, slot in [(4, 2*MIB), (8, MIB), (8, 2*MIB)]:
            usb = size == 4
            raw = bytearray(b"S") * (size*MIB)
            raw[TABLE:TABLE+3072] = layout(slot, usb=usb)
            target = layout(2*MIB, littlefs=True, usb=usb)
            app = bytearray(5000)
            app[0], app[3], app[12], app[23] = 233, 32 if usb else 48, 13, 1
            app[48:52], app[80:87] = b"nl2-", b"neolab\0"
            app[-32:] = hashlib.sha256(app[:-32]).digest()
            start = SECOND if usb else RECORDS
            volume = bytearray(len(raw)-start)
            volume[8:16] = b"littlefs"
            new, spans = plan(raw, target, app, volume)
            self.assertEqual(new[0x9000:0x10000], raw[0x9000:0x10000])
            self.assertEqual(new[0x210000:SECOND], raw[0x210000:SECOND])
            self.assertEqual(new[start:], volume)
            self.assertEqual(spans[-1], (TABLE, TABLE+BLOCK))
            for at in ([0x10000] if usb else [0x10000, SECOND]):
                self.assertEqual(new[at:at+len(app)], app)
            with self.assertRaisesRegex(ValueError, "partition table"):
                plan(raw, layout(slot, usb=usb), app, volume)
            app[48:52] = b"nl1-"
            app[-32:] = hashlib.sha256(app[:-32]).digest()
            with self.assertRaisesRegex(ValueError, "LittleFS application"):
                plan(raw, target, app, volume)


class TestMigration(unittest.TestCase):
    def setUp(self):
        self.raw = bytearray(b"\xff") * CHIP
        self.raw[TABLE:TABLE+3072] = layout(MIB)
        self.raw[0x110000:0x210000] = b"B" * MIB
        self.raw[0x210000:SECOND] = b"S" * 0x20000
        self.table = layout(2*MIB)
        for at in range(SECOND, CHIP, BLOCK):
            struct.pack_into("<HH", self.raw, at+252, 0x429 ^ ((CHIP-at)//BLOCK), 0)

    def test_copy_overlapping_volume_and_both_images(self):
        for at in (SECOND, RECORDS, SECOND+CHIP-RECORDS-BLOCK):
            struct.pack_into("<H", self.raw, at, 7)
            struct.pack_into("<HI", self.raw, at+254, 3, at)
        result = relocate(self.raw, self.table)
        self.assertEqual(result[0x9000:SECOND], self.raw[0x9000:SECOND])
        self.assertEqual(result[SECOND:SECOND+MIB], self.raw[0x110000:0x210000])
        for at in range(RECORDS, CHIP, BLOCK):
            src = at - 2*MIB
            self.assertEqual(result[at:at+252], self.raw[src:src+252])
            self.assertEqual(result[at+252:at+254], self.raw[at+252:at+254])
            self.assertEqual(result[at+254:at+BLOCK], self.raw[src+254:src+BLOCK])
        spans = list(changes(self.raw, result))
        self.assertEqual(spans[-1], (TABLE, TABLE+BLOCK))
        for start, end in spans:
            self.raw[start:end] = result[start:end]
        self.assertEqual(self.raw, result)

    def test_refuse_occupied_tail(self):
        self.raw[-1] = 0
        with self.assertRaisesRegex(ValueError, "occupied"):
            relocate(self.raw, self.table)

    def test_refuse_wrong_layout_and_bad_magic(self):
        with self.assertRaisesRegex(ValueError, "table"):
            relocate(self.raw, layout(MIB))
        self.raw[SECOND+252] ^= 1
        with self.assertRaisesRegex(ValueError, "SPIFFS"):
            relocate(self.raw, self.table)
        self.raw[TABLE] ^= 1
        with self.assertRaisesRegex(ValueError, "original layout"):
            relocate(self.raw, self.table)
