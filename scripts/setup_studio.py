"""Install pinned local data and build the WordNet synonym index."""
from hashlib import sha256
from pathlib import Path
import sqlite3
import urllib.request
import zipfile

BASE = Path(__file__).resolve().parents[1] / ".aeg_workspace"


def install(name, url, digest):
    path = BASE / name
    if not path.exists() or sha256(path.read_bytes()).hexdigest() != digest:
        temp = BASE / (name + ".part")
        urllib.request.urlretrieve(url, temp)
        if sha256(temp.read_bytes()).hexdigest() != digest:
            raise ValueError("Download checksum mismatch for " + name)
        temp.replace(path)
    return path


def groups(archive):
    for kind in ("noun", "adj", "verb", "adv"):
        with archive.open("wordnet/data." + kind) as entries:
            for line in entries:
                if line.startswith(b" "):
                    continue
                fields = line.decode().split("|")[0].split()
                words = [x.split("(")[0].replace("_", " ") for x in fields[4:4+2*int(fields[3],16):2]]
                for word in words:
                    yield word.casefold(), kind, ", ".join(words)


if __name__ == "__main__":
    BASE.mkdir(exist_ok=True)
    install("python.wasm", "https://github.com/vmware-archive/webassembly-language-runtimes/releases/download/"
            "python/3.12.0%2B20231211-040d5a6/python-3.12.0.wasm",
            "e5dc5a398b07b54ea8fdb503bf68fb583d533f10ec3f930963e02b9505f7a763")
    raw = install("wordnet.zip", "https://raw.githubusercontent.com/nltk/nltk_data/gh-pages/packages/corpora/wordnet.zip",
                  "cbda5ea6eef7f36a97a43d4a75f85e07fccbb4f23657d27b4ccbc93e2646ab59")
    temp = BASE / "wordnet.tmp"
    temp.unlink(missing_ok=True)
    with zipfile.ZipFile(raw) as z, sqlite3.connect(temp) as conn:
        (BASE / "WordNet-LICENSE.txt").write_bytes(z.read("wordnet/LICENSE"))
        conn.execute("CREATE TABLE terms(key TEXT,pos TEXT,words TEXT)")
        conn.executemany("INSERT INTO terms VALUES(?,?,?)", groups(z))
        conn.execute("CREATE INDEX idx ON terms(key)")
    conn.close()
    temp.replace(BASE / "wordnet.sqlite3")
