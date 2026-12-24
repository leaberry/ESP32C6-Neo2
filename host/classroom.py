"""Local applet sessions. Only synthetic logins are accepted."""
from contextlib import closing
import sqlite3
from xml.etree import ElementTree as ET

from .reader import Quiz, QUESTIONS, questions


def report(folder, name, slots):
    queries = {
        "typing": """SELECT device,received,'test'||student AS student,lesson,practice,wpm,
                     errors,target,error_limit FROM typing ORDER BY student,lesson""",
        "votes": """SELECT device,received,poll,prompt,choice FROM votes
                    JOIN polls ON poll=polls.id ORDER BY received""",
        "reading": """SELECT device,received,'test'||student AS student,quiz,correct,total
                      FROM reading ORDER BY received""",
    }
    path = folder / "classroom.sqlite"
    if not path.exists():
        return
    with closing(sqlite3.connect(path.resolve().as_uri() + "?mode=ro", uri=True)) as db:
        db.row_factory = sqlite3.Row
        if not db.execute("SELECT 1 FROM sqlite_master WHERE type='table' AND name=?", (name,)).fetchone():
            return
        for row in db.execute(queries[name]):
            item = dict(row)
            item["slot"] = slots.get(item.pop("device"))
            yield item


def account(params):
    if params is not None and params.get("p1") == "1234":
        return {f"test{i}": str(i) for i in range(1, 4)}.get(params.get("u", "").lower())


def response(msg, app, attrs=None, children=(), allowed=True):
    root = ET.Element("SRP")
    node = ET.SubElement(ET.SubElement(root, app), "RES", a="alw" if allowed else "dsl")
    node.attrib.update(attrs or {})
    node.extend(children)
    return msg.response(ET.tostring(root, encoding="ascii", xml_declaration=False))


class Classroom:
    def __init__(self, folder, source):
        self.folder = folder
        self.source = source
        self.student = None
        self.app = None
        self.quiz = None

    def handle(self, msg, log, practice):
        if not msg.body.startswith(b"<SRQ ") or b"<!" in msg.body or len(msg.body) > 16384:
            return msg.response(code=400)
        try:
            root = ET.fromstring(msg.body)
        except ET.ParseError:
            return msg.response(code=400)
        if root.tag != "SRQ" or len(root) != 1:
            return msg.response(code=400)
        task = root[0]
        op = task.get("op")
        params = task.find("PRM")
        aid = root.get("aid")
        if (msg.route == "/auth") != (aid == "KW"):
            return msg.response(code=400)
        if aid == "MF":
            return practice.handle(msg, log, root)
        if (aid, task.tag) == ("AR", "ART") and op == "hs":
            if practice.student:
                self.student, self.app = practice.student, "AR"
                practice.student = practice.session = None
            log(reader="hs")
            # The applet converts natl minutes to quarter-second ticks. Zero expires immediately.
            return response(msg, "ART", dict(natl="10"))
        if op == "lg" and (aid, task.tag) in (("RP", "OLM"), ("KW", "KWH")):
            self.student = self.app = self.quiz = None
            practice.student = practice.session = None
            app = task.find("PRM/APP")
            if aid == "RP":
                # The installed Reader identifies itself only after the shared login.
                if app is None or app.get("aid") == "MF":
                    return practice.handle(msg, log, root)
                if app.get("aid") != "AR":
                    return msg.response(code=501)
            self.student = account(params)
            self.app = "KW" if aid == "KW" else "AR"
            log(login=self.app)
            tag = "KWH" if aid == "KW" else "RP"
            if not self.student:
                return response(msg, tag, allowed=False)
            data = dict(uid=self.student, f="Local", l=self.student)
            if aid == "KW":
                return response(msg, tag, dict(data, rpf="N"))
            return response(msg, tag, dict(data, ut="1", did="1", csy="1"),
                            [ET.Element("APP", aid="AR", v="2")])
        if (aid, task.tag) != ("AR", "ART") or params is None:
            return msg.response(code=501)
        if not self.student or self.app != "AR" or params.get("uid", self.student) != self.student:
            return msg.response(code=401)
        if op not in ("scl", "qt", "iq", "fq", "sr", "sq", "dq"):
            return msg.response(code=501)
        log(reader=op, attrs=sorted(params.keys()))
        if op == "scl":
            return response(msg, "ART", dict(ca="1", sid=self.student, c="1", qt="RP", uq="N", twi="I"),
                            [ET.Element("C", cid="1", sid=self.student, a="alw", d="Home", t="Local")])
        if op == "qt":
            return response(msg, "ART", dict(c="1", qt="RP", sid=self.student, twi="I"))
        if op == "iq":
            if params.get("qn") != "1":
                return msg.response(b'<SRP><ART><RES a="qnf"/></ART></SRP>')
            self.quiz = None
            title = dict(qn="1", ln="1", ti="The Red Door", au="NeoLab", qt="RP",
                         il="LG", bl="1", abl="1", abll="1", pp="1")
            if not params.get("ln"):
                return response(msg, "ART", dict(c="1"), [ET.Element("Q", title)])
            return response(msg, "ART", dict(title, a="cfm", twi="I", bv="1", ssi="1",
                                             mq="N", ma="N", vrp="N", st="N", mp="50", al="N"))
        if op == "fq":
            if params.get("ssi") != "1":
                return msg.response(code=400)
            if not self.quiz:
                self.quiz = Quiz()
            book = ET.Element("Q", nq=str(len(QUESTIONS)), fq="1")
            book.extend(questions())
            return response(msg, "ART", dict(spid=self.quiz.id, qt="RP", sro="N",
                                              mp="50", bv="1", ssi="1"), [book])
        if not self.quiz or params.get("spid") != self.quiz.id:
            return msg.response(code=401)
        if op == "dq":
            self.quiz = None
            return response(msg, "ART")
        if op == "sr":
            first, text = params.get("fq", ""), params.get("ans", "")
            self.quiz.answer(first, text)
            # Reader looks for fq immediately after an allowed submission.
            return response(msg, "ART", dict(fq=str(self.quiz.next_question())))
        if op == "sq":
            count = self.quiz.finish(self.folder, self.source, self.student)
            pct = round(count * 100 / len(QUESTIONS))
            log(reading="saved")
            earned = str(int(pct >= 50))
            return response(msg, "ART", dict(nc=str(count), pc=str(pct), pcp="50",
                                              p="t" if pct >= 50 else "f",
                                              pe=earned, tps="1", tpe=earned))
        return msg.response(code=501)
