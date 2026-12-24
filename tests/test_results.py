from pathlib import Path
from tempfile import TemporaryDirectory
import unittest
from xml.etree import ElementTree as ET

from host import results
from host.mathfacts import Practice
from host.saturn import Message


class MathTest(unittest.TestCase):
    def setUp(self):
        tmp = TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.folder = Path(tmp.name)

    def test_options(self):
        for level in (1, 2):
            with results.connect(self.folder) as db:
                db.execute("UPDATE students SET level=?", (level,))
            app = Practice(self.folder, "neo")
            def call(xml):
                msg = Message("/rpss", {"ri": "9"}, xml.encode())
                response = Message.parse(app.handle(msg, lambda **evt: None))
                self.assertEqual(response.route, "200")
                return ET.fromstring(response.body)
            call('<SRQ aid="RP"><OLM op="lg"><PRM u="test1" p1="1234"/></OLM></SRQ>')
            profile = call('<SRQ aid="MF"><MRT op="ptd"><PRM uid="1" cid="1" sid="1"/></MRT></SRQ>')
            self.assertEqual(profile.find("./MRT/RES").get("cg"), "90")
            xml = call(f'<SRQ aid="MF"><MRT op="gsd"><PRM uid="1" cid="1" sid="1" lid="{level}" w="P"/></MRT></SRQ>')
            qs = xml.findall("./MRT/RES/ITEMS/Q")
            self.assertEqual(len(qs), 4)
            for q in qs:
                self.assertEqual(q.get("it"), "3")
                ans = int(q.get("op1")) + int(q.get("op2"))
                choices = [int(q.get(f"d{i}")) for i in (1, 2, 3)]
                self.assertEqual(len(set(choices)), 3)
                self.assertEqual(choices[int(q.get("ck")) - 1], ans)

    def test_result_retries_and_isolation(self):
        for student, kind in (("1", "P"), ("2", "T")):
            token, _, _ = results.begin(self.folder, student, "neo")
            ids = f"{token}${student}$1${student}$1$4"
            start = f"Y$time${ids}$$$0$0$$$$4$1$N$N${kind}"
            finish = (f"N$Saved locally$time${ids}$0_1_1_1$2000_250_1000_750$4$0"
                      f"$1_1_1_1$0_0_0_0$2_5_7_8$4$1$N$N${kind}")
            def send(data):
                return results.save(self.folder, "neo", data)
            with self.assertRaises(ValueError):
                send(finish)
            self.assertEqual(send(start), "started")
            self.assertEqual(results.results(self.folder, student), [])
            with self.assertRaises(ValueError):
                results.save(self.folder, "different", finish)
            for _ in range(2):
                self.assertEqual(send(finish), "completed")
            with self.assertRaises(ValueError):
                send(finish.replace("0_1_1_1", "1_1_1_1"))
            row, = results.results(self.folder, student, details=True)
            self.assertEqual(row["items"][0], dict(number=1, correct=False, milliseconds=2000, answer="2"))
            self.assertEqual(row["goal"], 1)
            self.assertEqual((row["work"], row["correct"], row["incorrect"], row["elapsed"]),
                             (kind, 3, 1, 4.0))
        self.assertFalse(results.results(self.folder, "3"))
