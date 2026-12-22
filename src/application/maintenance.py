"""Verified workspace snapshots and opaque, encrypted browser-vault backups."""
from datetime import datetime, timezone
import base64
import hashlib
import json
import os
from pathlib import Path
import re
import shutil
import sqlite3
import tempfile
import threading
import time
import uuid

DATABASES = ("workspace.sqlite3", "artifacts.sqlite3", "computer.sqlite3")
SNAPSHOT_LIMIT = 2 * 1024**3
VAULT_LIMIT = 32 * 1024**2
BACKUP_ID = re.compile(r"^[a-f0-9]{32}$")


def digest(path):
    with path.open("rb") as fp:
        return hashlib.file_digest(fp, "sha256").hexdigest()


def utcnow():
    return datetime.now(timezone.utc).isoformat(timespec="microseconds")


def atomic_bytes(path, content):
    fd, temporary = tempfile.mkstemp(dir=path.parent)
    try:
        with os.fdopen(fd, "wb") as fp:
            fp.write(content); fp.flush(); os.fsync(fp.fileno())
        os.replace(temporary, path)
    finally:
        Path(temporary).unlink(missing_ok=True)


class Maintenance:
    def __init__(self, workspace):
        self.workspace = workspace
        self.root = workspace.state / "backups"
        self.root.mkdir(mode=0o700, exist_ok=True)
        self.vault_root = self.root / "vaults"
        self.vault_root.mkdir(mode=0o700, exist_ok=True)
        self.lock = threading.RLock()
        self.last_check = None
        self.last_error = None

    def integrity(self):
        results = {}
        for name in DATABASES:
            path = self.workspace.state / name
            if not path.is_file():
                results[name] = "missing"
                continue
            try:
                with sqlite3.connect(path.as_uri()+"?mode=ro", uri=True, timeout=5) as conn:
                    rows = conn.execute("PRAGMA quick_check").fetchall()
                results[name] = "ok" if rows == [("ok",)] else "integrity check failed"
            except sqlite3.Error:
                results[name] = "unavailable"
        self.last_check = dict(checked_at=utcnow(), databases=results)
        return self.last_check

    def snapshots(self):
        rows = []
        for folder in self.root.glob("snapshot-*"):
            if not folder.is_dir() or folder.is_symlink():
                continue
            try:
                manifest = json.loads((folder/"manifest.json").read_text())
                if manifest.get("id") == folder.name.removeprefix("snapshot-"):
                    rows.append(dict(id=manifest["id"], created=manifest["created"], bytes=manifest["bytes"], files=len(manifest["files"])))
            except (ValueError, OSError, KeyError, TypeError):
                continue
        return sorted(rows, key=lambda r:r["created"], reverse=True)

    def snapshot(self):
        with self.lock, self.workspace._corpus_lock:
            results = self.integrity()
            if any(value != "ok" for value in results["databases"].values()):
                raise ValueError("Workspace integrity check did not pass. Existing backups were preserved.")
            state = self.workspace.state
            files = []
            with sqlite3.connect((state/"workspace.sqlite3").as_uri()+"?mode=ro",uri=True) as conn:
                for (key,) in conn.execute("SELECT id FROM documents"):
                    if not isinstance(key,str) or not re.fullmatch(r"[a-f0-9]{64}",key):
                        raise ValueError("Invalid stored document ID.")
                    pdf = state/(key+".pdf")
                    if not pdf.is_file() or pdf.is_symlink():
                        raise ValueError("An indexed PDF is missing. Existing backups were preserved.")
                    files.append(pdf)
            for path in [state/"learning/review.json", state/"tool-policy.json"]:
                if path.is_file() and not path.is_symlink():
                    files.append(path)
            evaluation = state/"evaluation"
            if evaluation.is_dir():
                files.extend(p for p in evaluation.glob("run-*.json") if p.is_file() and not p.is_symlink() and re.fullmatch(r"run-[a-f0-9]{32}\.json",p.name))
            learning = state/"learning"
            if learning.is_dir():
                for run in learning.glob("run-*"):
                    if run.is_dir() and not run.is_symlink() and re.fullmatch(r"run-[a-f0-9]{32}",run.name):
                        files.extend(p for p in (run/"adapter_config.json",run/"adapters.safetensors",run/"report.json") if p.is_file() and not p.is_symlink())
            estimated = sum(p.stat().st_size for p in files + [state/name for name in DATABASES])
            if estimated > SNAPSHOT_LIMIT or shutil.disk_usage(self.root).free < estimated+256*1024**2:
                raise ValueError("Workspace is too large for the local backup limit or disk space is low.")
            key = uuid.uuid4().hex
            stage = Path(tempfile.mkdtemp(prefix=".snapshot-",dir=self.root))
            try:
                records = {}
                for name in DATABASES:
                    with sqlite3.connect((state/name).as_uri()+"?mode=ro",uri=True,timeout=5) as source, sqlite3.connect(stage/name) as dest:
                        source.backup(dest)
                        if dest.execute("PRAGMA quick_check").fetchall() != [("ok",)]:
                            raise ValueError("A database snapshot failed validation.")
                    records[name] = digest(stage/name)
                for path in files:
                    relative = path.relative_to(state)
                    dest = stage/relative
                    dest.parent.mkdir(parents=True,exist_ok=True,mode=0o700)
                    shutil.copyfile(path,dest)
                    records[str(relative)] = digest(dest)
                size = sum((stage/name).stat().st_size for name in records)
                manifest = dict(id=key, created=utcnow(), bytes=size, files=records)
                atomic_bytes(stage/"manifest.json",json.dumps(manifest).encode())
                os.replace(stage,self.root/("snapshot-"+key))
                self.last_error = None
                snapshots = self.snapshots()
                for old in snapshots[3:]:
                    if BACKUP_ID.fullmatch(old["id"]):
                        shutil.rmtree(self.root/("snapshot-"+old["id"]))
                return dict(id=key, created=manifest["created"], bytes=size, files=len(records))
            finally:
                if stage.exists():
                    shutil.rmtree(stage,ignore_errors=True)

    def verify_snapshot(self, key):
        if not isinstance(key,str) or not BACKUP_ID.fullmatch(key):
            raise ValueError("Invalid backup ID.")
        folder = self.root/("snapshot-"+key)
        if folder.is_symlink():
            raise ValueError("Invalid backup location.")
        manifest = json.loads((folder/"manifest.json").read_text())
        good = True
        for name, expected in manifest["files"].items():
            path = folder/name
            if Path(name).is_absolute() or ".." in Path(name).parts or not path.is_file() or path.is_symlink() or not path.resolve().is_relative_to(folder.resolve()) or digest(path) != expected:
                good = False
                break
        return dict(id=key,verified=good,files=len(manifest["files"]))

    def snapshot_job(self):
        from .service import AppError
        try:
            return self.snapshot()
        except (ValueError,OSError,sqlite3.Error) as exc:
            self.last_error=str(exc)
            raise AppError(str(exc)) from exc

    def verify_job(self,key):
        from .service import AppError
        try:
            return self.verify_snapshot(key)
        except (ValueError,OSError,KeyError,TypeError) as exc:
            raise AppError("Backup could not be verified: "+str(exc)) from exc

    def auto_backup(self):
        with self.lock:
            snapshots = self.snapshots()
            if snapshots:
                last = datetime.fromisoformat(snapshots[0]["created"]).timestamp()
                if time.time()-last < 24*3600:
                    return
            try:
                self.snapshot()
            except (OSError, ValueError, sqlite3.Error):
                self.last_error = "Automatic backup unavailable. Existing snapshots were retained."

    def vault_list(self):
        rows=[]
        for path in self.vault_root.glob("*.json"):
            if path.is_file() and not path.is_symlink() and re.fullmatch(r"[a-f0-9]{32}-[a-f0-9]{32}\.json",path.name):
                rows.append(dict(id=path.stem,bytes=path.stat().st_size,created=datetime.fromtimestamp(path.stat().st_mtime,timezone.utc).isoformat(timespec="microseconds")))
        return sorted(rows,key=lambda x:x["created"],reverse=True)

    def save_vault(self, package):
        """Accept authenticated-encryption envelopes only, never plain conversation records."""
        if not isinstance(package,dict) or package.get("format") != "atlas-vault-v1":
            raise ValueError("Expected an encrypted ATLAS vault backup.")
        config=package.get("config")
        chats=package.get("chats")
        aux=package.get("aux")
        def envelope(value):
            if not isinstance(value,dict) or set(value)!={"iv","cipher"}:
                return False
            try:
                iv=base64.b64decode(value["iv"],validate=True); encrypted=base64.b64decode(value["cipher"],validate=True)
                return len(iv)==12 and len(encrypted)>=16
            except (ValueError,TypeError):
                return False
        if (not isinstance(config,dict) or set(config)!={"id","salt","check","iterations"}
            or not isinstance(config.get("id"),str) or not BACKUP_ID.fullmatch(config["id"])
            or config.get("iterations")!=600000 or not envelope(config.get("check")) or not envelope(aux)
            or not isinstance(chats,list) or len(chats)>10000):
            raise ValueError("Invalid encrypted vault metadata.")
        try:
            if len(base64.b64decode(config["salt"],validate=True))!=16:
                raise ValueError()
        except (TypeError,ValueError):
            raise ValueError("Invalid vault salt.")
        for chat in chats:
            if not isinstance(chat,dict) or set(chat)!={"id","sealed"} or not isinstance(chat["id"],str) or len(chat["id"])>100 or not envelope(chat["sealed"]):
                raise ValueError("Invalid encrypted conversation.")
        if set(package)!={"format","config","chats","aux"}:
            raise ValueError("Unexpected backup fields.")
        raw=json.dumps(package,separators=(",",":")).encode()
        if len(raw)>VAULT_LIMIT:
            raise ValueError("Encrypted vault backup exceeds 32 MB.")
        with self.lock:
            if shutil.disk_usage(self.vault_root).free < len(raw)+64*1024**2:
                raise ValueError("Disk space is too low for an encrypted backup.")
            if sum(row["bytes"] for row in self.vault_list())+len(raw) > 512*1024**2:
                raise ValueError("Encrypted backup storage has reached its local limit. Existing backups were preserved.")
            key=config["id"]+"-"+uuid.uuid4().hex
            atomic_bytes(self.vault_root/(key+".json"),raw)
            same=[r for r in self.vault_list() if r["id"].startswith(config["id"]+"-")]
            for row in same[3:]:
                (self.vault_root/(row["id"]+".json")).unlink(missing_ok=True)
            return dict(id=key,created=utcnow(),bytes=len(raw))

    def get_vault(self, key):
        if not isinstance(key,str) or not re.fullmatch(r"[a-f0-9]{32}-[a-f0-9]{32}",key):
            raise ValueError("Invalid vault backup ID.")
        target=self.vault_root/(key+".json")
        if not target.is_file() or target.is_symlink() or target.stat().st_size>VAULT_LIMIT:
            raise ValueError("Vault backup unavailable.")
        return target.read_bytes()

    def status(self):
        with self.lock:
            return dict(integrity=self.last_check, snapshots=self.snapshots(), encrypted_vaults=self.vault_list(), last_error=self.last_error, backup_directory=str(self.root))
