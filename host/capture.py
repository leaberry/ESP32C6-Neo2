import json
import secrets
import struct
import time
from datetime import datetime, timezone
from pathlib import Path

from . import mac, pcap
from .wire import CONFIGURE, STATUS, RX, OFFER, TX, Decoder, Record


def utc(us):
    return datetime.fromtimestamp(us / 1e6, timezone.utc).isoformat(timespec="microseconds")


def listen(port, channel, dwell, rssi, seconds, root, action, name=None, pan=None):
    decoder = Decoder()
    mid = secrets.randbelow(0xffffffff) + 1
    passive = Record(CONFIGURE, mid, channel, rssi, 0, 0, struct.pack("<H", dwell))
    request = Record(OFFER, mid, channel, rssi, 0, int.from_bytes(name.encode(), "little"),
                     struct.pack("<H", pan)) if name else passive
    root.mkdir(parents=True, exist_ok=False)
    with (root / "frames.pcap").open("xb") as frames, \
            (root / "events.jsonl").open("x", encoding="utf8") as events:
        frames.write(pcap.HEADER)
        frames.flush()

        def log(**row):
            print(json.dumps(row), file=events, flush=True)

        log(start=utc(time.time_ns() // 1000), port=port.name, action=action,
            channel=channel, dwell_ms=dwell, rssi_min=rssi, name=name, pan=pan)
        port.reset_input_buffer()
        offset = None
        start = time.monotonic()
        last_send = last_status = start - 1
        kept = 0
        status_us = 0
        while not (root / "stop").exists():
            now = time.monotonic()
            if offset is None:
                if now - start > 6:
                    raise TimeoutError("No configuration reply from NEO receiver")
                if now - last_send >= .7:
                    port.write(request.encode())
                    last_send = now
            elif now - last_status > 4:
                raise TimeoutError("Receiver heartbeat lost")
            elif now - start >= seconds:
                break
            elif name and now - last_send >= 6:
                port.write(request.encode())
                last_send = now
            for rec in decoder.feed(port.read(min(4096, port.in_waiting or 1))):
                if offset is None:
                    if rec.kind != STATUS or rec.mid != request.mid:
                        continue
                    if (rec.channel, rec.rssi, rec.status()["dwell_ms"]) != (channel, rssi, dwell):
                        raise ValueError("Receiver rejected configuration")
                    offset = time.time_ns() // 1000 - rec.us
                    start = time.monotonic()
                    print(f"Listening on {port.name}, writing {root}", flush=True)
                ts = offset + rec.us
                meta = dict(at=utc(ts), us=rec.us, mid=rec.mid, ch=rec.channel)
                if rec.kind == STATUS:
                    if rec.us < status_us:
                        raise ConnectionError("Receiver rebooted")
                    status_us = rec.us
                    last_status = time.monotonic()
                    log(**meta, **rec.status(), active=bool(rec.lqi), serial_errors=decoder.errors)
                elif rec.kind in (RX, TX):
                    try:
                        fields = mac.decode(rec.payload)
                    except ValueError:
                        log(**meta, malformed_length=len(rec.payload))
                        continue
                    if rec.kind == TX:
                        meta.update(direction="tx", result=rec.lqi)
                    elif fields.get("command") != "beacon_request" and not (
                            name and fields.get("dst_pan") == f"{pan:04x}"):
                        log(**meta, other=fields.get("command", fields["frame"]), rssi=rec.rssi)
                        continue
                    if rec.kind == RX or rec.lqi == 1:
                        pcap.append(frames, ts, rec.payload)
                    log(**meta, rssi=rec.rssi, lqi=rec.lqi, raw=rec.payload.hex(), **fields)
                    kept += 1
                    print(meta["at"], rec.channel, rec.rssi, fields.get("command", fields["frame"]), flush=True)
        if name:
            port.write(passive.encode())
        log(end=utc(time.time_ns() // 1000), saved=kept, serial_errors=decoder.errors)
