"""Checkpointed, lossless continuation of ATLAS's Wikimedia multistream filter.
Existing output is verified against the dump before appending, never overwritten.
"""
import argparse
import bz2
import fcntl
import json
import os
import subprocess
import time
import xml.etree.ElementTree as ET
from pathlib import Path

from filter_wikipedia_dump import PATTERNS

CLOSE = b"</mediawiki>"
LIMIT = 512 * 1024 * 1024


def identity(path):
    st = path.stat()
    return [st.st_dev, st.st_ino, st.st_size, st.st_mtime_ns]


def other_writer(path):
    if not path.exists():
        return False
    result = subprocess.run(
        ["/usr/sbin/lsof", "-nP", "-F", "pfa", "--", str(path)],
        capture_output=True, text=True, timeout=30,
    )
    if result.returncode not in (0, 1):
        raise RuntimeError("Cannot check the existing filtration writer: " + result.stderr)
    if result.returncode == 1 and result.stderr.strip():
        raise RuntimeError("Cannot verify file writer: " + result.stderr)
    pid = None
    for line in result.stdout.splitlines():
        if line.startswith("p"):
            pid = line[1:]
        elif line in ("aw", "au") and pid != str(os.getpid()):
            return True
    return False


def member(src):
    decoder = bz2.BZ2Decompressor()
    parts = []
    length = 0
    while not decoder.eof:
        chunk = src.read(65536) if decoder.needs_input else b""
        if decoder.needs_input and not chunk:
            raise EOFError("Truncated bzip2 member")
        part = decoder.decompress(chunk, max_length=1024 * 1024)
        length += len(part)
        if length > LIMIT:
            raise ValueError("Oversized bzip2 member; refusing to risk memory exhaustion")
        parts.append(part)
    src.seek(-len(decoder.unused_data), os.SEEK_CUR)
    return b"".join(parts)


def records(raw, start, max_bytes):
    body = raw.strip()
    closed = body.endswith(CLOSE)
    if start == 0:
        if not body.startswith(b"<mediawiki"):
            raise ValueError("Unexpected Wikimedia dump header")
        tree = ET.fromstring(body if closed else body + CLOSE)
    else:
        if closed:
            body = body[:-len(CLOSE)].rstrip()
        tree = ET.fromstring(b'<root xmlns:xsi="http://www.w3.org/2001/XMLSchema-instance">' + body + b"</root>")
    rows = []
    for elem in tree.iter():
        if not elem.tag.endswith("page"):
            continue
        title = next((x.text for x in elem.iter() if x.tag.endswith("title")), "") or ""
        text = next((x.text for x in elem.iter() if x.tag.endswith("text")), "") or ""
        if PATTERNS.search(title) and len(text) > 80:
            row = {"title": title, "text": text[:max_bytes],
                   "url": "https://en.wikipedia.org/wiki/" + title.replace(" ", "_")}
            rows.append((json.dumps(row, ensure_ascii=False) + "\n").encode("utf-8"))
    return rows, closed


def save_checkpoint(path, state):
    temp = path.with_suffix(".tmp")
    with temp.open("w", encoding="utf-8") as f:
        json.dump(state, f, indent=2)
        f.write("\n")
        f.flush()
        os.fsync(f.fileno())
    os.replace(temp, path)
    directory = os.open(path.parent, os.O_RDONLY)
    try:
        os.fsync(directory)
    finally:
        os.close(directory)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("dump", type=Path)
    parser.add_argument("--workspace", type=Path, default=Path(".aeg_workspace"))
    parser.add_argument("--max-bytes", type=int, default=12000)
    parser.add_argument("--max-members", type=int, help="Stop after N members (test only)")
    args = parser.parse_args()
    dump = args.dump.resolve(strict=True)
    folder = args.workspace.resolve() / "knowledge"
    folder.mkdir(parents=True, exist_ok=True)
    out = folder / "wikipedia.jsonl"
    checkpoint = folder / "wikipedia-filtration.checkpoint.json"
    lock_path = folder / "wikipedia-filtration.lock"
    with lock_path.open("a") as lock:
        try:
            fcntl.flock(lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
        except BlockingIOError:
            print("Another checkpointed worker is already active.", flush=True)
            return
        waiting = False
        while other_writer(out):
            if not waiting:
                print("Original filter is still running; waiting without interrupting it.", flush=True)
                waiting = True
            time.sleep(30)
        if waiting:
            print("Original filter stopped; verifying its output and continuing if needed.", flush=True)
        source = identity(dump)
        rule = [PATTERNS.pattern, PATTERNS.flags, args.max_bytes]
        state = json.loads(checkpoint.read_text()) if checkpoint.exists() else None
        if state and (state["source"] != source or state["rule"] != rule):
            raise RuntimeError("Dump or filter settings changed; existing output preserved.")
        if state and not out.exists():
            raise RuntimeError("Checkpoint exists but output is missing.")
        if not out.exists():
            out.touch(exist_ok=False)
        with dump.open("rb") as src, out.open("r+b") as dst:
            st = os.fstat(dst.fileno())
            out_id = [st.st_dev, st.st_ino]
            if state and state["output_id"] != out_id:
                raise RuntimeError("Output identity changed; refusing to overwrite it.")
            offset = state["compressed_offset"] if state else 0
            position = state["output_offset"] if state else 0
            count = state["articles"] if state else 0
            finished = state["xml_closed"] if state else False
            if offset > source[2] or position > st.st_size:
                raise RuntimeError("Checkpoint exceeds input or output size.")
            if state and state["complete"]:
                if st.st_size != position or st.st_mtime_ns != state["output_mtime_ns"]:
                    raise RuntimeError("Completed output changed; refusing to overwrite it.")
                print(f"Filtration already completed: {count:,} articles.", flush=True)
                return
            src.seek(offset)
            dst.seek(position)
            since = 0
            total_members = 0
            last = time.monotonic()

            def commit(complete=False):
                nonlocal since, last
                dst.flush()
                os.fsync(dst.fileno())
                result = {
                    "source": source, "rule": rule, "output_id": out_id,
                    "compressed_offset": src.tell(), "compressed_total": source[2],
                    "output_offset": dst.tell(), "output_mtime_ns": os.fstat(dst.fileno()).st_mtime_ns,
                    "articles": count, "xml_closed": finished, "complete": complete,
                    "updated_at": time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime()),
                }
                save_checkpoint(checkpoint, result)
                print(f"{src.tell() / source[2]:.2%} | {count:,} articles | "
                      f"{dst.tell():,} bytes | {'complete' if complete else 'checkpoint saved'}", flush=True)
                since = 0
                last = time.monotonic()

            while src.tell() < source[2]:
                if finished:
                    raise ValueError("Unexpected data after closing XML tag")
                start = src.tell()
                raw = member(src)
                rows, finished = records(raw, start, args.max_bytes)
                for expected in rows:
                    position = dst.tell()
                    current = dst.readline()
                    if current == expected:
                        pass
                    elif not current or (not current.endswith(b"\n") and expected.startswith(current)):
                        dst.seek(position)
                        dst.write(expected)
                        dst.truncate()
                    else:
                        raise RuntimeError(f"Existing output mismatch at byte {position}; preserved.")
                    count += 1
                since += 1
                total_members += 1
                if since >= 32 or time.monotonic() - last >= 20:
                    commit()
                if args.max_members and total_members >= args.max_members and src.tell() < source[2]:
                    commit()
                    return
            if not finished or identity(dump) != source:
                raise RuntimeError("Source did not finish cleanly or changed during filtration")
            if dst.read(1):
                raise RuntimeError("Unexpected trailing output; preserved.")
            commit(complete=True)
            print(f"Indexed and verified {count:,} filtered articles into {out}", flush=True)


if __name__ == "__main__":
    main()
