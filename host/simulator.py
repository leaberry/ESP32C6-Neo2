"""Deterministic serial peer for capture tests. No radio operations."""
from .wire import CONFIGURE, OFFER, PEER, REPLY, STATUS, Record, Decoder, STATUS_BODY


class ReplayPort:
    name = "simulation"

    def __init__(self, packets, block=13):
        self.packets = packets
        self.block = block
        self.buffer = bytearray()
        self.replies = []

    def reset_input_buffer(self):
        self.buffer.clear()

    @property
    def in_waiting(self):
        return len(self.buffer)

    def write(self, data):
        command, *rest = Decoder().feed(data)
        if command.kind == REPLY:
            self.replies.append(command.payload)
            return len(data)
        if command.kind not in (CONFIGURE, OFFER):
            raise ValueError("unknown simulation command")
        active = int(command.kind == OFFER)
        if rest:
            peer, = rest
            if not active or peer.kind != PEER or peer.mid != command.mid:
                raise ValueError("unexpected peer")
            active = 2
        dwell = 0 if active else int.from_bytes(command.payload, "little")
        body = STATUS_BODY.pack(0, 0, dwell, bytes(32), b"simulation")
        self.buffer.extend(Record(STATUS, command.mid, command.channel, command.rssi,
                                  active, 1, body).encode())
        for rec in self.packets:
            self.buffer.extend(rec.encode())
        return len(data)

    def read(self, size):
        if not self.buffer:
            raise EOFError("end of simulated capture")
        chunk = bytes(self.buffer[:min(self.block, size)])
        del self.buffer[:len(chunk)]
        return chunk
