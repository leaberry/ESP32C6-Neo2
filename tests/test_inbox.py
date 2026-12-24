import unittest
from pathlib import Path
from tempfile import TemporaryDirectory

from host.inbox import Inbox, alpha_text, unpack


class InboxTest(unittest.TestCase):
    def test_restart_retry_and_conflict(self):
        with TemporaryDirectory() as d:
            path = Path(d) / "test.db"
            db = Inbox(path)
            payload = b"{nf{nm\\ ../../evil}{bd\\ NEO TEST 1}}"
            doc = db.put("neo", "1", payload)
            db.db.close()
            db = Inbox(path)
            self.assertEqual(db.put("neo", "1", payload), doc)
            with self.assertRaises(ValueError):
                db.put("neo", "1", payload.replace(b"1", b"2"))
            self.assertEqual(len(list(db.list())), 1)
            self.assertEqual(db.db.execute("SELECT original FROM documents").fetchone()[0], payload)
            db.db.close()

    @unittest.skipUnless(Path("references/neotools/neotools/character_map/en-us.txt").exists(),
                         "requires local NeoTools reference")
    def test_map(self):
        self.assertEqual(alpha_text(b"Caf\xe9\rA\x81B\xa7"), "Caf\u00e9\nA B")

    def test_bad_input(self):
        for blob in (b"", b"{nf}", b"{nf{bd\\ missing"):
            with self.assertRaises(ValueError):
                unpack(blob)
