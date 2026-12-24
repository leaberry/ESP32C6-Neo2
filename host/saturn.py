"""Unsecured Saturn transfer observed on the NEO 2 radio 1.3."""
from dataclasses import dataclass, field
import re

BLOCK = 94
MAX_BYTES = 65536
TIMEOUT_US = 15_000_000


def fragments(data, service, transfer):
    if not 1 <= len(data) <= MAX_BYTES:
        raise ValueError("invalid message size")
    for pos in range(0, len(data), BLOCK):
        flags = 2 * (pos == 0) + (pos + BLOCK >= len(data))
        header = bytearray([0x18, service, flags, 0, transfer]) + pos.to_bytes(3, "little")
        header[3] = sum(header) & 255
        yield bytes(header) + data[pos:pos + BLOCK]


@dataclass
class Transfer:
    updated: int
    parts: dict = field(default_factory=dict)
    end: int | None = None


class Assembler:
    def __init__(self):
        self.active = {}

    def add(self, source, packet, now):
        if not 9 <= len(packet) <= BLOCK + 8 or packet[0] != 0x18:
            raise ValueError("unknown fragment format")
        _, service, flags, checksum, transfer = packet[:5]
        if (sum(packet[:8]) - checksum) & 255 != checksum or flags & ~3:
            raise ValueError("invalid fragment header")
        pos = int.from_bytes(packet[5:8], "little")
        part = packet[8:]
        limit = pos + len(part)
        if (pos % BLOCK or limit > MAX_BYTES or bool(flags & 2) != (pos == 0)
                or (not flags & 1 and len(part) != BLOCK)):
            raise ValueError("invalid fragment boundary")
        self.active = {k: v for k, v in self.active.items() if now - v.updated < TIMEOUT_US}
        key = source, service, transfer
        if key not in self.active and len(self.active) >= 8:
            raise ValueError("too many unfinished messages")
        state = self.active.setdefault(key, Transfer(now))
        if ((pos in state.parts and state.parts[pos] != (flags, part)) or
                (state.end is not None and (limit > state.end or flags & 1 and limit != state.end)) or
                (flags & 1 and any(index > pos for index in state.parts))):
            del self.active[key]
            raise ValueError("conflicting fragments")
        state.parts[pos] = (flags, part)
        state.updated = now
        if flags & 1:
            state.end = limit
        if state.end and (state.end + BLOCK - 1) // BLOCK == len(state.parts):
            del self.active[key]
            return b"".join(state.parts[i][1] for i in sorted(state.parts))
        return None


@dataclass(frozen=True)
class Message:
    route: str
    headers: dict
    body: bytes

    @classmethod
    def parse(cls, raw):
        head, separator, body = raw.partition(b"\r\n\r\n")
        if not separator or len(head) > 1024:
            raise ValueError("missing or oversized SDTP header")
        line, *rest = head.decode("ascii").split("\r\n")
        if not re.fullmatch(r"SDTP/1\.0 (/[a-zA-Z0-9_-]{1,40}|[0-9]{3}|1200)", line):
            raise ValueError("unrecognized SDTP start line")
        headers = {}
        for item in rest:
            key, sep, value = item.partition(":")
            if not sep or key in headers or not re.fullmatch("[a-z]+", key):
                raise ValueError("invalid SDTP header")
            headers[key] = value
        if headers.get("cl") != str(len(body)):
            raise ValueError("SDTP length mismatch")
        return cls(line.split()[1], headers, body)

    def response(self, body=b"", code=200):
        ri = self.headers.get("ri", "")
        if not re.fullmatch("[0-9]{1,5}", ri) or int(ri) > 65535:
            raise ValueError("missing or invalid request ID")
        return f"SDTP/1.0 {code}\r\nri:{ri}\r\ncl:{len(body)}\r\n\r\n".encode() + body
