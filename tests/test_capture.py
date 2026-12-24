from io import BytesIO
from pathlib import Path
import unittest
from tempfile import TemporaryDirectory
from host.capture import listen
from host.simulator import ReplayPort

from host import mac, pcap, wire


class CaptureTest(unittest.TestCase):
    def setUp(self):
        self.requests = [bytes.fromhex(x) for x in Path("fixtures/discovery.hex").read_text().splitlines()]

    def test_stream_recovery(self):
        rec = wire.Record(wire.RX, 123, 12, -66, 10, 25292222, self.requests[0])
        good = rec.encode()
        bad = bytearray(good)
        bad[-1] ^= 1
        stream = b"boot" + bad + good[:9] + good + good
        for size in (1, 7, len(stream)):
            decoder = wire.Decoder()
            items = [item for i in range(0, len(stream), size)
                     for item in decoder.feed(stream[i:i + size])]
            self.assertEqual(items, [rec, rec])
            self.assertGreaterEqual(decoder.errors, 2)
            self.assertFalse(decoder.pending)

    def test_discovery(self):
        for frame in self.requests:
            fields = mac.decode(frame)
            self.assertEqual(fields["dst"], "ffff")
            self.assertEqual(fields["command"], "beacon_request")
            self.assertNotIn("src", fields)
            for size in range(len(frame)):
                with self.assertRaises(ValueError):
                    mac.decode(frame[:size])

    def test_pcap(self):
        data = BytesIO()
        data.write(pcap.HEADER)
        for n, frame in enumerate(self.requests):
            pcap.append(data, 1000001 + n, frame)
        self.assertEqual(list(pcap.replay(BytesIO(data.getvalue()))),
                         list(enumerate(self.requests, 1000001)))
        for bad in (data.getvalue()[:-1], b"", bytes(24), pcap.HEADER + bytes(16)):
            with self.assertRaises(ValueError):
                list(pcap.replay(BytesIO(bad)))

    def test_serial_to_capture(self):
        frames = [wire.Record(wire.RX, n, 12, -46, 11, 100 * n, raw)
                  for n, raw in enumerate(self.requests, 1)]
        with TemporaryDirectory() as tmp:
            root = Path(tmp) / "run"
            with self.assertRaises(EOFError):
                listen(ReplayPort(frames), 12, 0, -60, 1, root, "test")
            with (root / "frames.pcap").open("rb") as stream:
                saved = list(pcap.replay(stream))
            self.assertEqual([x[1] for x in saved], self.requests)
            self.assertEqual(saved[1][0] - saved[0][0], 100)
