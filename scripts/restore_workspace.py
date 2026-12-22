"""Restore a verified ATLAS snapshot to a new, empty workspace without modifying the original."""
import argparse
from pathlib import Path
import hashlib
import json
import os
import shutil
import sqlite3
import tempfile


def verify(snapshot):
    manifest = json.loads((snapshot / "manifest.json").read_text())
    files = manifest["files"]
    for name, expected in files.items():
        source = snapshot / name
        if Path(name).is_absolute() or ".." in Path(name).parts or not source.is_file() or source.is_symlink() or not source.resolve().is_relative_to(snapshot.resolve()):
            raise ValueError("Invalid snapshot file path.")
        with source.open("rb") as stream:
            if hashlib.file_digest(stream, "sha256").hexdigest() != expected:
                raise ValueError("Snapshot checksum verification failed.")
    return files


def restore(snapshot, destination):
    snapshot=Path(snapshot).resolve(strict=True)
    destination=Path(destination).absolute()
    if destination.exists() or destination.is_symlink():
        raise ValueError("Choose a new workspace directory; existing files will not be overwritten.")
    files=verify(snapshot)
    destination.parent.mkdir(parents=True,exist_ok=True)
    stage=Path(tempfile.mkdtemp(prefix=".atlas-restore-",dir=destination.parent))
    try:
        for name in files:
            target=stage/name
            target.parent.mkdir(parents=True,exist_ok=True,mode=0o700)
            shutil.copyfile(snapshot/name,target)
            target.chmod(0o600)
        for database in ("workspace.sqlite3","artifacts.sqlite3","computer.sqlite3"):
            with sqlite3.connect((stage/database).as_uri()+"?mode=ro",uri=True) as conn:
                if conn.execute("PRAGMA quick_check").fetchall()!=[("ok",)]:
                    raise ValueError("Restored database failed integrity verification.")
        if destination.exists():
            raise ValueError("Restore destination already exists.")
        os.rename(stage,destination)
        return destination
    finally:
        if stage.exists():
            shutil.rmtree(stage,ignore_errors=True)


if __name__=="__main__":
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument("snapshot",type=Path)
    parser.add_argument("new_workspace",type=Path)
    args=parser.parse_args()
    print("Verified and restored workspace:",restore(args.snapshot,args.new_workspace))
