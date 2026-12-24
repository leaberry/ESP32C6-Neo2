"""Extract selected files from the owner's US Manager 3.9.3 archive on Windows."""
import hashlib
import importlib.util
from pathlib import Path
import subprocess
import sys
import zipfile

ROOT = Path(__file__).resolve().parents[1]
OUT = ROOT / "vendor-private"
SCRIPTS = ROOT / "references/betawise/research/wireless-server"


def load(name):
    spec = importlib.util.spec_from_file_location(name, SCRIPTS / (name + ".py"))
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def checked(data, digest):
    if hashlib.sha256(data).hexdigest() != digest:
        raise ValueError("Unexpected version or damaged input")
    return data


def main(archive):
    checked(archive.read_bytes(), "ca87e733af62a24e4713a1b04059fae0ea03f47754240b7da64cfec9e821d0f0")
    with zipfile.ZipFile(archive) as z:
        cab = z.extract("NEOManager3_9_3USPC/Data1.cab", OUT)
    for name in ("renaissance_receiver*", "wirelessupdate.os3kapp", "wirelessfiletransfer.os3kapp",
                 "responder.os3kapp", "acceleratedreader.os3kapp", "beamer.os3kapp", "keywordswireless.os3kapp",
                 "mathfactsinaflash.os3kapp", "controlpanel.os3kapp", "renaissance_wireless_server*",
                 "rpgateway*", "kwgateway.exe"):
        subprocess.run(["expand.exe", cab, "-F:" + name, OUT], check=True, stdout=subprocess.DEVNULL)
    receiver = load("decode-receiver")
    updater = load("decode-neo-modules")
    fud, = OUT.glob("renaissance_receiver_0120.*")
    image, report = receiver.decode(checked(fud.read_bytes(), receiver.EXPECTED))
    (OUT / "receiver.bin").write_bytes(image)
    print("receiver", report["sha256"], report["page_count"], "pages")
    src = checked((OUT / "wirelessupdate.os3kapp").read_bytes(), updater.EXPECTED)
    for start, label in [(0x17f2, "01.30"), (0xccf2, "02.00")]:
        image, report = updater.decode_resource(src, start, label)
        (OUT / f"module-{label}.bin").write_bytes(image)
        print(label, report["sha256"], report["record_count"], "records")


if __name__ == "__main__":
    main(Path(sys.argv[1]))
