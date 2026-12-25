import json
import os
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest
import zlib

from host.board import export, read_row
from host.archive import unpack


class TestBoard(unittest.TestCase):
    def test_retry_incomplete_usb_record(self):
        row = '{"text":"First#Second","id":1,"type":"inbox"}'

        class Port:
            count = 0

            def write(self, data):
                assert data == b"ROWX 1\n"
                self.count += 1

            def read_until(self, end, limit):
                data = row if self.count == 2 else row.replace("First", "")
                return data.encode() + b"#%08x\n" % zlib.crc32(row.encode())

        port = Port()
        self.assertEqual(read_row(port, {"row_crc": True}, 1), row)
        self.assertEqual(port.count, 2)
        with self.assertRaisesRegex(ValueError, "checksum"):
            read_row(port, {"row_crc": True}, 1)

    def test_long_document_export(self):
        text = "abc{}\\ \r" * 12800

        class Port:
            def write(self, data):
                self.query = data.decode().strip()

            def read_until(self, end, limit):
                if self.query == "STATE":
                    doc = dict(id=4, revision=83, length=len(text), preview=text[:180])
                    return json.dumps(dict(files=[doc], last=1)).encode() + end
                if self.query == "ROW 1":
                    row = json.dumps(dict(type="inbox", slot=1, id=1, text=text)).encode()
                    return (row + end)[:limit]
                op, doc, rev, start = self.query.split()
                if (op, doc, rev) != ("BOOK", "4", "83"):
                    raise ValueError("Wrong version")
                return text[int(start):int(start)+1536].encode() + b"." + end

        with TemporaryDirectory() as tmp:
            path = Path(tmp) / "export.json"
            export(Port(), path)
            unpack(path, Path(tmp) / "restored")
            self.assertEqual((Path(tmp) / "restored/inbox-1.bin").read_bytes(), text.encode())
            self.assertEqual((Path(tmp) / "restored/shelf-4.txt").read_text(), text.replace("\r", "\n"))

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
