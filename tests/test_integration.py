from pathlib import Path
from tempfile import TemporaryDirectory
import unittest

from host.capture import listen
from host.inbox import Inbox
from host.saturn import Message, fragments
from host.simulator import ReplayPort
from host.wire import RX, Record


class ReplayTest(unittest.TestCase):
    def test_private_transfer(self):
        packets = []

        def request(n, service, path, body=b"", headers=b""):
            raw = (f"SDTP/1.0 /{path}\r\nri:{n}\r\ncl:{len(body)}\r\n".encode()
                   + headers + b"\r\n" + body)
            for frag in fragments(raw, service, n):
                i = len(packets) + 1
                mac = bytes.fromhex("618800326e00000100") + frag
                packets.append(Record(RX, i, 20, -40, 0, 1000*i, mac))

        request(1, 1, "asdev", b"{di}")
        request(2, 1, "setua", br"{ua\ Wireless File Transfer}")
        request(3, 70, "sendfile")
        request(4, 70, "sendfile", headers=b"hs:1\r\n")
        text = b"secret document\r" * 300
        doc = br"{nf\i 1{nm\ File}{bd\ " + text + b"}}"
        request(5, 70, "sendfile", doc)
        request(6, 70, "sendfile", doc)
        request(7, 65, "rpss", b'<SRQ aid="RP"><OLM op="lg"><PRM u="test1" p1="secret pin"/></OLM></SRQ>')
        port = ReplayPort(packets)
        with TemporaryDirectory() as d:
            folder = Path(d)
            root = folder / "capture"
            with self.assertRaises(EOFError):
                listen(port, 20, 0, -78, 5, root, "simulation", "NeoLab",
                       0x6e32, "0102030405060708", folder=folder)
            for path in root.iterdir():
                self.assertNotIn(b"secret", path.read_bytes())
                self.assertNotIn(b"secret".hex().encode(), path.read_bytes())
            db = Inbox(folder / "inbox.sqlite")
            self.addCleanup(db.db.close)
            self.assertEqual([r["bytes"] for r in db.list()], [len(text)])
            for n, expected in enumerate(["200","200","300","307","200","200","200"], 1):
                reply = b"".join(f[8:] for f in port.replies if f[4] == n)
                self.assertEqual(Message.parse(reply).route, expected)
            db.db.close()
