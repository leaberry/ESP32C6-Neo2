"""Legacy IEEE 802.15.4 MAC frames with the PHY length and FCS removed."""

COMMANDS = {1: "association_request", 2: "association_response", 3: "disassociate",
            4: "poll", 5: "pan_conflict", 6: "orphan", 7: "beacon_request",
            8: "realignment", 9: "gts_request"}


def decode(data):
    cursor = 0

    def take(count):
        nonlocal cursor
        if cursor + count > len(data):
            raise ValueError("truncated MAC frame")
        raw = data[cursor:cursor + count]
        cursor += count
        return raw

    def address(size):
        return take(size)[::-1].hex()

    fc = int.from_bytes(take(2), "little")
    version = (fc >> 12) & 3
    kind = fc & 7
    dst, src = (fc >> 10) & 3, fc >> 14
    if version > 1 or kind > 3 or fc & 0x380 or 1 in (dst, src):
        raise ValueError("unsupported MAC layout")
    compressed = bool(fc & 64)
    if compressed and not (dst and src):
        raise ValueError("invalid PAN compression")
    out = dict(frame=("beacon", "data", "ack", "command")[kind], seq=take(1)[0],
               ack_request=bool(fc & 32), pending=bool(fc & 16), protected=bool(fc & 8))
    if dst:
        out.update(dst_pan=address(2), dst=address(2 if dst == 2 else 8))
    if src:
        out.update(src_pan=out["dst_pan"] if compressed else address(2),
                   src=address(2 if src == 2 else 8))
    if kind == 3 and not out["protected"]:
        command = take(1)[0]
        out["command"] = COMMANDS.get(command, f"unknown_{command:02x}")
    if kind == 0 and not out["protected"]:
        info = data[cursor:]
        if len(info) >= 41 and info[2:10] == b"\0\0SATURN":
            payload = info[4:]
            out.update(name=payload[10:34].split(b"\0")[0].decode("ascii", "replace"),
                       receiver_id=payload[34:36][::-1].hex(),
                       checksum_ok=sum(payload[:-1]) % 256 == payload[-1])
    out["body"] = data[cursor:].hex()
    return out
