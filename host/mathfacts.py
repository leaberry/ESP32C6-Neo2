"""Experimental local RP adapter for synthetic accounts only."""
import secrets
from xml.etree import ElementTree as ET


class Practice:
    def __init__(self):
        self.student = None
        self.session = None

    def handle(self, msg, log):
        body = msg.body
        if not body.startswith(b"<SRQ ") or b"<!" in body or len(body) > 16384:
            log(rp="unexpected envelope")
            return msg.response(code=400)
        try:
            root = ET.fromstring(body)
        except ET.ParseError:
            log(rp="invalid XML")
            return msg.response(code=400)
        if root.tag != "SRQ" or len(root) != 1:
            return msg.response(code=400)
        task = root[0]
        op = task.get("op")
        params = task.find("PRM")
        if params is None or op not in {"lg", "scl", "lk", "ptd", "pml", "gsd", "ssd", "gpll", "grtw", "st", "tr", "gdp"}:
            log(rp="unsupported operation")
            return msg.response(code=501)
        log(rp=op, attrs=sorted(params.keys()), version=task.get("v", "")[:2])
        if root.get("aid") == "RP" and task.tag == "OLM" and op == "lg":
            self.student = None
            self.session = None
            student = {"test1": "1", "test2": "2", "test3": "3"}.get(params.get("u", "").lower())
            trial = params.get("p1") == "1234"
            log(rp="local login", known=bool(student), test_pin=trial)
            if not student or not trial:
                return msg.response(b'<SRP><RP><RES a="dsl"><MSG>Use a local test account</MSG></RES></RP></SRP>')
            self.student = student
            xml = (f'<SRP><RP><RES a="alw" uid="{student}" did="1" csy="1" ut="1" '
                   f'f="Test" l="{student}"><APP aid="MF" v="5"/></RES></RP></SRP>')
            return msg.response(xml.encode())
        if self.session and task.tag == "MRT" and root.get("aid") == "MF" and op == "ssd":
            parts = params.get("sd", "").split("$")
            if len(parts) == 21 and parts[2:7] == [self.session, self.student, "1", self.student, "1"]:
                log(submission=parts[:1] + parts[7:])
            else:
                log(unexpected_submission=len(parts))
            return msg.response(code=501)
        if not self.student or params.get("uid") != self.student:
            return msg.response(code=401)
        if task.tag == "MRT" and root.get("aid") == "MF" and op == "lk":
            cmd = params.get("cmd")
            if cmd not in ("l", "u"):
                return msg.response(code=400)
            log(lock=cmd)
            if cmd == "u":
                self.session = None
            return msg.response(b'<SRP><MRT><RES a="alw"/></MRT></SRP>')
        if task.tag == "MRT" and root.get("aid") == "MF" and op == "scl":
            xml = (f'<SRP><MRT><RES a="alw" ca="1"><C cid="1" sid="{self.student}" '
                   f'd="Home" t="Home"/></RES></MRT></SRP>')
            return msg.response(xml.encode())
        if task.tag != "MRT" or root.get("aid") != "MF" or params.get("sid") != self.student or params.get("cid") != "1":
            return msg.response(code=401)
        if op in ("pml", "gpll"):
            return msg.response(b'<SRP><MRT><RES a="alw" lvl=""/></MRT></SRP>')
        if op == "ptd":
            self.session = secrets.token_hex(6)
            xml = (f'<SRP><MRT><RES a="alw" sess="{self.session}" ftu="N" sw="1" dop="N" '
                   'try="1" cg="1" lid="1" lc="1" ld="Addition" ls="1" w="P" nc="0" '
                   'ng="4" sec="90" sg="90" mas="N" pp="N" mpp="N" pf="1" ai="1" '
                   'sto="300" ito="60" top="1" k1="1" k2="2" k3="3" tg="1" '
                   'tg1="90" tg2="80" tg3="70" tg4="60" tg5="50"/></MRT></SRP>')
            return msg.response(xml.encode())
        if op == "gsd" and self.session and params.get("lid") == "1":
            log(work=params.get("w", "")[:1])
            questions = [(1, 2), (2, 3), (3, 4), (5, 3)]
            xml = '<SRP><MRT><RES a="alw" lid="1" ti="4"><ITEMS ti="4">'
            for i, (a, b) in enumerate(questions, 1):
                ans = a + b
                xml += (f'<Q i="{i}" op1="{a}" op="+" op2="{b}" ans="{ans}" '
                        f'ck="{i}" d1="{ans-1}" d2="{ans+1}" d3="{ans+2}" con="0" if="1" it="1"/>')
            return msg.response((xml + '</ITEMS></RES></MRT></SRP>').encode())
        log(unsupported=op)
        return msg.response(code=501)
