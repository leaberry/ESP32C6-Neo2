"""A short reading quiz based on examples/Story.txt."""
import secrets
import sqlite3
from contextlib import closing
from xml.etree import ElementTree as ET

from .results import now

QUESTIONS = (
    ("What color was the door?", ("Red", "Blue", "Green", "White"), "A"),
    ("Where was the door?", ("In a shop", "In a garden", "In a school", "In a cave"), "B"),
    ("When did it appear?", ("At noon", "After lunch", "Overnight", "At sunrise"), "C"),
)


def questions():
    for index, (prompt, options, _) in enumerate(QUESTIONS, 1):
        qa = ET.Element("QA", n=str(index))
        ET.SubElement(qa, "q").text = prompt
        for label, text in zip("ABCD", options, strict=True):
            ET.SubElement(qa, "a", l=label).text = text
        yield qa


class Quiz:
    def __init__(self):
        self.id = str(secrets.randbelow(90000000) + 10000000)
        self.answers = {}

    def answer(self, first, text):
        if not first.isascii() or not first.isdigit() or len(first) > 3 or not text:
            raise ValueError("Expected a question number and answers")
        offset = int(first) - 1
        if offset < 0 or offset + len(text) > len(QUESTIONS) or set(text) - set("ABCD"):
            raise ValueError("Unknown answer format")
        self.answers.update(enumerate(text, offset))

    def next_question(self):
        return next((i + 1 for i in range(len(QUESTIONS)) if i not in self.answers), len(QUESTIONS) + 1)

    def finish(self, folder, device, student):
        if len(self.answers) != len(QUESTIONS):
            raise ValueError("Incomplete quiz")
        answers = "".join(self.answers[i] for i in range(len(QUESTIONS)))
        correct = sum(self.answers[i] == q[2] for i, q in enumerate(QUESTIONS))
        folder.mkdir(parents=True, exist_ok=True)
        with closing(sqlite3.connect(folder / "classroom.sqlite")) as db, db:
            db.execute("""CREATE TABLE IF NOT EXISTS reading(
                session TEXT PRIMARY KEY, device TEXT, student TEXT, received TEXT,
                quiz TEXT, answers TEXT, correct INTEGER, total INTEGER)""")
            db.execute("INSERT OR IGNORE INTO reading VALUES(?,?,?,?,?,?,?,?)",
                       (self.id, device, student, now(), "red-door-1", answers, correct, len(QUESTIONS)))
            row = db.execute("SELECT device,student,answers FROM reading WHERE session=?",
                             (self.id,)).fetchone()
            if row != (device, student, answers):
                raise ValueError("Conflicting submission")
        return correct
