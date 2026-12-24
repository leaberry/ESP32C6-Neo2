"""One A/B poll per activity number. Each NEO gets one vote."""
from contextlib import closing
from dataclasses import dataclass
import re
import sqlite3

from .results import now

ANSWER = re.compile(
    rb"\{act\\i *(\d{1,4})\{app\\i *42\}\{r\\i *1\\q *1\\ ([ab])\}\}"
)


@dataclass(frozen=True)
class Poll:
    number: int = 42
    prompt: str = "A Blue, B Green"

    def __post_init__(self):
        if not 1 <= self.number <= 9999 or not re.fullmatch(r"[ -~]{1,60}", self.prompt):
            raise ValueError("Use a poll number 1 to 9999 and 1 to 60 printable ASCII characters")
        if any(c in self.prompt for c in "\\{}"):
            raise ValueError("Poll prompts cannot contain braces or backslashes")

    def display(self, saved=False):
        text = b"Vote saved" if saved else self.prompt.encode()
        kind = b"nr" if saved else b"b"
        return (br"{act\i " + str(self.number).encode() + br"{app\i 42}{t\ Poll}{r\i 1{p\ " +
                text + br"}{q\i 1\n 1\t " + kind + b"}}}")

    def handle(self, folder, device, msg, log):
        match = ANSWER.fullmatch(msg.body)
        if msg.body and (not match or int(match[1]) != self.number):
            log(responder="unknown answer")
            return msg.response(code=400)
        folder.mkdir(exist_ok=True, parents=True)
        with closing(sqlite3.connect(folder / "classroom.sqlite")) as db, db:
            db.execute("""CREATE TABLE IF NOT EXISTS polls(
                id INTEGER PRIMARY KEY, prompt TEXT NOT NULL)""")
            db.execute("""CREATE TABLE IF NOT EXISTS votes(
                poll INTEGER, device TEXT, choice TEXT, received TEXT,
                PRIMARY KEY(poll,device))""")
            db.execute("INSERT OR IGNORE INTO polls VALUES(?,?)", (self.number, self.prompt))
            if db.execute("SELECT prompt FROM polls WHERE id=?", (self.number,)).fetchone()[0] != self.prompt:
                raise ValueError("Use a new poll number when changing the question")
            if match:
                db.execute("INSERT OR IGNORE INTO votes VALUES(?,?,?,?)",
                           (self.number, device, match[2].decode().upper(), now()))
            saved = db.execute("SELECT choice FROM votes WHERE poll=? AND device=?",
                               (self.number, device)).fetchone()
        if match:
            log(responder="recorded")
        return msg.response(self.display(bool(saved)))
