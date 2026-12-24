import struct
from dataclasses import dataclass
from zlib import crc32

HEADER = struct.Struct("<2sBBIHBbBQ")
STATUS_BODY = struct.Struct("<IIH32s32s")
CONFIGURE, STATUS, RX, OFFER, TX, PEER, REPLY = range(1, 8)
MAGIC = b"N2"
MAX_PAYLOAD = 125


@dataclass(frozen=True)
class Record:
    kind: int
    mid: int
    channel: int
    rssi: int
    lqi: int
    us: int
    payload: bytes

    def encode(self):
        if len(self.payload) > MAX_PAYLOAD:
            raise ValueError("oversize serial record")
        data = HEADER.pack(MAGIC, 1, self.kind, self.mid, len(self.payload),
                           self.channel, self.rssi, self.lqi, self.us) + self.payload
        return data + struct.pack("<I", crc32(data))

    def status(self):
        count, drops, dwell, elf, sdk = STATUS_BODY.unpack(self.payload)
        return dict(received=count, dropped=drops, dwell_ms=dwell, elf=elf.hex(),
                    idf=sdk.rstrip(b"\0").decode("ascii", "replace"))


class Decoder:
    def __init__(self):
        self.pending = bytearray()
        self.errors = 0

    def feed(self, block):
        buf = self.pending
        buf.extend(block)
        while len(buf) >= HEADER.size:
            if not buf.startswith(MAGIC):
                start = buf.find(MAGIC)
                del buf[:start if start >= 0 else len(buf) - 1]
                continue
            _, version, kind, mid, length, ch, rssi, lqi, us = HEADER.unpack_from(buf)
            valid = (kind in (CONFIGURE, OFFER, PEER) and length == 2 or
                     kind == REPLY and 9 <= length <= 102 or
                     kind == STATUS and length == STATUS_BODY.size or
                     kind in (RX, TX) and 3 <= length <= MAX_PAYLOAD)
            end = HEADER.size + length
            if version == 1 and valid and 11 <= ch <= 25:
                if len(buf) < end + 4:
                    break
                if crc32(buf[:end]) == struct.unpack_from("<I", buf, end)[0]:
                    body = bytes(buf[HEADER.size:end])
                    del buf[:end + 4]
                    yield Record(kind, mid, ch, rssi, lqi, us, body)
                    continue
            del buf[0]
            self.errors += 1
