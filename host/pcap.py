import struct

# LINKTYPE_IEEE802_15_4_NOFCS
GLOBAL = struct.Struct("<IHHIIII")
PACKET = struct.Struct("<IIII")
HEADER = GLOBAL.pack(0xa1b2c3d4, 2, 4, 0, 0, 125, 230)


def append(stream, utc_us, raw):
    if not 3 <= len(raw) <= 125:
        raise ValueError("invalid MAC length")
    stream.write(PACKET.pack(*divmod(utc_us, 1000000), len(raw), len(raw)) + raw)
    stream.flush()


def replay(stream):
    header = stream.read(GLOBAL.size)
    if len(header) != GLOBAL.size or header[:8] != HEADER[:8] or header[-4:] != HEADER[-4:]:
        raise ValueError("expected little-endian microsecond PCAP, link type 230")
    while block := stream.read(PACKET.size):
        if len(block) != PACKET.size:
            raise ValueError("truncated PCAP record")
        sec, us, size, full = PACKET.unpack(block)
        if us >= 1000000 or size != full or not 3 <= size <= 125:
            raise ValueError("invalid PCAP record")
        data = stream.read(size)
        if len(data) != size:
            raise ValueError("truncated PCAP frame")
        yield sec * 1000000 + us, data
