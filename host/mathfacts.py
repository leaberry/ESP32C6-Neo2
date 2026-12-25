"""Experimental local RP adapter for synthetic accounts only."""
from xml.etree import ElementTree as ET
from random import SystemRandom
from . import results
from .classroom import account


def deck(level):
    random = SystemRandom()
    kind = (level - 1) // 2
    values = range(8) if level % 2 else range(6, 13)
    pairs = [(x, y) for x in values for y in values
             if (kind % 2 or x <= y) and (kind != 3 or y)]
    items = []
    for i, (a, b) in enumerate(random.sample(pairs, 20), 1):
        if kind % 2 == 0 and random.randrange(2):
            a, b = b, a
        result = a + b if kind < 2 else a * b
        if kind % 2:
            a, result = result, a
        low = max(0, result - random.randrange(3))
        choices = list(range(low, low + 3))
        random.shuffle(choices)
        key = choices.index(result) + 1
        items.append(f'<Q i="{i}" op1="{a}" op="{"+-x/"[kind]}" op2="{b}" ans="{result}" '
                     f'ck="{key}" d1="{choices[0]}" d2="{choices[1]}" d3="{choices[2]}" '
                     'con="0" if="1" it="3"/>')
    return (f'<SRP><MRT><RES a="alw" lid="{level}" ti="20"><ITEMS ti="20">' +
            ''.join(items) + '</ITEMS></RES></MRT></SRP>').encode()


class Practice:
    def __init__(self, folder, device):
        self.folder = folder
        self.device = device
        self.student = None
        self.session = None

    def handle(self, msg, log, root=None):
        body = msg.body
        if not body.startswith(b"<SRQ ") or b"<!" in body or len(body) > 16384:
            log(rp="unexpected envelope")
            return msg.response(code=400)
        try:
            if root is None:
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
            student = account(params)
            if not student:
                return msg.response(b'<SRP><RP><RES a="dsl"><MSG>Use a local test account</MSG></RES></RP></SRP>')
            self.student = student
            xml = (f'<SRP><RP><RES a="alw" uid="{student}" did="1" csy="1" ut="1" '
                   f'f="Local" l="{student}"><APP aid="MF" v="5"/></RES></RP></SRP>')
            return msg.response(xml.encode())
        if task.tag == "MRT" and root.get("aid") == "MF" and op == "ssd":
            payload = params.get("sd", "")
            reply = msg.response(b'<SRP><MRT><RES a="alw" wh="Saved locally"/></MRT></SRP>')
            try:
                status = results.save(self.folder, self.device, payload)
            except ValueError:
                log(unexpected_submission=[len(p) for p in payload.split("$")][:24])
                return msg.response(code=400)
            log(submission=status)
            return reply
        if task.tag != "MRT" or root.get("aid") != "MF":
            return msg.response(code=501)
        if op == "lk" and params.get("cmd") == "u" and not self.student:
            # The device may release an expired lock after the host restarts.
            return msg.response(b'<SRP><MRT><RES a="alw"/></MRT></SRP>')
        if not self.student or params.get("uid") != self.student:
            return msg.response(code=401)
        if op == "lk":
            cmd = params.get("cmd")
            if cmd not in ("l", "u"):
                return msg.response(code=400)
            log(lock=cmd)
            if cmd == "u":
                self.session = None
                self.student = None
            return msg.response(b'<SRP><MRT><RES a="alw"/></MRT></SRP>')
        if op == "scl":
            xml = (f'<SRP><MRT><RES a="alw" ca="1"><C cid="1" sid="{self.student}" '
                   f'd="Home" t="Home"/></RES></MRT></SRP>')
            return msg.response(xml.encode())
        if params.get("sid") != self.student or params.get("cid") != "1":
            return msg.response(code=401)
        if op in ("pml", "gpll", "grtw"):
            # A parent assigns one level. The NEO has no queued level to open.
            return msg.response(b'<SRP><MRT><RES a="alw" lvl=""/></MRT></SRP>')
        if op == "gdp":
            return msg.response(b'<SRP><MRT><RES a="alw" dop="N"/></MRT></SRP>')
        if op == "st":
            return msg.response(b'<SRP><MRT op="st"><RES a="alw"/></MRT></SRP>')
        if op == "ptd":
            self.session, self.level, goal = results.begin(self.folder, self.student, self.device)
            name = ("Addition", "Subtraction", "Multiplication", "Division")[(self.level - 1) // 2]
            xml = (f'<SRP><MRT><RES a="alw" sess="{self.session}" ftu="N" sw="1" dop="N" '
                   f'try="1" cg="{goal}" lid="{self.level}" lc="{self.level}" ld="{name}" ls="1" w="P" nc="0" '
                   'ng="20" sec="90" sg="90" mas="N" pp="N" mpp="N" pf="1" ai="1" '
                   'sto="90" ito="60" top="0" k1="1" k2="2" k3="3" tg="1" '
                   'tg1="90" tg2="80" tg3="70" tg4="60" tg5="50"/></MRT></SRP>')
            return msg.response(xml.encode())
        if op == "gsd" and self.session and params.get("lid") == str(self.level):
            log(work=params.get("w", "")[:1])
            return msg.response(deck(self.level))
        log(unsupported=op)
        return msg.response(code=501)
