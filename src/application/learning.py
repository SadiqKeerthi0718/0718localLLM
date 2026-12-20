"""Explicitly reviewed local training data, candidate lifecycle and rollback."""

import hashlib
import json
import os
import re
from pathlib import Path
import shutil
import subprocess
import sys
import tempfile
import threading
import time
import uuid

from .service import AppError, ROOT

MIN_TRAIN = 8
MIN_TEST = 4
MODEL = "atlas-personal"
WORKER = Path(__file__).with_name("learning_worker.py")


def save(path, data):
    with tempfile.NamedTemporaryFile("w", dir=path.parent, delete=False) as fp:
        json.dump(data, fp, ensure_ascii=False)
        fp.flush()
        os.fsync(fp.fileno())
    os.replace(fp.name, path)


def read(path, default):
    if path.exists():
        return json.loads(path.read_text())
    return default


def example(data):
    q, a, split = (data.get(k) for k in ("question", "answer", "split"))
    if (
        not isinstance(q, str)
        or not isinstance(a, str)
        or not q.strip()
        or not a.strip()
    ):
        raise ValueError("A question and a reviewed answer are required.")
    if len(q) > 1000 or len(a) > 2000 or split not in ("train", "test"):
        raise ValueError("Check the length and purpose of the example.")
    key = " ".join(q.casefold().split()).rstrip("?.! ")
    if not key:
        raise ValueError("Please enter a question.")
    return dict(
        id=hashlib.sha256(key.encode()).hexdigest(),
        question=q.strip(),
        answer=a.strip(),
        split=split,
    )


def qualifies(metrics):
    rows = metrics.get("scores", [])
    return (
        len(rows) >= MIN_TEST
        and all(r["candidate"] or not r["base"] for r in rows)
        and sum(r["candidate"] for r in rows) > sum(r["base"] for r in rows)
        and sum(r["candidate"] for r in rows) / len(rows) >= 0.8
    )


class Learning:
    def __init__(self, state):
        self.home = state / "learning"
        self.home.mkdir(parents=True, exist_ok=True, mode=0o700)
        self.path = self.home / "review.json"
        self.lock = threading.RLock()
        self.process = None
        self.running = False
        self.cancelled = False
        self.progress = ""
        self.python = self.home / "env/bin/python"
        self.base = self.home / "base"
        self.mlx = (
            Path(sys.executable).resolve().parents[2] / "mlx"
            if ROOT.parent.name == "Resources"
            else self.home / "env/lib/python3.11/site-packages"
        )
        if ROOT.parent.name == "Resources" and (self.mlx / "mlx_lm").is_dir():
            self.python = Path(sys.executable)
            self.base = ROOT / ".aeg_workspace/learning/base"

    def data(self):
        return read(
            self.path, dict(examples=[], active=None, candidate=None, report=None)
        )

    def status(self):
        with self.lock:
            state = self.data()
            return dict(
                state,
                running=self.running,
                progress=self.progress,
                ready=self.python.exists()
                and (self.base / "model.safetensors").exists(),
                min_train=MIN_TRAIN,
                min_test=MIN_TEST,
            )

    def update(self, request):
        op = request.get("op")
        with self.lock:
            data = self.data()
            if op == "stop":
                self.cancelled = True
                if self.process and self.process.poll() is None:
                    self.process.terminate()
                return self.status()
            if self.running:
                raise ValueError("Wait for training to finish or stop it first.")
            rows = data["examples"]
            if op == "approve":
                row = example(request)
                if any(r["id"] == row["id"] for r in rows):
                    raise ValueError(
                        "Already reviewed. Remove the old example before replacing it."
                    )
                if len(rows) >= 500:
                    raise ValueError("Review set is full (500 examples).")
                rows.append(row)
                data.update(candidate=None, report=None)
                self.progress = ""
            elif op == "remove":
                data["examples"] = [r for r in rows if r["id"] != request.get("id")]
                if len(data["examples"]) == len(rows):
                    raise ValueError("Example not found.")
                data.update(active=None, candidate=None, report=None)
                self.progress = ""
            elif op == "train":
                if (
                    sum(r["split"] == "train" for r in rows) < MIN_TRAIN
                    or sum(r["split"] == "test" for r in rows) < MIN_TEST
                ):
                    raise ValueError(
                        "Approve at least eight training examples and four independent checks."
                    )
                if not self.status()["ready"]:
                    raise ValueError("Run the local learning setup first.")
                self.running = True
                self.cancelled = False
                self.progress = "Preparing reviewed examples…"
                threading.Thread(target=self.train, args=(rows,), daemon=True).start()
                return self.status()
            elif op == "enable":
                if not data["candidate"] or not qualifies(data["report"]):
                    raise ValueError("The candidate has not passed evaluation.")
                data["active"] = data["candidate"]
            elif op == "disable":
                data["active"] = None
            else:
                raise ValueError("Unknown learning action.")
            save(self.path, data)
            if op == "remove":
                for folder in self.home.glob("run-*"):
                    if (
                        re.fullmatch(r"run-[0-9a-f]{32}", folder.name)
                        and folder.is_dir()
                        and not folder.is_symlink()
                    ):
                        shutil.rmtree(folder)
            return self.status()

    def spawn(self, action, run):
        return subprocess.Popen(
            [str(self.python), str(WORKER), action, str(self.base), str(run)],
            stdin=subprocess.PIPE,
            stdout=subprocess.PIPE,
            stderr=subprocess.STDOUT,
            env={
                **os.environ,
                "PYTHONPATH": str(self.mlx) if (self.mlx / "mlx_lm").is_dir() else "",
                "PYTHONDONTWRITEBYTECODE": "1",
                "HF_HUB_OFFLINE": "1",
                "TOKENIZERS_PARALLELISM": "false",
                "PYTHONUNBUFFERED": "1",
            },
            text=True,
            start_new_session=True,
        )

    def train(self, rows):
        run = self.home / ("run-" + uuid.uuid4().hex)
        try:
            run.mkdir(mode=0o700)
            with self.lock:
                if self.cancelled:
                    raise ValueError()
                proc = self.process = self.spawn("train", run)
            proc.stdin.write(json.dumps(rows))
            proc.stdin.close()
            for line in proc.stdout:
                if line.startswith("ATLAS "):
                    self.progress = line[6:].strip()[:160]
            if proc.wait() or self.cancelled:
                raise ValueError()
            with self.lock:
                if self.cancelled:
                    raise ValueError()
                metrics = read(run / "report.json", {})
                passed = qualifies(metrics)
                data = self.data()
                data.update(candidate=run.name if passed else None, report=metrics)
                save(self.path, data)
                self.progress = (
                    "Ready for your review."
                    if passed
                    else "Evaluation did not pass. Current model unchanged."
                )
                if not passed:
                    shutil.rmtree(run, ignore_errors=True)
        except Exception:
            shutil.rmtree(run, ignore_errors=True)
            if self.cancelled:
                self.progress = "Training stopped."
            elif not self.progress.startswith("Example exceeds"):
                self.progress = (
                    "Training failed. Check setup, memory and example lengths."
                )
        finally:
            with self.lock:
                self.process = None
                self.running = False

    def generate(self, turns):
        from .live import current

        stream = current.get()
        with self.lock:
            active = self.data()["active"]
            if not active or self.running:
                raise AppError(
                    "Personal model unavailable. Choose a Qwen model or enable a passing candidate."
                )
            proc = self.spawn("chat", self.home / active)
        start = time.monotonic()
        payload = json.dumps(turns)
        try:
            while True:
                if stream:
                    stream.check()
                if time.monotonic() - start > 180:
                    raise AppError("Personal model timed out.")
                try:
                    out, _ = proc.communicate(payload, timeout=0.25)
                    break
                except subprocess.TimeoutExpired:
                    payload = None
            for line in reversed(out.splitlines()):
                if line.startswith("ANSWER ") and proc.returncode == 0:
                    return dict(
                        answer=json.loads(line[7:]),
                        task_type="general",
                        model_name=MODEL,
                    )
            raise AppError(
                "Personal model failed. Switch back to Qwen or disable the adapter."
            )
        finally:
            if proc.poll() is None:
                proc.kill()
                proc.wait()
