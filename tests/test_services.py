from pathlib import Path
from tempfile import TemporaryDirectory
import unittest

from host.inbox import Inbox
from host.saturn import Message
from host.services import Services, prepare_download, prepare_menu


class ServiceTest(unittest.TestCase):
    def setUp(self):
        tmp = TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name)
        self.server = Services("0102030405060708", self.root)
        self.events = []

    def call(self, service, route, body=b"", transfer=1, **headers):
        msg = Message(route, {"ri": str(transfer), **headers}, body)
        data = self.server.handle(service, transfer, msg, lambda **item: self.events.append(item))
        return Message.parse(data)

    def files(self):
        self.assertEqual(self.call(1, "/asdev", b"{di}").route, "200")
        self.assertEqual(self.call(1, "/setua", b"{ua\\ Wireless File Transfer}").route, "200")

    def test_upload(self):
        self.files()
        dest = self.call(70, "/sendfile")
        self.assertEqual(dest.route, "300")
        self.assertIn(b"Inbox", dest.body)
        offer = self.call(70, "/sendfile", hs="1")
        self.assertEqual(offer.route, "307")
        data = offer.body[:-1] + br"{bd\ NEO TEST 1}}"
        for transfer in (3, 3, 4):
            self.assertEqual(self.call(70, "/sendfile", data, transfer).route, "200")
        self.server = Services("0102030405060708", self.root)
        self.assertEqual(self.call(70, "/sendfile", data, 5).route, "200")
        self.files()
        self.call(70, "/sendfile", transfer=6, hs="1")
        self.assertEqual(self.call(70, "/sendfile", data, 7).route, "200")
        db = Inbox(self.root / "inbox.sqlite")
        self.addCleanup(db.db.close)
        self.assertEqual([d["bytes"] for d in db.list()], [10, 10])

    def test_download_requires_explicit_offer(self):
        self.files()
        self.assertEqual(self.call(70, "/receivefile").route, "404")
        path = self.root / "test.txt"
        path.write_bytes(b"abc\r\n{test}")
        other = self.root / "Other.txt"
        other.write_bytes(b"Second choice")
        self.server.download = prepare_menu([path, other])
        menu = self.call(70, "/receivefile")
        self.assertEqual(menu.route, "300")
        self.assertIn(b"Other", menu.body)
        self.assertIn(b"Second choice", self.call(70, "/receivefile", hs="2").body)
        self.assertEqual(self.call(70, "/receivefile", hs="3").route, "400")
        with self.assertRaises(ValueError):
            prepare_menu([path, path])
        body = self.call(70, "/receivefile", hs="1").body
        self.assertEqual(body, b"{nf{bd\\ abc\r\\{test\\}}}")
        path.write_bytes(b"{" * 102400)
        self.assertEqual(len(prepare_download(path)), 204810)
        path.write_bytes(b"x" * 102401)
        with self.assertRaises(ValueError):
            prepare_download(path)

    def login(self, pin="1234", user="test1"):
        body = f'<SRQ aid="RP"><OLM op="lg"><PRM u="{user}" p1="{pin}"/></OLM></SRQ>'
        return self.call(65, "/rpss", body.encode()).body

    def math(self, op, attrs):
        body = f'<SRQ aid="MF"><MRT op="{op}"><PRM {attrs}/></MRT></SRQ>'
        return self.call(65, "/rpss", body.encode())

    def test_identity(self):
        self.assertIn(b'ut="1"', self.login())
        self.assertEqual(self.math("scl", 'uid="2"').route, "401")
        self.assertIn(b'ca="1"', self.math("scl", 'uid="1"').body)
        self.assertIn(b'dsl', self.login("private"))
        self.assertNotIn("private", repr(self.events))
        self.assertEqual(self.math("scl", 'uid="1"').route, "401")
        self.assertEqual(self.call(65, "/rpss", b'<!DOCTYPE foo>').route, "400")

    def test_followup(self):
        self.login()
        self.assertEqual(self.math("grtw", 'uid="1" cid="1" sid="2"').route, "401")
        self.assertIn(b'lvl=""', self.math("grtw", 'uid="1" cid="1" sid="1"').body)
        self.assertIn(b'dop="N"', self.math("gdp", 'uid="1" cid="1" sid="1" lid="8"').body)
        self.assertIn(b'a="alw"', self.math("st", 'uid="1" cid="1" sid="1" top="P_8"').body)
        self.assertEqual(self.math("lk", 'uid="1" cmd="u"').route, "200")
        self.assertEqual(self.math("grtw", 'uid="1" cid="1" sid="1"').route, "401")
