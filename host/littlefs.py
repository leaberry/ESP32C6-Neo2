"""Move a NeoLab SPIFFS classroom to LittleFS over native USB."""
import argparse
import json
from pathlib import Path
import subprocess
import tempfile
import time

from host.board import open_board, request
from host.migrate import (BLOCK, CURRENT, LEGACY, MIB, RECORDS, SECOND, TABLE,
                          digest, identity, require, snapshot, stable, tool, verify)

SOURCE = {
    4: {"351543f3a5af0df45fffbae3b2d23b274aef8f000a42466784461acca74dbb9b"},
    8: {CURRENT, LEGACY},
}
TARGET = {
    4: "250cb75f8271ee32dfd130a8c966c82eeaf7416ca18dbb523e710477e18034fc",
    8: "05d4ecbc8410945696892726188519a196bf7ddd367275c0dfffe1407a9d66a6",
}


def filenames(rows):
    records = {}
    for index, data in enumerate(rows, 1):
        row = json.loads(data)
        require(row["id"] == index and row["type"], f"Invalid record {index}")
        prefix = "d" if row["type"] == "deleted" else "r"
        records[f"{prefix}{index}"] = data
    return records


def backup(port, folder):
    board = identity(port)
    site, rows = snapshot(port)
    size = site["flash_mb"]
    require(size in SOURCE and site["build"].startswith("nl1-") and not site.get("verifying"),
            "Expected a confirmed NeoLab SPIFFS build on a 4 or 8 MB board")
    folder.mkdir(parents=True, exist_ok=False)
    archive = folder / "site.json"
    archive.write_text(json.dumps(dict(version=1, site=site, history=list(map(json.loads, rows)))),
                       encoding="utf8")
    # Preserve the exact JSON bytes. Inbox deletion checks the original suffix.
    records = folder / "rows"
    records.mkdir()
    for name, data in filenames(rows).items():
        (records / name).write_bytes(data)
    original = folder / "original.bin"
    print(f"Reading {size} MiB from the receiver", flush=True)
    time.sleep(1)
    tool(port, "read_flash", "--no-progress", "--flash_size", "detect", "0", hex(size*MIB), str(original))
    raw = original.read_bytes()
    require(len(raw) == size*MIB, "Incomplete flash backup")
    verify(port, original, reboot=True)
    require(digest(raw[TABLE:TABLE+3072]) in SOURCE[size], "Unrecognized source partition table")
    manifest = dict(board=board, flash=digest(raw), site=digest(archive.read_bytes()),
                    rows=[digest(row) for row in rows])
    (folder / "verified.json").write_text(json.dumps(manifest), encoding="ascii")
    print(f"Full flash verified. Saved {len(rows)} records and classroom settings.")


def load(folder):
    manifest = json.loads((folder / "verified.json").read_bytes())
    raw = (folder / "original.bin").read_bytes()
    archive = (folder / "site.json").read_bytes()
    require(digest(raw) == manifest["flash"] and digest(archive) == manifest["site"],
            "Backup failed its integrity check")
    saved = json.loads(archive)
    size = saved["site"]["flash_mb"]
    require(len(raw) == size*MIB and digest(raw[TABLE:TABLE+3072]) in SOURCE[size],
            "Unknown source partition table")
    rows = []
    for row in saved["history"]:
        prefix = "d" if row["type"] == "deleted" else "r"
        rows.append((folder / "rows" / f"{prefix}{len(rows)+1}").read_bytes())
    require([digest(row) for row in rows] == manifest["rows"] and len(rows) == saved["site"]["last"],
            "Record backup failed its integrity check")
    return manifest["board"], raw, saved["site"], rows


def pack(mk, folder, rows, length):
    records = filenames(rows)
    with tempfile.TemporaryDirectory(dir=folder) as tmp:
        work = Path(tmp)
        src, out, volume = work / "src", work / "out", work / "records.bin"
        src.mkdir()
        out.mkdir()
        for name, data in records.items():
            (src / name).write_bytes(data)
        for op, path in [("-c", src), ("-u", out)]:
            cmd = [str(mk), op, str(path), "-p", "256", "-b", str(BLOCK), "-s", str(length), str(volume)]
            run = subprocess.run(cmd, capture_output=True)
            require(run.returncode == 0, f"mklittlefs {op} failed. Check the tool and available space.")
        require({p.name: p.read_bytes() for p in out.iterdir()} == records,
                "LittleFS round trip changed the records")
        image = volume.read_bytes()
        require(len(image) == length and image[8:16] == b"littlefs", "Unexpected LittleFS image")
        print(f"LittleFS round trip matched {len(records)} files byte for byte.", flush=True)
        return image


def plan(raw, table, app, volume):
    size = len(raw)//MIB
    require(size in SOURCE and len(raw) == size*MIB and digest(raw[TABLE:TABLE+3072]) in SOURCE[size],
            "Wrong SPIFFS partition table")
    require(digest(table) == TARGET[size], "Wrong LittleFS partition table")
    require(4096 <= len(app) <= 2*MIB and app[0] == 0xe9 and app[3] >> 4 == {4: 2, 8: 3}[size]
            and app[12:14] == b"\r\0" and app[23] == 1 and app[48:52] == b"nl2-"
            and app[80:87] == b"neolab\0" and digest(app[:-32]) == app[-32:].hex(),
            "Choose a verified NeoLab LittleFS application for this board")
    start = RECORDS if size == 8 else SECOND
    require(len(volume) == len(raw)-start and volume[8:16] == b"littlefs", "Wrong records image")
    expected = bytearray(raw)
    expected[start:] = volume
    spans = [(start, len(raw))]
    # Both possible boot targets must understand the new filesystem.
    for offset in ([SECOND, 0x10000] if size == 8 else [0x10000]):
        end = offset + ((len(app)+BLOCK-1)//BLOCK)*BLOCK
        expected[offset:end] = app.ljust(end-offset, b"\xff")
        spans.append((offset, end))
    expected[TABLE:TABLE+3072] = table
    spans.append((TABLE, TABLE+BLOCK))
    return bytes(expected), spans



def check(port, site, rows, converted):
    current, data = snapshot(port)
    require(stable(current) == stable(site), "Classroom settings or devices differ")
    require(data == rows, "History differs from backup")
    require(current["slot"] == site["slot"], "Boot slot changed")
    if converted:
        require(current.get("filesystem") == "LittleFS" and current["build"].startswith("nl2-"),
                "LittleFS firmware did not start")
        require(current["used"] < current["capacity"], "LittleFS storage budget exhausted")
    else:
        require(current["build_id"] == site["build_id"], "Original firmware changed")
    print(f'{current["build"]} on {current["slot"]}. Settings and all {len(rows)} records match. '
          f'Used {current["used"]} of {current["capacity"]} bytes.', flush=True)


def migrate(action, port, folder, build, mk):
    board, raw, site, rows = load(folder)
    size = site["flash_mb"]
    original = folder / "original.bin"
    marker = folder / "converting.json"
    if action != "plan":
        require(identity(port) == board, "Wrong USB board")
    if action == "check":
        check(port, site, rows, True)
        return
    if action == "recover":
        require(marker.is_file(), "No conversion in progress")
        # Recovery uses only trusted offsets. Restore both application areas
        # and all record sectors, preserving the settings between them.
        spans = [(SECOND, len(raw)), (0x10000, 0x210000), (TABLE, TABLE+BLOCK)]
        expected, image = original, raw
    else:
        require(not marker.exists(), "Previous conversion interrupted. Check the board before recovery.")
        table = (build / "partition_table/partition-table.bin").read_bytes()
        app = (build / "neolab.bin").read_bytes()
        volume = pack(mk, folder, rows, len(raw)-(RECORDS if size == 8 else SECOND))
        image, spans = plan(raw, table, app, volume)
        print(f"Prepared {size} MB image. Settings and boot selection stay in place.", flush=True)
        if action == "plan":
            return
        check(port, site, rows, False)
        expected = folder / "expected.bin"
        expected.write_bytes(image)
        require(expected.read_bytes() == image, "Could not save the verification image")
        time.sleep(1)
        try:
            verify(port, original)
        except Exception:
            tool(port, "flash_id", reboot=True)
            raise
        marker.write_text(json.dumps({"target": digest(image)}), encoding="ascii")
    for start, end in spans:
        print(f"Writing and verifying {hex(start)} through {hex(end-1)}", flush=True)
        part = folder / "sectors.bin"
        part.write_bytes(image[start:end])
        tool(port, "write_flash", "--flash_size", "keep", hex(start), str(part))
    verify(port, expected, reboot=True)
    print("Full flash verified. Waiting for startup.", flush=True)
    time.sleep(10)
    if action == "apply":
        with open_board(port) as serial:
            require(request(serial, "FSCHECK") == "OK", "LittleFS write and read test failed")
        print("Temporary record written, renamed, read back and removed.", flush=True)
    check(port, site, rows, action == "apply")
    marker.unlink()


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("action", choices=("backup", "plan", "apply", "check", "recover"))
    parser.add_argument("--port", required=True)
    parser.add_argument("--folder", type=Path, required=True, help="Private backup directory")
    parser.add_argument("--build", type=Path, default=Path("."), help="Extracted firmware or IDF build")
    parser.add_argument("--mk", default="mklittlefs", help="Path to mklittlefs")
    args = parser.parse_args()
    if args.action == "backup":
        backup(args.port, args.folder)
    else:
        migrate(args.action, args.port, args.folder, args.build, args.mk)


if __name__ == "__main__":
    main()
