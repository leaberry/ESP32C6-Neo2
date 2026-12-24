"""Private storage for local MathFacts assignments and device submissions."""
from contextlib import contextmanager
from datetime import datetime, timezone
import secrets
import sqlite3


def now():
    return datetime.now(timezone.utc).isoformat()


@contextmanager
def connect(folder):
    folder.mkdir(parents=True, exist_ok=True)
    db = sqlite3.connect(folder / "math.sqlite")
    db.row_factory = sqlite3.Row
    try:
        db.execute("PRAGMA synchronous=FULL")
        db.execute("PRAGMA foreign_keys=ON")
        version = db.execute("PRAGMA user_version").fetchone()[0]
        if version > 2:
            raise ValueError("math database requires newer host")
        with db:
            db.execute("""CREATE TABLE IF NOT EXISTS students(
                id TEXT PRIMARY KEY, level INTEGER NOT NULL DEFAULT 1,
                work TEXT NOT NULL DEFAULT 'P')""")
            db.executemany("INSERT OR IGNORE INTO students(id) VALUES(?)", [(str(i),) for i in range(1,4)])
            db.execute("""CREATE TABLE IF NOT EXISTS sessions(
                id TEXT PRIMARY KEY, student TEXT NOT NULL REFERENCES students(id),
                device TEXT NOT NULL, started TEXT NOT NULL, level INTEGER NOT NULL,
                work TEXT NOT NULL)""")
            db.execute("""CREATE TABLE IF NOT EXISTS submissions(
                session TEXT PRIMARY KEY REFERENCES sessions(id), received TEXT NOT NULL,
                payload TEXT NOT NULL, status TEXT NOT NULL, correct INTEGER,
                incorrect INTEGER, total INTEGER, elapsed REAL)""")
            db.execute("""CREATE TABLE IF NOT EXISTS starts(
                session TEXT PRIMARY KEY REFERENCES sessions(id), received TEXT NOT NULL,
                payload TEXT NOT NULL)""")
            if version == 1:
                db.execute("""INSERT INTO starts SELECT session,received,payload FROM submissions
                              WHERE payload LIKE 'Y$%'""")
                db.execute("DELETE FROM submissions WHERE payload LIKE 'Y$%'")
            db.execute("PRAGMA user_version=2")
            yield db
    finally:
        db.close()


def begin(folder, student, device):
    token = secrets.token_hex(8)
    with connect(folder) as db:
        level, work = db.execute("SELECT level, work FROM students WHERE id=?", (student,)).fetchone()
        db.execute("INSERT INTO sessions VALUES(?,?,?,?,?,?)", (token, student, device, now(), level, work))
    return token, level, work


def score(payload):
    parts = payload.split("$")
    if len(parts) != 21 or parts[0] != "N" or parts[-1] not in ("P", "T"):
        raise ValueError("unknown result layout")
    flags = parts[9].split("_")
    times = parts[10].split("_")
    if (parts[16] != "4" or parts[11] != "4" or len(flags) != 4 or len(times) != 4
            or any(flag not in ("0", "1") for flag in flags)
            or any(not t.isdecimal() or len(t) > 7 for t in times)):
        return "incomplete", None, None, None, None
    return "completed", flags.count("1"), flags.count("0"), len(flags), sum(map(int, times)) / 1000


def index_result(db, token, payload):
    fields = score(payload)
    db.execute("""UPDATE submissions SET status=?, correct=?, incorrect=?, total=?, elapsed=?
                  WHERE session=?""", (*fields, token))
    return fields[0]


def save(folder, device, payload):
    p = payload.split("$")
    if (len(p), p[0]) not in ((20, "Y"), (21, "N")):
        raise ValueError("unexpected submission format")
    if p[0] == "N":
        p.pop(1)  # The second message echoes wh before the timestamp.
    with connect(folder) as db:
        row = db.execute("SELECT * FROM sessions WHERE id=? AND device=?", (p[2], device)).fetchone()
        if not row or p[3:7] != [row["student"], "1", row["student"], str(row["level"])]:
            raise ValueError("unknown session or student")
        if p[0] == "Y":
            db.execute("INSERT OR IGNORE INTO starts VALUES(?,?,?)", (p[2], now(), payload))
            return "started"
        if not db.execute("SELECT 1 FROM starts WHERE session=?", (p[2],)).fetchone():
            raise ValueError("missing start")
        db.execute("""INSERT OR IGNORE INTO submissions(session, received, payload, status)
                   VALUES(?,?,?,?)""", (p[2], now(), payload, "unverified"))
        stored, status = db.execute("SELECT payload,status FROM submissions WHERE session=?", (p[2],)).fetchone()
        if stored != payload:
            raise ValueError("conflicting submission")
        if status == "unverified":
            status = index_result(db, p[2], payload)
    return status


def results(folder, student):
    with connect(folder) as db:
        for token, payload in db.execute("SELECT session,payload FROM submissions WHERE status='unverified'"):
            index_result(db, token, payload)
        return [dict(r) for r in db.execute("""
            SELECT 'test'||s.student AS student, s.level, substr(r.payload,-1) AS work, r.received, r.status,
                   r.correct, r.incorrect, r.total, r.elapsed
            FROM sessions s JOIN submissions r ON s.id=r.session
            WHERE s.student=? ORDER BY r.received""", (student,))]
