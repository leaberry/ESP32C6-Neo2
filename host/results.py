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
        if version > 3:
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
            if version < 3:
                db.execute("ALTER TABLE students ADD COLUMN goal INTEGER NOT NULL DEFAULT 90")
            db.execute("PRAGMA user_version=3")
            yield db
    finally:
        db.close()


def begin(folder, student, device):
    token = secrets.token_hex(8)
    with connect(folder) as db:
        level, = db.execute("SELECT level FROM students WHERE id=?", (student,)).fetchone()
        db.execute("INSERT INTO sessions VALUES(?,?,?,?,?,?)", (token, student, device, now(), level, ""))
    return token, level, 90


def score(payload):
    parts = payload.split("$")
    if len(parts) != 21 or parts[0] != "N" or parts[-1] not in ("P", "T"):
        raise ValueError("unknown result layout")
    flags = parts[9].split("_")
    times = parts[10].split("_")
    if (parts[16] not in ("4", "20") or parts[11] != str(len(flags))
            or not 1 <= len(flags) <= int(parts[16]) or len(times) != len(flags)
            or any(flag not in ("0", "1") for flag in flags)
            or any(not t.isdecimal() or len(t) > 7 for t in times)):
        return "incomplete", None, None, None, None
    elapsed = correct = 0
    total = int(parts[16])
    for flag, duration in zip(flags, times):
        elapsed += int(duration)
        if flag == "1" and (total == 4 or elapsed <= 90000):
            correct += 1
    return "completed", correct, total - correct, total, elapsed / 1000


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
            if p[-1] not in ("P", "T"):
                raise ValueError("unknown work type")
            db.execute("INSERT OR IGNORE INTO starts VALUES(?,?,?)", (p[2], now(), payload))
            original, = db.execute("SELECT payload FROM starts WHERE session=?", (p[2],)).fetchone()
            if original != payload:
                raise ValueError("conflicting start")
            db.execute("UPDATE sessions SET work=? WHERE id=?", (p[-1], p[2]))
            return "started"
        start = db.execute("SELECT payload FROM starts WHERE session=?", (p[2],)).fetchone()
        if not start or start[0].split("$")[-1] != p[-1]:
            raise ValueError("missing matching start")
        db.execute("""INSERT OR IGNORE INTO submissions(session, received, payload, status)
                   VALUES(?,?,?,?)""", (p[2], now(), payload, "unverified"))
        stored, status = db.execute("SELECT payload,status FROM submissions WHERE session=?", (p[2],)).fetchone()
        if stored != payload:
            raise ValueError("conflicting submission")
        if status == "unverified":
            status = index_result(db, p[2], payload)
    return status


def results(folder, student, details=False):
    with connect(folder) as db:
        for token, payload in db.execute("SELECT session,payload FROM submissions WHERE status='unverified'"):
            index_result(db, token, payload)
        rows = []
        for record in db.execute("""
            SELECT 'test'||s.student AS student, s.level, substr(r.payload,-1) AS work, r.received, r.status,
                   r.correct, r.incorrect, r.total, r.elapsed, r.payload
            FROM sessions s JOIN submissions r ON s.id=r.session
            WHERE s.student=? ORDER BY r.received""", (student,)):
            row = dict(record)
            fields = row.pop("payload").split("$")
            row["goal"] = int(fields[17]) if fields[17].isdecimal() and len(fields[17]) <= 4 else None
            if details and row["status"] == "completed":
                answers = fields[15].split("_")
                row["items"] = []
                elapsed = 0
                for i, (flag, ms) in enumerate(zip(fields[9].split("_"), fields[10].split("_"))):
                    elapsed += int(ms)
                    timely = row["total"] == 4 or elapsed <= 90000
                    row["items"].append(dict(number=i+1, correct=flag == "1" and timely,
                                             milliseconds=int(ms),
                                             answer=answers[i] if len(answers) == row["total"] else None))
            rows.append(row)
        return rows
