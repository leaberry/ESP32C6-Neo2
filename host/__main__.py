import argparse
import json
from datetime import datetime, timezone
from pathlib import Path

from . import capture, mac, pcap
from .responder import Poll
from .roster import slots


def main():
    cli = argparse.ArgumentParser(prog="neo-receiver")
    commands = cli.add_subparsers(dest="cmd", required=True)
    commands.add_parser("devices")
    classroom = commands.add_parser("classroom")
    classroom.add_argument("report", choices=("votes", "reading", "typing"))
    classroom.add_argument("--peer", type=Path, default=Path("local/peer.txt"))
    enroll = commands.add_parser("enroll")
    enroll.add_argument("events", type=Path)
    enroll.add_argument("--peer", type=Path, default=Path("local/peer.txt"))
    math = commands.add_parser("math").add_subparsers(dest="op", required=True)
    student = argparse.ArgumentParser(add_help=False)
    student.add_argument("--student", required=True, choices=("test1", "test2", "test3"))
    report = math.add_parser("results", parents=[student])
    report.add_argument("--format", choices=("json", "csv"), default="json")
    report.add_argument("--details", action="store_true", help="Include individual answers in JSON")
    assign = math.add_parser("assign", parents=[student])
    assign.add_argument("--level", type=int, choices=(1, 2), required=True)
    assign.add_argument("--goal", type=int, help="Target time in seconds (5 to 300)")
    inbox = commands.add_parser("inbox").add_subparsers(dest="op", required=True)
    inbox.add_parser("list").add_argument("--peer", type=Path, default=Path("local/peer.txt"))
    inbox.add_parser("export").add_argument("id", type=int)
    commands.add_parser("replay").add_argument("path", type=Path)
    sniff = argparse.ArgumentParser(add_help=False)
    sniff.add_argument("--channel", type=int, choices=range(11, 26), default=20)
    sniff.add_argument("--port")
    sniff.add_argument("--dwell", type=int, default=0, help="ms/channel, zero holds one channel")
    sniff.add_argument("--rssi", type=int, help="Minimum dBm, default -96 with roster or -78 without")
    sniff.add_argument("--seconds", type=int, default=3600)
    sniff.add_argument("--out", type=Path)
    sniff.add_argument("--action", default="baseline")
    commands.add_parser("sniff", parents=[sniff])
    offer = commands.add_parser("serve", parents=[sniff], help="Advertise an experimental receiver")
    offer.add_argument("--name", default="NeoLab")
    offer.add_argument("--peer", type=Path, help="Roster with one NEO address per line")
    offer.add_argument("--offer-file", type=Path, action="append", help="Offer a short ASCII text via Cmd+O. Repeat for a menu.")
    offer.add_argument("--pan", type=lambda v: int(v, 0), default=0x6e32)
    offer.add_argument("--poll-id", type=int, default=Poll.number)
    offer.add_argument("--prompt", default=Poll.prompt, help="Responder A/B question and choices")
    args = cli.parse_args()
    if args.cmd == "classroom":
        from .classroom import report
        for row in report(Path("local"), args.report, slots(args.peer)):
            print(json.dumps(row))
        return
    if args.cmd == "enroll":
        from .roster import enroll
        try:
            print("Enrolled device", enroll(args.peer, args.events))
        except (OSError, ValueError) as error:
            cli.error(str(error))
        return
    if args.cmd == "math":
        from . import results
        sid = args.student[-1]
        folder = Path("local")
        if args.op == "assign":
            if args.goal is not None and not 5 <= args.goal <= 300:
                cli.error("Use 5 to 300 seconds for the time goal")
            with results.connect(folder) as db:
                db.execute("UPDATE students SET level=?, goal=coalesce(?,goal) WHERE id=?",
                           (args.level, args.goal, sid))
                goal, = db.execute("SELECT goal FROM students WHERE id=?", (sid,)).fetchone()
            print(args.student, "level", args.level, "goal", goal, "seconds")
        else:
            if args.details and args.format != "json":
                cli.error("--details requires JSON output")
            rows = results.results(folder, sid, args.details)
            if args.format == "json":
                print(json.dumps(rows, indent=2))
            else:
                import csv
                import sys
                writer = csv.DictWriter(sys.stdout, fieldnames=(
                    "student", "level", "work", "received", "status", "correct", "incorrect", "total", "elapsed", "goal"),
                    lineterminator="\n")
                writer.writeheader()
                writer.writerows(rows)
        return
    if args.cmd == "inbox":
        from .inbox import Inbox
        db = Inbox(Path("local/inbox.sqlite"))
        if args.op == "list":
            for doc in db.list(slots(args.peer)):
                print(json.dumps(doc))
        else:
            print(db.export(args.id, Path("local/exports")))
        db.db.close()
        return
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
    if args.cmd == "serve" and (args.dwell or not 0 < args.pan < 65535 or
                                not args.name.isascii() or not args.name.isalnum() or len(args.name) > 8):
        cli.error("Use a fixed channel, PAN 1 to 65534 and 1 to 8 ASCII letters or digits")
    if args.rssi is None:
        args.rssi = -96 if getattr(args, "peer", None) else -78
    if not -100 <= args.rssi <= 0 or not 1 <= args.seconds <= 3600:
        cli.error("Use RSSI -100 to 0 and duration 1 to 3600 seconds")
    root = args.out or Path("local") / datetime.now(timezone.utc).strftime("%Y%m%dT%H%M%S.%fZ")
    peer = None
    if getattr(args, "peer", None):
        from .roster import validate
        try:
            peer = validate(args.peer.read_text(encoding="ascii"))
        except (OSError, ValueError) as error:
            cli.error(str(error))
    download = None
    if getattr(args, "offer_file", None):
        from .services import prepare_menu
        if not peer:
            cli.error("--offer-file requires --peer")
        try:
            download = prepare_menu(args.offer_file)
        except (ValueError, OSError) as exc:
            cli.error(str(exc))
    try:
        poll = Poll(args.poll_id, args.prompt) if args.cmd == "serve" else Poll()
    except ValueError as exc:
        cli.error(str(exc))
    try:
        with serial.Serial(args.port or boards[0], 115200, timeout=.1, write_timeout=1) as port:
            capture.listen(port, args.channel, args.dwell, args.rssi, args.seconds, root, args.action,
                           getattr(args, "name", None), getattr(args, "pan", None), peer, download, poll=poll)
    except KeyboardInterrupt:
        print("Stopped")


if __name__ == "__main__":
    main()
