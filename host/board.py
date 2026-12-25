"""Optional USB setup and portable exports for the standalone firmware."""
import argparse
import json
from pathlib import Path
import time
import zlib

from .roster import validate


def read_line(port, limit):
    # Pyserial's read_until reads one byte at a time. Fast native USB
    # transfers can overrun the Windows serial buffer before it catches up.
    if not hasattr(port, "in_waiting"):
        return port.read_until(b"\n", limit)
    line = bytearray()
    until = time.monotonic() + max(1, port.timeout)
    while len(line) < limit and time.monotonic() < until:
        part = port.read(min(limit - len(line), max(1, port.in_waiting)))
        if not part:
            break
        line.extend(part)
        if b"\n" in part:
            break
    return bytes(line)


def request(port, command):
    port.write((command + "\n").encode("ascii"))
    line = read_line(port, 620000)
    if not line.endswith(b"\n"):
        raise TimeoutError("No complete response from standalone NeoLab")
    return line.decode().rstrip("\r\n")


def open_board(device, *, diagnostics=False):
    import serial
    port = serial.Serial(None, 115200, timeout=1, write_timeout=3)
    port.dtr = False
    port.rts = False
    port.port = device
    port.open()
    try:
        # A diagnostic download shouldn't require loading the classroom.
        probe = b"\nADDRESS\n" if diagnostics else b"\nSTATE\n"
        prefixes = (b"setup ", b"home ", b"joining ") if diagnostics else (b'{"site":',)
        for _ in range(12):
            port.reset_input_buffer()
            port.write(probe)
            data = read_line(port, 100000)
            if data.startswith(prefixes) and data.endswith(b"\n"):
                port.timeout = 8
                return port
            time.sleep(.3)
        raise TimeoutError("Standalone firmware did not answer on " + device)
    except BaseException:
        port.close()
        raise


def read_row(port, state, index):
    if not state.get("row_crc"):
        return request(port, f"ROW {index}")
    for _ in range(3):
        try:
            row, sep, check = request(port, f"ROWX {index}").rpartition("#")
        except (UnicodeDecodeError, TimeoutError):
            port.reset_input_buffer()
            continue
        if sep and check == f"{zlib.crc32(row.encode()):08x}":
            return row
    raise ValueError(f"USB checksum failed for record {index}. Retry the export.")


def read_diagnostics(port):
    for _ in range(3):
        try:
            report, sep, check = request(port, "DIAG").rpartition("#")
        except (UnicodeDecodeError, TimeoutError):
            port.reset_input_buffer()
            continue
        if report.startswith("NeoLab diagnostics\r") and sep and check == f"{zlib.crc32(report.encode()):08x}":
            return report.replace("\r", "\n")
    raise ValueError("No valid diagnostic report. Check the firmware version and USB connection.")


def load_documents(port, state):
    for doc in state["files"]:
        if "revision" not in doc:
            continue
        parts = []
        for offset in range(0, doc["length"], 1536):
            chunk = request(port, f"BOOK {doc['id']} {doc['revision']} {offset}")
            if not chunk.endswith(".") or len(chunk) != min(1536, doc["length"] - offset) + 1:
                raise ValueError("Shelf changed during export")
            parts.append(chunk[:-1])
        doc["text"] = "".join(parts)
    return state


def export(port, path):
    state = json.loads(request(port, "STATE"))
    load_documents(port, state)
    state.pop("wifi", None)
    with path.open("x", encoding="utf-8") as out:
        out.write('{"version":1,"site":')
        json.dump(state, out)
        out.write(',"history":[')
        for index in range(1, state["last"]+1):
            row = json.loads(read_row(port, state, index))
            if not row or row["id"] != index:
                raise ValueError(f"Missing entry {index}")
            if index > 1:
                out.write(",")
            json.dump(row, out)
        out.write("]}\n")


def main():
    from serial.tools.list_ports import comports
    cli = argparse.ArgumentParser()
    cli.add_argument("--port")
    cli.add_argument("action", choices=("access", "status", "pair", "export", "diagnostics", "clock", "check",
                                       "wifi-only", "radio", "web", "native", "address", "setup-ap"))
    cli.add_argument("--peer", type=Path, default=Path("local/peer.txt"))
    cli.add_argument("--out", type=Path)
    args = cli.parse_args()
    ports = [p.device for p in comports() if (p.vid,p.pid)==(0x303a,0x1001)]
    if not args.port and len(ports) != 1:
        cli.error("Specify the C6 with --port")
    if args.port and args.port not in ports:
        cli.error("Expected Espressif native USB Serial/JTAG")
    with open_board(args.port or ports[0], diagnostics=args.action == "diagnostics") as port:
        port.reset_input_buffer()
        if args.action == "access":
            wifi, password = request(port, "ACCESS").split()
            print("Setup network", wifi, "\nSetup password", password, "\nSetup http://192.168.4.1/")
            login = request(port, "ADMIN")
            print("Home dashboard username admin")
            print("Default password 0000. Change it under Receiver." if login == "default"
                  else "Use your existing dashboard password." if login == "custom"
                  else "Dashboard password " + login)
            print("Current network mode and address", request(port, "ADDRESS"))
        elif args.action == "address":
            print(request(port, "ADDRESS"))
        elif args.action == "setup-ap":
            print(request(port, 'JOIN {"setup":true}'))
        elif args.action == "pair":
            peers = validate(args.peer.read_text(encoding="ascii"))
            for p in peers:
                if request(port, "PAIR " + p) != "OK":
                    raise ValueError("Roster full or pairing failed")
            print("Registered",len(peers),"devices")
        elif args.action == "status":
            s = json.loads(request(port, "STATE"))
            print(s["site"],s["network"],len(s["devices"]),"devices,",s["last"],"records,",
                  s["heap"],"bytes of free RAM,",s["status"])
        elif args.action == "check":
            print(request(port, "CHECK"))
        elif args.action == "radio":
            print(request(port, "RADIO"))
        elif args.action in ("web", "native"):
            print(request(port, args.action.upper()))
        elif args.action == "wifi-only":
            print(request(port, "WIFI"))
        elif args.action == "clock":
            print(request(port, 'POST {"op":"clock","time":%d}' % time.time()))
        elif args.action in ("export", "diagnostics"):
            folder = Path("local/exports")
            folder.mkdir(exist_ok=True, parents=True)
            if args.action == "diagnostics":
                report = read_diagnostics(port)
                path = args.out or folder / time.strftime("neolab-diagnostics-%Y%m%d-%H%M%S.txt")
                with path.open("x", encoding="utf-8") as out:
                    out.write(report)
            else:
                path = args.out or folder / time.strftime("neolab-%Y%m%d-%H%M%S.json")
                export(port,path)
            print(path)


if __name__ == "__main__":
    main()
