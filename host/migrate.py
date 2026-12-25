"""Migrate the original NeoLab dual-slot layout on an 8 MiB ESP32-C6."""
import argparse
import hashlib
import json
from pathlib import Path
import struct
import subprocess
import sys
import time

from host.board import open_board, read_row, request

MIB = 1 << 20
CHIP = 8 * MIB
TABLE = 0x8000
SECOND = 0x230000
RECORDS = 0x430000
LEGACY = "652d1bb581a1c3f63ae4a473a55b806edb415c9b25edeea28b531de5ecbc416b"
CURRENT = "6dc0e2dcca914e379fedab3162f02c1eb423c03ed5ff3ed01c9d6b4eeee812c6"
BLOCK = 4096


def require(ok, message):
    if not ok:
        raise ValueError(message)


def digest(data):
    return hashlib.sha256(data).hexdigest()


def identity(port):
    from serial.tools.list_ports import comports
    found = [p for p in comports() if p.device == port and (p.vid, p.pid) == (0x303a, 0x1001)]
    require(len(found) == 1 and found[0].serial_number, "Expected one Espressif native USB board")
    return digest(found[0].serial_number.encode())


def tool(port, *args, reboot=False):
    cmd = [sys.executable, "-m", "esptool", "--chip", "esp32c6", "--port", port, "-b", "460800",
           "--before", "default_reset", "--after", "hard_reset" if reboot else "no_reset", *args]
    run = subprocess.run(cmd, capture_output=True)
    if run.returncode:
        detail = (run.stdout + run.stderr).decode(errors="replace").strip().splitlines()
        raise RuntimeError(f"esptool {args[0]} failed. {detail[-1] if detail else run.returncode}")


def snapshot(port):
    with open_board(port) as p:
        s = json.loads(request(p, "STATE"))
        rows = []
        for i in range(1, s["last"] + 1):
            raw = read_row(p, s, i).encode()
            row = json.loads(raw)
            require(row and row["id"] == i, f"Missing record {i}")
            rows.append(raw)
        end = json.loads(request(p, "STATE"))
    require(stable(s) == stable(end), "Site changed during export. Stop all activity and retry.")
    s.pop("wifi", None)
    return s, rows


def stable(site):
    keep = {k: site[k] for k in ("site", "network", "files", "students", "practices", "poll",
                                 "prompt", "last", "removed", "default_admin")}
    keep["devices"] = [{k: d[k] for k in ("slot", "name", "vote")} for d in site["devices"]]
    return keep


def backup(port, folder):
    board = identity(port)
    s, rows = snapshot(port)
    require(s["flash_mb"] == 8 and s["ota_size"] == MIB and not s["verifying"],
            "Expected a confirmed NeoLab build with two 1 MiB slots on an 8 MiB chip")
    folder.mkdir(parents=True, exist_ok=False)
    (folder / "site.json").write_text(json.dumps(dict(version=1, site=s, history=list(map(json.loads, rows)))),
                                      encoding="utf8")
    full = folder / "original.bin"
    print("Reading 8 MiB into a private backup", flush=True)
    time.sleep(1)
    tool(port, "read_flash", "--no-progress", "--flash_size", "detect", "0", hex(CHIP), str(full))
    data = full.read_bytes()
    require(len(data) == CHIP, "Incomplete flash backup")
    print("Verifying the entire backup against flash", flush=True)
    verify(port, full, reboot=True)
    require(digest(data[TABLE:TABLE + 3072]) == LEGACY, "Unexpected source partition table")
    manifest = dict(board=board, flash=digest(data), site=digest((folder / "site.json").read_bytes()))
    (folder / "verified.json").write_text(json.dumps(manifest), encoding="ascii")
    print(f"Verified {len(data)} bytes and exported {len(rows)} records. No flash writes.")


def verify(port, path, reboot=False):
    tool(port, "verify_flash", "--flash_size", "keep", "0", str(path), reboot=reboot)


def relocate(raw, table):
    require(len(raw) == CHIP and digest(raw[TABLE:TABLE+3072]) == LEGACY, "Unexpected original layout")
    require(digest(table) == CURRENT, "Expected the NeoLab 2 MiB slot table")
    result = bytearray(raw)
    result[TABLE:TABLE+3072] = table
    result[SECOND:SECOND+MIB] = raw[0x110000:0x210000]
    # SPIFFS uses relative page numbers and counts down from the end of the
    # volume for its block magic. The end stays fixed, so keep each destination
    # magic word in place. Copy all other bytes, including the erase counts.
    for src in range(SECOND, CHIP, BLOCK):
        block = raw[src:src+BLOCK]
        magic = struct.unpack_from("<H", block, 252)[0]
        require(magic == (0x0429 ^ ((CHIP-src)//BLOCK)), "Unexpected SPIFFS block format")
        dst = RECORDS + src - SECOND
        if dst >= CHIP:
            require(block[:252] + block[256:] == b"\xff" * (BLOCK-4),
                    "The end of the records volume is occupied. Cannot shorten it safely.")
            continue
        result[dst:dst+252] = block[:252]
        result[dst+254:dst+BLOCK] = block[254:]
    return bytes(result)


def changes(old, new):
    # Copy the records first. Switch the partition table only after both
    # the records and the relocated fallback image have been verified.
    for start, end in [(RECORDS, CHIP), (SECOND, SECOND+MIB), (TABLE, TABLE+BLOCK)]:
        run = None
        for at in range(start, end, BLOCK):
            if old[at:at+BLOCK] != new[at:at+BLOCK]:
                if run is None:
                    run = at
            elif run is not None:
                yield run, at
                run = None
        if run is not None:
            yield run, end


def load_backup(folder):
    manifest = json.loads((folder / "verified.json").read_bytes())
    raw = (folder / "original.bin").read_bytes()
    site = (folder / "site.json").read_bytes()
    require(digest(raw) == manifest["flash"] and digest(site) == manifest["site"],
            "Backup failed its integrity check")
    return manifest["board"], raw, json.loads(site)


def compare(port, saved, size):
    s, rows = snapshot(port)
    require(s["ota_size"] == size, "Unexpected update slot size")
    require(stable(s) == stable(saved["site"]), "Classroom settings or device list changed")
    require(list(map(json.loads, rows)) == saved["history"], "History differs from the export")
    print(f'{s["build"]} on {s["slot"]}, {size} bytes per slot. '
          f'All {len(rows)} rows match. Records use {s["used"]} of {s["capacity"]} bytes.')


def migrate(action, port, folder, table):
    board, raw, saved = load_backup(folder)
    new = relocate(raw, table.read_bytes())
    spans = list(changes(raw, new))
    print(f"{sum(end-start for start,end in spans)//BLOCK} sectors in {len(spans)} runs")
    if action == "plan":
        return
    require(identity(port) == board, "USB device differs from the backup")
    if action == "check":
        compare(port, saved, 2*MIB)
        return
    original = folder / "original.bin"
    if action == "apply":
        compare(port, saved, MIB)
        time.sleep(1)
        print("Checking the board still matches the backup", flush=True)
        try:
            verify(port, original)
        except Exception:
            tool(port, "flash_id", reboot=True)
            raise
        image = new
    else:
        # Recovery is only for an interruption during this migration.
        require((folder / "started").is_file(), "No migration in progress")
        image = raw
    expected = folder / "expected.bin"
    expected.write_bytes(image)
    require(expected.read_bytes() == image, "Cannot save verification image")
    (folder / "started").touch()
    for start, end in spans:
        part = folder / "sectors.bin"
        part.write_bytes(image[start:end])
        print(f"Writing and verifying {hex(start)} through {hex(end-1)}", flush=True)
        tool(port, "write_flash", "--flash_size", "keep", hex(start), str(part))
    verify(port, expected, reboot=True)
    print("Full flash verified. Waiting for startup.", flush=True)
    time.sleep(8)
    compare(port, saved, 2*MIB if action == "apply" else MIB)
    (folder / "started").unlink()


def main():
    cli = argparse.ArgumentParser(description=__doc__)
    cli.add_argument("action", choices=["backup", "plan", "apply", "check", "recover"])
    cli.add_argument("--port", required=True)
    cli.add_argument("--folder", type=Path, required=True, help="Private backup directory")
    cli.add_argument("--table", type=Path, default=Path("partition_table/partition-table.bin"))
    args = cli.parse_args()
    if args.action == "backup":
        backup(args.port, args.folder)
    else:
        migrate(args.action, args.port, args.folder, args.table)


if __name__ == "__main__":
    main()
