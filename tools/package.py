"""Package the two ESP-IDF builds and a standalone OTA application."""
import argparse
import hashlib
from pathlib import Path
from zipfile import ZIP_DEFLATED, ZipFile

ROOT = Path(__file__).resolve().parents[1]
LEGAL = ("LICENSE", "THIRD_PARTY_NOTICES.txt")
TABLE_HASH = {
    4: "250cb75f8271ee32dfd130a8c966c82eeaf7416ca18dbb523e710477e18034fc",
    8: "05d4ecbc8410945696892726188519a196bf7ddd367275c0dfffe1407a9d66a6",
}
SETUP = ("host/__init__.py", "host/board.py", "host/roster.py", "host/archive.py",
         "host/migrate.py", "host/littlefs.py", "tools/wifi.ps1", "README.md",
         "docs/receiver.md", "docs/classroom.md", "docs/build.md", "docs/evidence.md",
         "docs/lab-log.md", "docs/protocol.md", "docs/status.md", "docs/usb-host.md",
         "examples/Story.txt", "docs/screenshots/writing-shelf.png",
         "docs/screenshots/progress.png")
FLASH = """NeoLab {version} for ESP32-C6 with {size} MB flash and native USB

{note}

If your current firmware starts with nl1-, follow the LittleFS migration
in docs/receiver.md first. Direct flashing will leave old records unreadable.

Export your site and save its passwords. USB flashing replaces the application,
bootloader and partition table. Use a blank board or the matching NeoLab layout.
Never erase a site you want to keep.

Extract this archive. In an ESP-IDF 5.5.5 terminal in this folder, run these
commands with your board's port in place of COM3.

python -m esptool --chip esp32c6 --port COM3 -b 460800 --before default_reset --after hard_reset write_flash "@flash_args"
python -m host.board access --port COM3

Join the private setup network printed by the second command and open
http://192.168.4.1/ or run pwsh -NoProfile -STA -File ./tools/wifi.ps1 -Port COM3
On a new site, change the admin password from 0000 under Receiver.
Updates keep your existing dashboard login. See README.md for site setup.

Keep LICENSE and THIRD_PARTY_NOTICES.txt with any firmware you distribute.
"""


def digest(data):
    return hashlib.sha256(data).hexdigest()


def read_build(build, size):
    files = ["bootloader/bootloader.bin", "partition_table/partition-table.bin", "neolab.bin"]
    if size == 8:
        files.append("ota_data_initial.bin")
    inputs = {name: (build / name).read_bytes() for name in [*files, "flash_args"]}
    commands = inputs["flash_args"].decode().splitlines()
    targets = dict(line.split() for line in commands[1:] if line.strip())
    expected = {"0x0": files[0], "0x8000": files[1], "0x10000": files[2]}
    if size == 8:
        expected["0xd000"] = files[3]
    image = inputs["neolab.bin"]
    if digest(inputs[files[1]]) != TABLE_HASH[size]:
        raise ValueError(f"Unexpected {size} MB partition table. Rebuild before packaging.")
    if targets != expected or f"--flash_size {size}MB" not in commands[0]:
        raise ValueError(f"Unexpected {size} MB flash instructions")
    if (len(image) < 4096 or image[0] != 0xe9 or image[3] >> 4 != {4: 2, 8: 3}[size] or image[12:14] != b"\r\0"
            or image[80:87] != b"neolab\0" or image[23] != 1
            or len(image) > 0x200000
            or hashlib.sha256(image[:-32]).digest() != image[-32:]):
        raise ValueError(f"Unexpected {size} MB application")
    version = image[48:80].split(b"\0")[0].decode()
    if not version.startswith("nl2-") or version.endswith("-dirty"):
        raise ValueError("Commit the firmware and run reconfigure build before packaging")
    return version, inputs


def write_package(out, size, version, inputs):
    files = dict(inputs)
    for name in LEGAL:
        data = (ROOT / name).read_bytes()
        if not data.strip():
            raise ValueError(f"Empty release document: {name}")
        files[name] = data
        (out / name).write_bytes(data)
    if size == 8:
        (out / "neolab.bin").write_bytes(inputs["neolab.bin"])
        note = ("For 8 MB and larger LittleFS boards with two 2 MiB slots.\n"
                "For future updates, upload only neolab.bin under Receiver > Update firmware.")
    else:
        note = "4 MB boards use USB for every update."
    with ZipFile(out / f"neolab-esp32c6-{size}mb.zip", "x", ZIP_DEFLATED) as archive:
        for name, data in files.items():
            archive.writestr(name, data)
        for name in SETUP:
            archive.write(ROOT / name, name)
        archive.writestr("FLASH.txt", FLASH.format(version=version, size=size, note=note))
        archive.writestr("SHA256SUMS", "".join(f"{digest(data)}  {name}\n"
                                              for name, data in files.items()))


def package(out):
    builds = {size: read_build(ROOT / "appliance" / folder, size)
              for size, folder in ((8, "build"), (4, "build-usb"))}
    if builds[4][0] != builds[8][0]:
        raise ValueError("Reconfigure both builds from the same revision")
    out.mkdir(parents=True, exist_ok=False)
    for size, (version, inputs) in builds.items():
        write_package(out, size, version, inputs)
    checks = [f"{digest(p.read_bytes())}  {p.name}\n" for p in sorted(out.iterdir())]
    (out / "SHA256SUMS").write_text("".join(checks), encoding="ascii")
    print("Packaged", builds[8][0], "in", out)


if __name__ == "__main__":
    cli = argparse.ArgumentParser(description=__doc__)
    cli.add_argument("output", type=Path, help="New output directory")
    package(cli.parse_args().output)
