"""Read only synthetic students and typing results from a KeyWords 4 record."""
from contextlib import closing
import sqlite3

from .results import now


def parse(data):
    if len(data) != 826:
        raise ValueError("Unrecognized KeyWords record")
    user = data[96:147].split(b"\0", 1)[0].strip().lower()
    student = {b"test1": "1", b"test2": "2", b"test3": "3"}.get(user)
    if not student:
        raise ValueError("Expected a test student")
    count = data[781]
    if count == 32:
        count = 0
    if count > 22:
        raise ValueError("Invalid lesson count")
    rows = []
    for i in data[782:782 + count]:
        if i == 32:
            i = 0
        if i > 21:
            raise ValueError("Unknown lesson number")
        if i == 21:
            continue
        offset = 255 + 25*i
        done = "".join("1" if x == 1 else "0" for x in data[offset+2:offset+8])
        wpm, errors, target, limit = data[offset+21:offset+25]
        rows.append((i+1, done, wpm, errors, target, limit))
    return student, rows


def save(folder, device, msg, log):
    if "tk" not in msg.headers:
        return msg.response(code=400)
    try:
        student, rows = parse(msg.body)
    except ValueError as error:
        log(typing=str(error))
        return msg.response(code=400)
    folder.mkdir(parents=True, exist_ok=True)
    with closing(sqlite3.connect(folder / "classroom.sqlite")) as db, db:
        db.execute("""CREATE TABLE IF NOT EXISTS typing(
            device TEXT, student TEXT, received TEXT, lesson INTEGER, practice TEXT,
            wpm INTEGER, errors INTEGER, target INTEGER, error_limit INTEGER,
            PRIMARY KEY(device,student,lesson))""")
        stamp = now()
        db.executemany("""INSERT OR REPLACE INTO typing VALUES(?,?,?,?,?,?,?,?,?)""",
                       [(device, student, stamp, *row) for row in rows])
    log(typing="received", lessons=len(rows))
    return msg.response(b'<SRP aid="kw"><KWH v="2" op="synch"><RES a="alw"/></KWH></SRP>')
