import json
import os
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest

from host.board import export
from host.archive import unpack


class TestBoard(unittest.TestCase):
    @unittest.skipUnless(os.getenv("NEOLAB_TEST_PORT"), "Optional standalone C6 check")
    def test_firmware_capacity(self):
        from host.board import open_board, request
        with open_board(os.environ["NEOLAB_TEST_PORT"]) as port:
            state = json.loads(request(port, "STATE"))
        self.assertLess(4096, state["app_bytes"])
        self.assertLessEqual(state["app_bytes"], state["slot_bytes"])
        self.assertEqual(state["slot_bytes"], 2 * 1024 * 1024)
        self.assertEqual(state["filesystem"], "LittleFS")
        self.assertEqual(state["reserve"], 32768)
        self.assertEqual(state["capacity"] + state["reserve"],
                         0x3d0000 if state["ota_size"] else 0x1d0000)
        if state["flash_mb"] >= 8:
            self.assertIn(state["slot"], ("ota_0", "ota_1"))
            self.assertEqual(state["ota_size"], state["slot_bytes"])
        else:
            self.assertEqual(state["ota_size"], 0)
            self.assertEqual(state["slot"], "factory")

    def test_export_and_extract(self):
        entries = [
            {"site":"Home", "files":[{"text":"a\rb"}], "last":2},
            {"id":1, "slot":1, "type":"inbox", "text":"ONE\r\u0081"},
            {"id":2, "slot":2, "type":"math", "correct":4, "login":"test2"},
        ]

        class Port:
            def write(self, data):
                self.query = data.decode().strip()

            def read_until(self, end, limit):
                i = ["STATE", "ROW 1", "ROW 2"].index(self.query)
                return json.dumps(entries[i]).encode() + end

        with TemporaryDirectory() as tmp:
            folder = Path(tmp)
            output = folder / "site.json"
            export(Port(),output)
            with self.assertRaises(FileExistsError):
                export(Port(),output)
            unpack(output,folder / "files")
            self.assertEqual((folder / "files/inbox-1.bin").read_bytes(),b"ONE\r\x81")
            self.assertEqual((folder / "files/shelf-1.txt").read_text(),"a\nb")
            self.assertIn("test2",(folder / "files/results.csv").read_text(encoding="utf-8-sig"))
            with self.assertRaises(FileExistsError):
                unpack(output,folder / "files")

    def test_shelf_gaps_and_invalid_slots(self):
        with TemporaryDirectory() as tmp:
            source = Path(tmp) / "site.json"
            for n, ids in enumerate(([2, 7], [2, 2], [9], ["../a"], [True])):
                dest = Path(tmp) / str(n)
                files = [{"id": i, "text": "Hello"} for i in ids]
                source.write_text(json.dumps({"version": 1, "site": {"last": 0, "files": files},
                                              "history": []}))
                if n == 0:
                    unpack(source, dest)
                    self.assertEqual(sorted(p.name for p in dest.glob("shelf-*.txt")),
                                     ["shelf-2.txt", "shelf-7.txt"])
                else:
                    with self.assertRaises(ValueError):
                        unpack(source, dest)
                    self.assertFalse(dest.exists())

    def test_invalid_export(self):
        with TemporaryDirectory() as tmp:
            path = Path(tmp) / "input"
            path.write_text('{"version":1,"site":{"last":1},"history":[]}')
            with self.assertRaises(ValueError):
                unpack(path,Path(tmp) / "output")

    def test_deleted_copy_is_not_extracted_or_reported(self):
        with TemporaryDirectory() as tmp:
            path = Path(tmp) / "site.json"
            target = Path(tmp) / "files"
            rows = [{"id": 1, "type": "deleted"},
                    {"id": 2, "type": "inbox", "text": "Keep"},
                    {"id": 3, "type": "math", "correct": 4}]
            path.write_text(json.dumps({"version": 1, "site": {"last": 3, "removed": 1, "files": []},
                                        "history": rows}))
            unpack(path, target)
            self.assertFalse(list(target.glob("inbox-1.*")))
            self.assertEqual((target / "inbox-2.bin").read_bytes(), b"Keep")
            report = (target / "results.csv").read_text(encoding="utf-8-sig")
            self.assertIn("math", report)
            self.assertNotIn("deleted", report)
