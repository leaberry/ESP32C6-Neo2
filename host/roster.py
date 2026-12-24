"""One EUI per line. Line numbers are permanent short addresses."""
import json
import re


def validate(entries):
    if isinstance(entries, str):
        entries = entries.splitlines()
    peers = [p.strip().lower() for p in entries]
    if not 1 <= len(peers) <= 16 or len(set(peers)) != len(peers):
        raise ValueError("Use 1 to 16 distinct devices")
    if any(not re.fullmatch("[0-9a-f]{16}", p) or int(p, 16) in (0, 2**64 - 1) for p in peers):
        raise ValueError("Expected one 16-digit hex address per line")
    return peers


def enroll(path, events):
    peers = validate(path.read_text(encoding="ascii")) if path.exists() else []
    candidates = set()
    with events.open(encoding="utf8") as stream:
        for line in stream:
            row = json.loads(line)
            if row.get("command") == "association_request" and row.get("src") not in peers:
                candidates.add(row["src"])
    if len(candidates) != 1:
        raise ValueError("Expected exactly one new NEO in this capture")
    peers = validate(peers + list(candidates))
    path.parent.mkdir(exist_ok=True, parents=True)
    tmp = path.with_suffix(".new")
    with tmp.open("x", encoding="ascii") as out:
        out.write("\n".join(peers) + "\n")
    tmp.replace(path)
    return len(peers)
