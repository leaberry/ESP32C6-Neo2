"""Extract an offline site export into a new directory. No ESP-IDF required."""
import csv
import json
from pathlib import Path


def unpack(source: Path, dest: Path):
    data = json.loads(source.read_text(encoding="utf-8"))
    site, rows = data["site"], data["history"]
    if data.get("version") != 1 or len(rows) != site["last"]:
        raise ValueError("Unknown or incomplete site export")
    if [row["id"] for row in rows] != list(range(1, len(rows) + 1)):
        raise ValueError("Expected consecutive record numbers")
    # Early exports omitted the slot. Newer shelves can have gaps after deletion.
    slots = [file.get("id", i) for i, file in enumerate(site["files"], 1)]
    if any(type(i) is not int or not 1 <= i <= 8 for i in slots) or len(set(slots)) != len(slots):
        raise ValueError("Invalid or duplicate shelf slot")
    dest.mkdir(parents=True, exist_ok=False)
    (dest / "site.json").write_text(json.dumps(site, indent=2), encoding="utf-8")
    (dest / "history.json").write_text(json.dumps(rows, indent=2), encoding="utf-8")
    for i, file in zip(slots, site["files"]):
        (dest / f"shelf-{i}.txt").write_text(file["text"].replace("\r", "\n"), encoding="utf-8")
    fields = ["id", "time", "slot", "student", "login", "type", "level", "work", "correct",
              "total", "ms", "goal", "lesson", "wpm", "errors", "target", "limit", "poll", "answer",
              "quiz_number", "quiz", "pass", "passed", "answers", "revision"]
    with (dest / "results.csv").open("x", newline="", encoding="utf-8-sig") as out:
        writer = csv.DictWriter(out, fieldnames=fields)
        writer.writeheader()
        for i, row in enumerate(rows, 1):
            if row["type"] == "deleted":
                continue
            if row["type"] == "inbox":
                base = dest / f"inbox-{i}"
                base.with_suffix(".bin").write_bytes(row["text"].encode("latin-1"))
                base.with_suffix(".txt").write_text(row["text"].replace("\r", "\n"), encoding="utf-8")
                continue
            for detail in row.get("lessons", [{}]):
                item = {k: detail.get(k, row.get(k, "")) for k in fields}
                for k, v in item.items():
                    if isinstance(v, str) and v and v.lstrip().startswith(("=", "+", "-", "@")):
                        item[k] = "'" + v
                writer.writerow(item)


if __name__ == "__main__":
    import argparse
    cli = argparse.ArgumentParser(description=__doc__)
    cli.add_argument("export", type=Path)
    cli.add_argument("destination", type=Path, help="New folder for text files and reports")
    args = cli.parse_args()
    unpack(args.export, args.destination)
