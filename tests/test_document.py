"""Check the firmware byte stream independently of the dashboard and NEO."""
import json
from pathlib import Path
import shutil
import subprocess
import tempfile
import unittest

from host.saturn import Message

ROOT = Path(__file__).resolve().parents[1]


@unittest.skipUnless(shutil.which("cc"), "A native C compiler is needed for the firmware codec")
class DocumentTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        temp = tempfile.TemporaryDirectory()
        cls.addClassCleanup(temp.cleanup)
        cls.exe = Path(temp.name) / "codec"
        src = ROOT / "appliance/main"
        subprocess.run(["cc", "-std=c11", "-Wall", "-Wextra", "-Werror", "-I", src,
                        src / "document.c", ROOT / "tests/document_codec.c", "-o", cls.exe], check=True)

    def test_all_offsets_and_escaping(self):
        for size in (1, 1200, 1201, 4800, 51200, 65536, 102400):
            for pattern in (b'a"b\r{}\\ ', b'\\', b'X'):
                with self.subTest(size=size, pattern=pattern):
                    text = (pattern * size)[:size]
                    encoded = text.replace(b"\\", b"\\\\").replace(b"{", b"\\{").replace(b"}", b"\\}")
                    wire = subprocess.check_output([self.exe, "send"], input=text)
                    msg = bytearray()
                    i = 0
                    while i < len(wire):
                        n = wire[i]
                        packet = wire[i+1:i+1+n]
                        i += n + 1
                        self.assertEqual(n, len(packet))
                        self.assertEqual(packet[:3], bytes([24, 70, 2 * (not msg) + (i == len(wire))]))
                        self.assertEqual(packet[3], (sum(packet[:8]) - packet[3]) & 255)
                        self.assertEqual(packet[4], 91)
                        self.assertEqual(int.from_bytes(packet[5:8], "little"), len(msg))
                        if i < len(wire):
                            self.assertEqual(n, 102)
                        msg.extend(packet[8:])
                    result = Message.parse(bytes(msg))
                    self.assertEqual((result.route, result.headers["ri"]), ("1200", "65535"))
                    self.assertEqual(result.body, br"{nf{bd\ " + encoded + b"}}")
                    upload = br"{nf\i 1{nm\ File}{bd\ " + encoded + b"}}"
                    row = subprocess.check_output([self.exe, str(len(upload))], input=upload)
                    self.assertEqual(json.loads(row)["text"].encode("latin1"), text)

    def test_truncation_bad_escaping_and_overflow(self):
        start = br"{nf\i 1{nm\ File}{bd\ "
        for data in [b"a"*102401, b"\\", br"\x", b"{", b"}", b"\0"]:
            payload = start + data + b"}}"
            run = subprocess.run([self.exe, str(len(payload))], input=payload, capture_output=True)
            self.assertEqual(run.returncode, 1)
        for n in (0, 102401):
            self.assertEqual(subprocess.run([self.exe, "send"], input=b"a"*n).returncode, 1)
        self.assertEqual(subprocess.run([self.exe, "400"], input=start, capture_output=True).returncode, 1)

    def test_original_byte_values(self):
        text = bytes(range(1, 256))
        encoded = text.replace(b"\\", b"\\\\").replace(b"{", b"\\{").replace(b"}", b"\\}")
        payload = br"{nf\i 1{nm\ File}{bd\ " + encoded + b"}}"
        row = subprocess.check_output([self.exe, str(len(payload))], input=payload)
        self.assertEqual(json.loads(row)["text"].encode("latin1"), text)
