from pathlib import Path
from tempfile import TemporaryDirectory
import unittest

from host.capture import listen
from host.inbox import Inbox
from host.roster import validate, enroll, slots
from host.saturn import fragments, Message
from host.simulator import ReplayPort
from host.wire import RX, Record


class RosterTests(unittest.TestCase):
    def test_interleaved(self):
        peers = [f"{n:016x}" for n in range(1, 17)]
        packets = []

        def send(transfer, service, route, data, headers=b""):
            batches = []
            for i in range(1, 17):
                body = data.replace(b"@", bytes([64+i]))
                raw = f"SDTP/1.0 /{route}\r\nri:{transfer}\r\ncl:{len(body)}\r\n".encode()
                batches.append(list(fragments(raw + headers + b"\r\n" + body, service, transfer)))
            for batch in zip(*batches, strict=True):
                for slot, frag in enumerate(batch, 1):
                    mac = bytes.fromhex("618800326e0000") + bytes((slot, 0))
                    packets.append(Record(RX, len(packets), 20, -40, 0, len(packets)*100+100, mac+frag))

        send(1, 1, "setua", br"{ua\ Wireless File Transfer}")
        send(2, 70, "sendfile", b"", b"hs:1\r\n")
        send(3, 70, "sendfile", br"{nf\i 1{nm\ File}{bd\ " + b"@" * 350 + b"}}")
        port = ReplayPort(packets)
        with TemporaryDirectory() as d:
            folder = Path(d)
            with self.assertRaises(EOFError):
                listen(port, 20, 0, -78, 5, folder / "run", "simulation", "NeoLab",
                       0x6e32, peers, folder=folder)
            self.assertEqual(len(port.routed), 48)
            for slot in range(1, 17):
                self.assertEqual([Message.parse(r.payload[8:]).route for r in port.routed if r.lqi == slot],
                                 ["200", "307", "200"])
            db = Inbox(folder / "inbox.sqlite")
            try:
                rows = db.db.execute("SELECT source,content FROM documents ORDER BY id").fetchall()
                self.assertEqual(len(set(r[0] for r in rows)), 16)
                self.assertEqual([r[1] for r in rows], [bytes([n])*350 for n in range(65,81)])
                path = folder / "peers"
                path.write_text("\n".join(peers))
                docs = list(db.list(slots(path)))
                self.assertEqual([d["slot"] for d in docs], list(range(1, 17)))
                self.assertTrue(all("source" not in d for d in docs))
            finally:
                db.db.close()

    def test_enrollment(self):
        for invalid in (["0"*16], ["f"*16], ["a"*16, "A"*16], [f"{n:016x}" for n in range(1,18)]):
            with self.assertRaises(ValueError):
                validate(invalid)
        with TemporaryDirectory() as d:
            path = Path(d) / "peers"
            events = Path(d) / "events"
            path.write_text("0123456789abcdef")
            events.write_text('{"command":"association_request","src":"123456789abcdef0"}\n'*2)
            self.assertEqual(enroll(path, events), 2)
            self.assertEqual(validate(path.read_text()), ["0123456789abcdef", "123456789abcdef0"])
            with self.assertRaises(ValueError):
                enroll(path, events)
