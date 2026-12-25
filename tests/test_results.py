from pathlib import Path
from tempfile import TemporaryDirectory
import unittest
import os
from xml.etree import ElementTree as ET

from host import results
from host.mathfacts import Practice
from host.saturn import Message


def check_deck(test, level, xml):
    test.assertEqual(xml.find("./MRT/RES").get("lid"), "1")
    qs = xml.findall("./MRT/RES/ITEMS/Q")
    test.assertEqual(len(qs), 20)
    test.assertLessEqual(len(ET.tostring(xml)) + 50, 3008)
    op = "+-x/"[(level - 1) // 2]
    values = range(8) if level % 2 else range(6, 13)
    seen = set()
    for i, q in enumerate(qs, 1):
        test.assertEqual((q.get("it"), q.get("i"), q.get("op")), ("3", str(i), op))
        a, b, answer = (int(q.get(k)) for k in ("op1", "op2", "ans"))
        test.assertIn(b, values)
        test.assertIn(answer if op in "-/" else a, values)
        test.assertGreaterEqual(answer, 0)
        if op == "/":
            test.assertGreater(b, 0)
            test.assertEqual(a, answer * b)
        else:
            test.assertEqual(answer, {"+": a + b, "-": a - b, "x": a * b}[op])
        seen.add(tuple(sorted((a, b))) if op in "+x" else (a, b))
        choices = [int(q.get(f"d{n}")) for n in (1, 2, 3)]
        test.assertEqual(len(set(choices)), 3)
        test.assertGreaterEqual(min(choices), 0)
        test.assertIn(q.get("ck"), ("1", "2", "3"))
        test.assertEqual(choices[int(q.get("ck")) - 1], answer)
    test.assertEqual(len(seen), 20)


class MathTest(unittest.TestCase):
    def setUp(self):
        tmp = TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.folder = Path(tmp.name)

    def test_options(self):
        for level in range(1, 9):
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
            self.assertEqual(profile.find("./MRT/RES").get("lid"), "1")
            xml = call('<SRQ aid="MF"><MRT op="gsd"><PRM uid="1" cid="1" sid="1" lid="1" w="P"/></MRT></SRQ>')
            check_deck(self, level, xml)

    @unittest.skipUnless(os.getenv("NEOLAB_TEST_PORT"), "Optional standalone C6 check")
    def test_firmware_decks(self):
        from host.board import open_board, request
        with open_board(os.environ["NEOLAB_TEST_PORT"]) as port:
            for level in range(1, 9):
                for _ in range(3):
                    check_deck(self, level, ET.fromstring(request(port, f"DECK {level}")))

    def test_cutoff(self):
        fields = [""] * 21
        fields[0], fields[-1] = "N", "T"
        fields[11] = fields[16] = "20"
        fields[9] = "_".join(["1"] * 20)
        fields[10] = "_".join(["5000"] * 20)
        self.assertEqual(results.score("$".join(fields)), ("completed", 18, 2, 20, 100))
        fields[10] = "_".join(["4500"] * 20)
        self.assertEqual(results.score("$".join(fields)), ("completed", 20, 0, 20, 90))
        fields[9] = "1_0"
        self.assertEqual(results.score("$".join(fields))[0], "incomplete")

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
