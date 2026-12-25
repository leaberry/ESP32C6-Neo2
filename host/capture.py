import json
import secrets
import sqlite3
import struct
import time
from datetime import datetime, timezone
from pathlib import Path

from . import mac, pcap, saturn
from .roster import validate
from .responder import Poll
from .services import Services
from .wire import CONFIGURE, STATUS, RX, OFFER, TX, PEER, REPLY, Decoder, Record


def utc(us):
    return datetime.fromtimestamp(us / 1e6, timezone.utc).isoformat(timespec="microseconds")


def listen(port, channel, dwell, rssi, seconds, root, action, name=None, pan=None, peer=None, download=None,
           folder=Path("local"), poll=Poll()):
    decoder = Decoder()
    peers = validate(peer) if peer else []
    clients = {i: Services(p, folder, download, poll) for i, p in enumerate(peers, 1)}
    assemblers = {i: saturn.Assembler() for i in clients}
    replies = {}
    mid = secrets.randbelow(0xffffffff) + 1
    passive = Record(CONFIGURE, mid, channel, rssi, 0, 0, struct.pack("<H", dwell))
    request = Record(OFFER, mid, channel, rssi, 0, int.from_bytes(name.encode(), "little"),
                     struct.pack("<H", pan)) if name else passive
    config = request.encode()
    for i, p in enumerate(peers, 1):
        config += Record(PEER, mid, channel, rssi, i, int(p, 16), request.payload).encode()
    root.mkdir(parents=True, exist_ok=False)
    with (root / "frames.pcap").open("xb") as frames, \
            (root / "events.jsonl").open("x", encoding="utf8") as events:
        frames.write(pcap.HEADER)
        frames.flush()

        def log(**row):
            print(json.dumps(row), file=events, flush=True)
            if "document" in row or "submission" in row:
                print("Saved", row.get("document", row.get("submission")), flush=True)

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
                    port.write(config)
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
                    if rec.lqi != (1 + len(peers) if peer else int(bool(name))):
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
                    log(**meta, **rec.status(), mode=rec.lqi, serial_errors=decoder.errors)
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
                    src = fields.get("src", "")
                    if fields.get("command") == "association_request" and src in peers:
                        slot = peers.index(src) + 1
                        assemblers[slot] = saturn.Assembler()
                        replies.pop(slot, None)
                        clients[slot].reset()
                        meta["slot"] = slot
                    if fields["frame"] == "data" and rec.kind == RX:
                        slot = int(src or "0", 16)
                        if (len(src) != 4 or slot not in clients or fields.get("dst") != "0000"
                                or fields.get("protected")):
                            log(**meta, rejected="unexpected MAC source or destination")
                            continue
                        services = clients[slot]
                        assembler = assemblers[slot]
                        meta["slot"] = slot
                        fragment = bytes.fromhex(fields["body"])
                        log(**meta, size=len(fragment), prefix=fragment[:8].hex())
                        try:
                            complete = assembler.add(fields["src"], fragment, rec.us)
                            if complete is None:
                                continue
                            try:
                                msg = saturn.Message.parse(complete)
                            except ValueError:
                                log(**meta, unparsed=len(complete))
                                continue
                            service, transfer = fragment[1], fragment[4]
                            log(**meta, route=msg.route, size=len(msg.body), service=service,
                                transfer=transfer, headers=sorted(msg.headers))
                            try:
                                reply = services.handle(service, transfer, msg,
                                                        lambda **row: log(**meta, **row))
                            except (ValueError, sqlite3.Error) as error:
                                log(**meta, rejected=type(error).__name__)
                                reply = msg.response(code=503)
                            if reply:
                                replies[slot] = saturn.Downlink(reply, service, transfer)
                                for part in replies[slot].fill():
                                    port.write(Record(REPLY, mid, channel, 0, slot, 0, part).encode())
                        except ValueError as error:
                            log(**meta, rejected=type(error).__name__)
                        continue
                    if fields["frame"] == "data":
                        slot = int(fields.get("dst", "0"), 16)
                        if rec.kind == TX and rec.lqi == 1 and slot in replies:
                            for part in replies[slot].ack(bytes.fromhex(fields["body"])):
                                port.write(Record(REPLY, mid, channel, 0, slot, 0, part).encode())
                            if not replies[slot].pending:
                                del replies[slot]
                        log(**meta, size=len(rec.payload), prefix=fields["body"][:16])
                        continue
                    if rec.kind == RX or rec.lqi == 1:
                        pcap.append(frames, ts, rec.payload)
                    log(**meta, rssi=rec.rssi, lqi=rec.lqi, raw=rec.payload.hex(), **fields)
                    kept += 1
                    if fields.get("command") != "poll":
                        print(meta["at"], rec.channel, rec.rssi, fields.get("command", fields["frame"]), flush=True)
        if name:
            port.write(passive.encode())
        log(end=utc(time.time_ns() // 1000), saved=kept, serial_errors=decoder.errors)
