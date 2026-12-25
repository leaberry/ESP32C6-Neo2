"""Durable document inbox. A committed row owns the original bytes."""
from datetime import datetime, timezone
import hashlib
from pathlib import Path
import re
import secrets
import sqlite3
from .saturn import MAX_TEXT


def alpha_text(data):
    path = Path(__file__).resolve().parents[1] / "references/neotools/neotools/character_map/en-us.txt"
    table = path.read_text(encoding="utf-8").splitlines()
    if len(table) != 256:
        raise ValueError("invalid NeoTools en-us map")
    text = []
    i = 0
    controls = {9: "\t", 10: "\n", 13: "\n", 0x81: " ", 0xa1: " ", 0x8d: "\t",
                0xa3: "\t", 0xad: "-", 0xa4: "", 0xa7: "", 0x8f: ""}
    while i < len(data):
        code = data[i]
        i += 1
        if code == 0xb0:
            if i == len(data):
                raise ValueError("truncated AlphaWord escape")
            text.append(table[data[i]])
            i += 1
            if data[i:i + 1] == b"\xb0":
                i += 1
        else:
            text.append(controls.get(code, table[code]))
    return "".join(text)


def unescape(text):
    out = bytearray()
    it = iter(text)
    for byte in it:
        if byte == 92:
            byte = next(it, None)
            if byte not in (92, 123, 125):
                raise ValueError("unknown SDML escape")
        elif byte in (123, 125):
            raise ValueError("unexpected SDML delimiter")
        out.append(byte)
    return bytes(out)


def unpack(body):
    if not body.startswith(b"{nf") or not body.endswith(b"}}"):
        raise ValueError("unknown document envelope")
    metadata, sep, content = body[:-2].partition(b"{bd\\ ")
    if not sep:
        raise ValueError("missing document text")
    match = re.search(rb"\{nm\\ ((?:\\[{}\\]|[^{}\\])*)\}", metadata)
    name = unescape(match[1]) if match else b""
    text = unescape(content)
    if len(text) > MAX_TEXT:
        raise ValueError("AlphaWord file exceeds 102,400 characters")
    return name, text


class Inbox:
    def __init__(self, path):
        path.parent.mkdir(parents=True, exist_ok=True)
        self.db = sqlite3.connect(path)
        self.db.row_factory = sqlite3.Row
        self.db.execute("PRAGMA synchronous=FULL")
        if self.db.execute("PRAGMA user_version").fetchone()[0] > 2:
            raise ValueError("inbox requires a newer host")
        with self.db:
            self.db.execute("""CREATE TABLE IF NOT EXISTS documents(
                id INTEGER PRIMARY KEY, source TEXT NOT NULL, received TEXT NOT NULL,
                transaction_id TEXT NOT NULL, name BLOB NOT NULL, sha256 TEXT NOT NULL,
                original BLOB NOT NULL, content BLOB NOT NULL,
                UNIQUE(source,transaction_id))""")
            self.db.execute("""CREATE TABLE IF NOT EXISTS offers(
                source TEXT PRIMARY KEY, request TEXT NOT NULL, token TEXT NOT NULL,
                transfer INTEGER, ri INTEGER)""")
            self.db.execute("PRAGMA user_version=2")

    def offer(self, source, request):
        with self.db:
            self.db.execute("""INSERT INTO offers(source,request,token) VALUES(?,?,?)
                            ON CONFLICT(source) DO UPDATE SET token=excluded.token,
                            request=excluded.request, transfer=NULL, ri=NULL
                            WHERE request != excluded.request""",
                            (source, request, secrets.token_hex(12)))

    def receive(self, source, transfer, ri, body):
        with self.db:
            self.db.execute("""UPDATE offers SET transfer=?, ri=?
                            WHERE source=? AND transfer IS NULL""", (transfer, ri, source))
            row = self.db.execute("SELECT * FROM offers WHERE source=?", (source,)).fetchone()
            if row is None or not body.startswith(br"{nf\i 1{nm\ File}{bd\ "):
                raise ValueError("no matching upload offer")
            key = f"{row['token']}-{row['transfer']}-{row['ri']}"
            return self.put(source, key, body)

    def put(self, source, transaction_id, body):
        name, content = unpack(body)
        digest = hashlib.sha256(content).hexdigest()
        with self.db:
            self.db.execute("""INSERT INTO documents(source,received,transaction_id,name,
                            sha256,original,content) VALUES(?,?,?,?,?,?,?)
                            ON CONFLICT(source,transaction_id) DO NOTHING""",
                            (source, datetime.now(timezone.utc).isoformat(), transaction_id,
                             name, digest, body, content))
            row = self.db.execute("SELECT id,original FROM documents WHERE source=? AND transaction_id=?",
                                  (source, transaction_id)).fetchone()
            if row["original"] != body:
                raise ValueError("transaction changed during retry")
        return row["id"]

    def list(self, slots=None):
        for row in self.db.execute("""SELECT id,source,received,name,length(content) AS bytes,sha256
                                     FROM documents ORDER BY id"""):
            item = dict(row)
            item["slot"] = (slots or {}).get(item.pop("source"))
            item["name"] = item["name"].decode("ascii", "replace")
            yield item

    def export(self, doc_id, folder):
        row = self.db.execute("SELECT * FROM documents WHERE id=?", (doc_id,)).fetchone()
        if row is None:
            raise ValueError("unknown document")
        folder.mkdir(parents=True, exist_ok=True)
        base = folder / f"neo-{doc_id}-{row['sha256'][:12]}"
        for suffix, data in [(".bin", row["content"]), (".txt", alpha_text(row["content"]).encode())]:
            path = base.with_suffix(suffix)
            if path.exists() and path.read_bytes() == data:
                continue
            with path.open("xb") as dest:
                dest.write(data)
        return base
