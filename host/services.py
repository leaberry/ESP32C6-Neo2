"""Local services for one enrolled NEO."""
from pathlib import Path
import re
import secrets

from .inbox import Inbox
from .saturn import MAX_TEXT
from .mathfacts import Practice
from .classroom import Classroom
from .roster import device_id
from .responder import Poll
from . import keywords


def choices(title, items):
    start = br"{act\i 42{app\i 42}{t\ " + title + br"}{r\i 42{q \t ls"
    entries = [br"{it\i " + str(i).encode() + br"{nm\ " + name + b"}}"
               for i, name in items]
    return start + b"".join(entries) + b"}}}"


def prepare_download(path):
    text = path.read_text(encoding="ascii").replace("\n", "\r")
    if not 1 <= len(text) <= MAX_TEXT or any(c != "\r" and not c.isprintable() for c in text):
        raise ValueError("Offer 1 to 102,400 printable ASCII characters and line breaks")
    for char in "\\{}":
        text = text.replace(char, "\\" + char)
    return br"{nf{bd\ " + text.encode() + b"}}"


def prepare_menu(paths):
    if not 1 <= len(paths) <= 8:
        raise ValueError("Choose one to eight files")
    menu = {}
    seen = set()
    for index, path in enumerate(paths, 1):
        title = re.sub(r"[^A-Za-z0-9_. -]", "_", path.stem)[:16].strip()
        if not title or title.lower() in seen:
            raise ValueError("Use different names within the first 16 characters")
        seen.add(title.lower())
        menu[str(index)] = (title.encode("ascii"), prepare_download(path))
    return menu


class Services:
    def __init__(self, peer, folder=Path("local"), download=None, poll=Poll()):
        self.source = device_id(peer)
        self.poll = poll
        self.folder = folder
        self.download = download
        self.reset()

    def reset(self):
        self.session = secrets.token_hex(12)
        self.app = None
        self.practice = Practice(self.folder, self.source)
        self.classroom = Classroom(self.folder, self.source)

    def handle(self, service, transfer, msg, log):
        if service == 65 and msg.route == "/rpss":
            return self.classroom.handle(msg, log, self.practice)
        if service == 67 and msg.route == "/auth":
            return self.classroom.handle(msg, log, self.practice)
        if service == 67 and msg.route == "/sendfile":
            return keywords.save(self.folder, self.source, msg, log)
        if service == 1 and msg.route == "/asdev" and msg.body.startswith(b"{di"):
            self.reset()
            return msg.response()
        if service == 1 and msg.route == "/setua" and msg.body.startswith(b"{ua"):
            self.app = next((app for label, app in ((b"Wireless File Transfer", "files"),
                              (b"Responder", "responder"), (b"KeyWords", "keywords"))
                             if label in msg.body), "other")
            log(app=self.app)
            return msg.response()
        if service == 70 and self.app == "files" and msg.route == "/receivefile":
            if not self.download:
                return msg.response(code=404)
            if not msg.body and "hs" not in msg.headers:
                items = [(index, entry[0]) for index, entry in self.download.items()]
                return msg.response(choices(b"Open From", items), 300)
            selected = msg.headers.get("hs")
            if selected in self.download and not msg.body:
                log(selection=int(selected))
                return msg.response(self.download[selected][1], 1200)
            return msg.response(code=400)
        if service == 70 and msg.route == "/sendfile" and (self.app == "files" or msg.body):
            if not msg.body and "hs" not in msg.headers:
                return msg.response(choices(b"Send To", [(1, b"Inbox")]), 300)
            response = msg.response()
            db = Inbox(self.folder / "inbox.sqlite")
            try:
                if not msg.body:
                    if msg.headers["hs"] != "1":
                        return msg.response(code=400)
                    db.offer(self.source, f"{self.session}-{transfer}-{msg.headers['ri']}")
                    return msg.response(br"{nf\i 1{nm\ File}}", 307)
                doc = db.receive(self.source, transfer, int(msg.headers["ri"]), msg.body)
                log(document=doc)
            finally:
                db.db.close()
            return response
        if service == 64 and msg.route == "/act":
            return self.poll.handle(self.folder, self.source, msg, log)
        log(unsupported=msg.route, tags=[t.decode() for t in re.findall(rb"\{([a-z]{1,10})", msg.body)[:10]])
        return msg.response(code=501)
