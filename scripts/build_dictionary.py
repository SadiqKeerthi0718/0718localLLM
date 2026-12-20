"""Build an English-only SQLite dictionary from raw Wiktextract JSONL."""
import gzip
import json
from pathlib import Path
import sqlite3
import sys
import tempfile
from src.application.dictionary import INDEX, normalize

try:
    from orjson import loads
except ImportError:
    from json import loads


def records(lines):
    for line in lines:
        if b'"lang_code"' not in line:
            continue
        entry = loads(line)
        if entry.get("lang_code") != "en" or not entry.get("word"):
            continue
        word = entry["word"]
        ipa = list(dict.fromkeys(s["ipa"] for s in entry.get("sounds", []) if s.get("ipa")))
        senses = []
        for sense in entry.get("senses", []):
            gloss = " ".join(sense.get("glosses", []))
            if not gloss:
                continue
            example = next((e["text"] for e in sense.get("examples", [])
                            if e.get("type") == "example" and 0 < len(e.get("text","")) < 220), "")
            senses.append([gloss, example, sense.get("tags", [])])
        if senses:
            yield normalize(word), word, entry.get("pos", ""), json.dumps([ipa, senses], ensure_ascii=False)


def build(lines, target=INDEX):
    target.parent.mkdir(exist_ok=True, parents=True)
    with tempfile.TemporaryDirectory(dir=target.parent) as folder:
        path = Path(folder) / "index.db"
        db = sqlite3.connect(path)
        try:
            db.execute("PRAGMA journal_mode=OFF")
            db.execute("CREATE TABLE entries(key TEXT, word TEXT, pos TEXT, data TEXT)")
            db.executemany("INSERT INTO entries VALUES (?,?,?,?)", records(lines))
            db.execute("CREATE INDEX lookup ON entries(key)")
            count = db.execute("SELECT count(DISTINCT key) FROM entries").fetchone()[0]
            if not count:
                raise ValueError("No English definitions found")
            db.commit()
            print(count, "distinct normalized English terms", flush=True)
        finally:
            db.close()
        path.replace(target)


if __name__ == "__main__":
    source = Path(sys.argv[1])
    with (gzip.open if source.suffix == ".gz" else open)(source, "rb") as lines:
        build(lines)
