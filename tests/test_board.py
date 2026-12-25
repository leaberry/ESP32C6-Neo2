import json
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest

from host.board import export
from host.archive import unpack


class TestBoard(unittest.TestCase):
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
