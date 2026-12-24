import argparse
import json
from datetime import datetime, timezone
from pathlib import Path

from . import capture, mac, pcap


def main():
    cli = argparse.ArgumentParser(prog="neo-receiver")
    commands = cli.add_subparsers(dest="cmd", required=True)
    commands.add_parser("devices")
    commands.add_parser("replay").add_argument("path", type=Path)
    sniff = commands.add_parser("sniff")
    sniff.add_argument("--channel", type=int, choices=range(11, 26), default=15)
    sniff.add_argument("--port")
    sniff.add_argument("--dwell", type=int, default=0, help="ms/channel, zero holds one channel")
    sniff.add_argument("--rssi", type=int, default=-60)
    sniff.add_argument("--seconds", type=int, default=90)
    sniff.add_argument("--out", type=Path)
    sniff.add_argument("--action", default="baseline")
    args = cli.parse_args()
    if args.cmd == "replay":
        with args.path.open("rb") as source:
            for us, raw in pcap.replay(source):
                print(json.dumps(dict(at=capture.utc(us), raw=raw.hex(), **mac.decode(raw))))
        return
    import serial
    from serial.tools.list_ports import comports
    boards = [p.device for p in comports() if (p.vid, p.pid) == (0x303a, 0x1001)]
    if args.cmd == "devices":
        for port in boards:
            print(port, "Espressif USB Serial/JTAG")
        return
    if not args.port and len(boards) != 1:
        cli.error("Specify --port for the receiver")
    if args.dwell and not 10 <= args.dwell <= 5000:
        cli.error("Use 10 to 5000 ms dwell, or 0 for a fixed channel")
    if not -100 <= args.rssi <= 0 or not 1 <= args.seconds <= 3600:
        cli.error("Use RSSI -100 to 0 and duration 1 to 3600 seconds")
    root = args.out or Path("local") / datetime.now(timezone.utc).strftime("%Y%m%dT%H%M%S.%fZ")
    with serial.Serial(args.port or boards[0], 115200, timeout=.1, write_timeout=1) as port:
        capture.listen(port, args.channel, args.dwell, args.rssi, args.seconds, root, args.action)


if __name__ == "__main__":
    main()
