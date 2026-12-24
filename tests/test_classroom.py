from pathlib import Path
import sqlite3
from tempfile import TemporaryDirectory
import unittest
from xml.etree import ElementTree as ET

from host.saturn import Message
from host.services import Services
from host.responder import Poll


class ClassroomTest(unittest.TestCase):
    def setUp(self):
        tmp = TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.folder = Path(tmp.name)
        self.one = Services("01"*8, self.folder)
        self.two = Services("02"*8, self.folder)
        self.events = []

    def call(self, client, body, service=65, route="/rpss"):
        msg = Message(route, {"ri": "1"}, body)
        return Message.parse(client.handle(service, 1, msg, lambda **kw: self.events.append(kw)))

    def login(self, app="AR"):
        return self.call(self.two, f'<SRQ aid="RP"><OLM v="2" op="lg"><PRM u="test2" p1="1234">'
                         f'<APP aid="{app}" vl="2" vh="4"/></PRM></OLM></SRQ>'.encode())

    def reader(self, op, attrs="", client=None):
        params = "" if op == "hs" else f"<PRM {attrs}/>"
        return self.call(client or self.two,
                         f'<SRQ aid="AR"><ART v="2" op="{op}">{params}</ART></SRQ>'.encode())

    def test_reader_timeout_and_identity(self):
        for app in ("MF", "AR"):
            self.assertEqual(self.login(app).route, "200")
            hs = self.reader("hs")
            res = ET.fromstring(hs.body).find("ART/RES")
            self.assertEqual(res.get("natl"), "10")
            self.assertEqual(self.reader("scl", 'uid="2" csy="1"').route, "200")
            self.assertEqual(self.reader("scl", 'uid="1"').route, "401")
            self.assertEqual(self.reader("scl", 'uid="2"', self.one).route, "401")

    def test_shared_login_is_bound_to_one_device(self):
        login = b'<SRQ aid="RP"><OLM op="lg"><PRM u="test2" p1="1234"/></OLM></SRQ>'
        self.call(self.two, login)
        self.call(self.one, login.replace(b"test2", b"test1"))
        self.reader("hs")
        self.assertEqual(self.reader("scl", 'uid="2"').route, "200")
        math = b'<SRQ aid="MF"><MRT op="scl"><PRM uid="1"/></MRT></SRQ>'
        self.assertIn(b'sid="1"', self.call(self.one, math).body)
        self.assertEqual(self.call(self.two, math).route, "401")
        self.one.reset()
        self.assertEqual(self.reader("scl", 'uid="2"').route, "200")

    def test_keywords(self):
        body = b'<SRQ aid="KW"><KWH v="1" op="lg"><PRM u="test1" p1="1234"/></KWH></SRQ>'
        self.assertIn(b'uid="1"', self.call(self.one, body, 67, "/auth").body)
        self.assertIn(b'a="dsl"', self.call(self.one, body.replace(b"1234", b"5678"), 67, "/auth").body)
        self.assertIsNone(self.one.classroom.student)
        self.assertNotIn("5678", str(self.events))

    def test_votes(self):
        def poll(peer, answer=b""):
            return self.call(peer, answer, 64, "/act")
        self.assertIn(b"Blue", poll(self.one).body)
        b = br"{act\i 42{app\i 42}{r\i1\q1\ b}}"
        for _ in range(2):
            self.assertIn(b"Vote saved", poll(self.one, b).body)
        self.assertEqual(poll(self.two, b.replace(b"42", b"43")).route, "400")
        self.assertIn(b"Blue", poll(self.two).body)
        self.assertIn(b"Vote saved", poll(self.two, b.replace(b" b}", b" a}")).body)
        db = sqlite3.connect(self.folder / "classroom.sqlite")
        self.addCleanup(db.close)
        self.assertEqual(db.execute("SELECT choice FROM votes ORDER BY choice").fetchall(), [("A",), ("B",)])
        with self.assertRaises(ValueError):
            Poll(1, "{broken}")

    def test_reading(self):
        from host.classroom import report
        self.login()
        self.reader("hs")
        self.assertIn(b"The Red Door", self.reader("iq", 'qn="1" ln=""').body)
        self.assertIn(b'a="cfm"', self.reader("iq", 'qn="1" ln="1"').body)
        quiz = ET.fromstring(self.reader("fq", 'ssi="1"').body).find("ART/RES")
        self.assertEqual(len(quiz.findall("Q/QA")), 3)
        token = 'spid="' + quiz.get("spid") + '"'
        self.assertEqual(self.reader("sr", token + ' fq="1" ans="ABC"', self.one).route, "401")
        with self.assertRaises(ValueError):
            self.reader("sq", token)
        self.assertEqual(list(report(self.folder, "reading", {})), [])
        for index, letter in enumerate("ABC", 1):
            result = self.reader("sr", token + f' fq="{index}" ans="{letter}"')
            self.assertIn(f'fq="{index + 1}"'.encode(), result.body)
        for _ in range(2):
            score = self.reader("sq", token).body
            self.assertIn(b'pc="100"', score)
            self.assertIn(b'p="t"', score)
        rows = list(report(self.folder, "reading", {self.two.source: 2}))
        self.assertEqual(len(rows), 1)
        self.assertEqual((rows[0]["slot"], rows[0]["student"], rows[0]["correct"]), (2, "test2", 3))

    def test_typing(self):
        from host.classroom import report
        data = bytearray(826)
        data[96:101] = b"test1"
        data[147:154] = b"OMIT-ME"
        data[781:783] = bytes([1, 16])
        data[676:680] = bytes([48, 13, 0, 0])
        def send():
            msg = Message("/sendfile", {"ri": "17", "tk": "dummy"}, bytes(data))
            return Message.parse(self.one.handle(67, 17, msg, lambda **kw: self.events.append(kw)))
        for _ in range(2):
            self.assertEqual(send().route, "200")
        data[96:101] = b"other"
        self.assertEqual(send().route, "400")
        self.assertNotIn(b"OMIT-ME", (self.folder / "classroom.sqlite").read_bytes())
        self.assertNotIn("OMIT-ME", str(self.events))
        rows = list(report(self.folder, "typing", {self.one.source: 1}))
        self.assertEqual(len(rows), 1)
        self.assertEqual((rows[0]["slot"], rows[0]["lesson"], rows[0]["wpm"], rows[0]["errors"]),
                         (1, 17, 48, 13))

    def test_reading_below_target(self):
        self.login()
        self.reader("hs")
        quiz = ET.fromstring(self.reader("fq", 'ssi="1"').body).find("ART/RES")
        token = 'spid="' + quiz.get("spid") + '"'
        self.reader("sr", token + ' fq="1" ans="ADD"')
        res = ET.fromstring(self.reader("sq", token).body).find("ART/RES")
        self.assertEqual((res.get("nc"), res.get("pc"), res.get("p")), ("1", "33", "f"))
