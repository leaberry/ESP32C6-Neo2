"""Check the installation guide and packaging without ESP-IDF or hardware."""
import hashlib
from pathlib import Path
import re
from tempfile import TemporaryDirectory
import unittest
from unittest.mock import patch
from zipfile import ZipFile

from tools import package


class ReleaseTests(unittest.TestCase):
    def test_guide_links(self):
        root = package.ROOT
        for path in [root / "README.md", *root.glob("docs/**/*.md")]:
            for link in re.findall(r"\]\(([^)]+)\)", path.read_text(encoding="utf8")):
                target = link.split("#")[0]
                if target and "://" not in target:
                    self.assertTrue((path.parent / target).is_file(), f"{path.name} -> {link}")

    def test_usb_bundles(self):
        for size in (4, 8):
            with self.subTest(size=size), TemporaryDirectory() as tmp:
                folder = Path(tmp)
                package.write_package(folder, size, "nl2-test", {"neolab.bin": b"app"})
                self.assertEqual((folder / "neolab.bin").exists(), size == 8)
                with ZipFile(next(folder.glob("*.zip"))) as z:
                    self.assertIsNone(z.testzip())
                    checks = z.read("SHA256SUMS").decode().splitlines()
                    for name in ("LICENSE", "THIRD_PARTY_NOTICES.txt"):
                        expected = (package.ROOT / name).read_bytes()
                        self.assertEqual(z.read(name), expected)
                        self.assertEqual((folder / name).read_bytes(), expected)
                        self.assertIn(f"{hashlib.sha256(expected).hexdigest()}  {name}", checks)
                    for path in ("host/littlefs.py", "host/migrate.py", "host/board.py",
                                 "tools/wifi.ps1", "docs/receiver.md", "docs/screenshots/writing-shelf.png"):
                        self.assertIn(path, z.namelist())
                    self.assertFalse(any(n.startswith(("local/", "vendor-private/", "references/"))
                                         for n in z.namelist()))

    def test_require_release_documents(self):
        with TemporaryDirectory() as tmp, patch.object(package, "ROOT", Path(tmp)):
            out = Path(tmp) / "out"
            out.mkdir()
            (Path(tmp) / "LICENSE").write_text("MIT License")
            with self.assertRaises(FileNotFoundError):
                package.write_package(out, 8, "nl2-test", {"neolab.bin": b"app"})
            (Path(tmp) / "THIRD_PARTY_NOTICES.txt").write_text(" \n")
            with self.assertRaisesRegex(ValueError, "Empty release document"):
                package.write_package(out, 8, "nl2-test", {"neolab.bin": b"app"})
            self.assertFalse(list(out.glob("*.zip")))

    def test_reject_wrong_profile_dirty_and_damaged_app(self):
        with TemporaryDirectory() as tmp:
            build = Path(tmp)
            for name in ("bootloader/bootloader.bin", "partition_table/partition-table.bin"):
                (build / name).parent.mkdir()
                (build / name).write_bytes(b"fixture")
            (build / "flash_args").write_text("--flash_size 4MB\n0x0 bootloader/bootloader.bin\n"
                                              "0x8000 partition_table/partition-table.bin\n0x10000 neolab.bin\n")
            image = bytearray(4096)
            image[0], image[3], image[12], image[23] = 233, 32, 13, 1
            image[48:56], image[80:87] = b"nl2-test", b"neolab\0"
            def save():
                image[-32:] = hashlib.sha256(image[:-32]).digest()
                (build / "neolab.bin").write_bytes(image)
            save()
            with self.assertRaisesRegex(ValueError, "partition"):
                package.read_build(build, 4)
            with patch.dict(package.TABLE_HASH, {4: package.digest(b"fixture")}):
                self.assertEqual(package.read_build(build, 4)[0], "nl2-test")
                image[200] ^= 1
                (build / "neolab.bin").write_bytes(image)
                with self.assertRaisesRegex(ValueError, "application"):
                    package.read_build(build, 4)
                image[56:62] = b"-dirty"
                save()
                with self.assertRaisesRegex(ValueError, "Commit"):
                    package.read_build(build, 4)
                image[3] = 48
                save()
                with self.assertRaisesRegex(ValueError, "application"):
                    package.read_build(build, 4)
