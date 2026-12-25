"""Build and verify one NeoLab release profile in an activated ESP-IDF shell.

Run python tools/build.py --help for options. This script never opens a
serial port or flashes a board. See docs/build.md for setup and examples.
"""
import argparse
import datetime
import os
from pathlib import Path
import shutil
import subprocess
import sys

from package import ROOT, digest, read_build, write_package


def git(*args):
    return subprocess.check_output(["git", *args], cwd=ROOT, text=True).strip()


def build(size, out, symbols):
    project = ROOT / "appliance"
    folder = project / ("build" if size == 8 else "build-usb")
    if out.exists():
        raise FileExistsError(f"Choose a new output directory instead of {out}")
    if "IDF_PATH" not in os.environ:
        raise SystemExit("Activate ESP-IDF 5.5.5 first. See docs/build.md.")
    rev = git("rev-parse", "HEAD")
    idf = Path(os.environ["IDF_PATH"]) / "tools" / "idf.py"
    args = [sys.executable, str(idf), "-B", str(folder),
            "-DNEOLAB_USB_ONLY=" + ("OFF" if size == 8 else "ON")]
    # Reconfigure even on an incremental build to refresh the embedded revision.
    subprocess.run([*args, "reconfigure", "build"], cwd=project, check=True)
    version, inputs = read_build(folder, size)
    if version != "nl2-" + git("rev-parse", "--short", "HEAD") or rev != git("rev-parse", "HEAD"):
        raise ValueError("Build revision mismatch. Commit tracked edits and rebuild.")

    out.mkdir(parents=True)
    write_package(out, size, version, inputs)
    base = f"neolab-esp32c6-{size}mb"
    merged = out / f"{base}.merged.bin"
    subprocess.run([sys.executable, "-m", "esptool", "--chip", "esp32c6",
                    "merge_bin", "-o", str(merged), "@flash_args"], cwd=folder, check=True)
    # Check the merged image against the same inputs that went into the ZIP.
    data = merged.read_bytes()
    for line in inputs["flash_args"].decode().splitlines()[1:]:
        if not line.strip():
            continue
        address, name = line.split()
        start = int(address, 0)
        blob = inputs[name]
        if data[start:start+len(blob)] != blob:
            raise ValueError(f"Merged image mismatch for {name}")
        if name != "neolab.bin":
            (out / f"{base}.{Path(name).name}").write_bytes(blob)
    if symbols:
        shutil.copyfile(folder / "neolab.elf", out / f"{base}.elf")

    now = datetime.datetime.now(datetime.timezone.utc).isoformat(timespec="seconds")
    ref = os.getenv("GITHUB_REF_NAME", git("rev-parse", "--abbrev-ref", "HEAD"))
    update = "neolab.bin" if size == 8 else "USB only"
    (out / "BUILD-INFO.txt").write_text(
        f"NeoLab {version}\nCommit {rev}\nRef {ref}\nBuilt {now}\n"
        f"ESP32-C6 {size} MB\nUSB installation {base}.zip\n"
        f"Blank board at 0x0 {merged.name}\nWireless update {update}\n"
        "License and notices in LICENSE and THIRD_PARTY_NOTICES.txt\n", encoding="utf8")
    checks = "".join(f"{digest(p.read_bytes())}  {p.name}\n" for p in sorted(out.iterdir()))
    (out / "SHA256SUMS.txt").write_bytes(checks.encode("ascii"))
    print("Verified", version, "in", out)


if __name__ == "__main__":
    cli = argparse.ArgumentParser(description=__doc__)
    cli.add_argument("--size", type=int, choices=(4, 8), default=8, help="Flash size in MB (default 8)")
    cli.add_argument("--out", type=Path, required=True, help="New directory for release files")
    cli.add_argument("--symbols", action="store_true", help="Include the ELF for debugging")
    options = cli.parse_args()
    build(options.size, options.out.resolve(), options.symbols)
