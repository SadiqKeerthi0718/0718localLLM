"""Explicitly reviewed local training data, candidate lifecycle and rollback."""

import hashlib
from difflib import SequenceMatcher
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
DEFAULT_PROFILE = "qwen4b-cv"
PROFILES = {
    DEFAULT_PROFILE: ("Qwen 4B CV", "mlx-community/Qwen3-4B-Instruct-2507-4bit",
                      "50d427756c6b1b2fe0c0a10f67fbda1fc8e82c1b", "2.1 GB"),
    "qwen4b": ("Qwen 4B", "mlx-community/Qwen3-4B-4bit",
               "4dcb3d101c2a062e5c1d4bb173588c54ea6c4d25", "about 2.5 GB"),
    "qwen8b": ("Qwen 8B", "mlx-community/Qwen3-8B-4bit",
              "545dc4251c05440727734bcd94334791f6ab0192", "about 5 GB"),
}


def options(data):
    rank, layers, steps = (data.get(k, default) for k, default in (("rank", 8), ("layers", 4), ("steps", 0)))
    rate = data.get("learning_rate", 1e-5)
    if (type(rank) is not int or rank not in (4, 8, 16) or type(layers) is not int or layers not in (2, 4, 8)
        or type(steps) is not int or steps not in (0, 25, 50, 100, 150)
        or type(rate) not in (int, float) or rate not in (5e-6, 1e-5, 2e-5)):
        raise ValueError("Select a supported LoRA training configuration.")
    return dict(rank=rank, layers=layers, steps=steps, learning_rate=rate)


def dataset_digest(rows):
    return hashlib.sha256(json.dumps(sorted(rows, key=lambda row: row["id"]), ensure_ascii=False,
                                     sort_keys=True).encode()).hexdigest()


def add_example(rows, row):
    if any(r["id"] == row["id"] for r in rows):
        raise ValueError("Already reviewed. Remove the old example before replacing it.")
    text = " ".join(row["question"].casefold().split())
    for prior in rows:
        other = " ".join(prior["question"].casefold().split())
        if row["split"] != prior["split"] and min(len(text),len(other)) >= 24 and SequenceMatcher(None,text,other,autojunk=False).ratio() >= .94:
            raise ValueError("A near-duplicate question crosses the training/check split. Use independent checks.")
    if len(rows) >= 500:
        raise ValueError("Review set is full (500 examples).")
    rows.append(row)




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
    if not isinstance(metrics,dict):
        return False
    rows = metrics.get("scores", [])
    if not isinstance(rows,list) or any(not isinstance(r,dict) or type(r.get("base")) is not bool or type(r.get("candidate")) is not bool for r in rows):
        return False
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
        self.progress_detail = {}
        self.started = None
        self.activity = None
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
        data = read(self.path, dict(examples=[], active=None, candidate=None, report=None))
        data.setdefault("versions", [])
        data.setdefault("candidate_profile", DEFAULT_PROFILE)
        candidate = data.get("candidate")
        if isinstance(candidate,str) and re.fullmatch(r"run-[a-f0-9]{32}",candidate) and qualifies(data.get("report")) and not any(v["id"]==candidate for v in data["versions"]):
            data["versions"].append(dict(id=candidate,profile=data["candidate_profile"],report=data["report"],created=0))
        return data

    def profile_base(self, profile):
        if not isinstance(profile, str) or profile not in PROFILES:
            raise ValueError("Unknown learning model profile.")
        return self.base if profile == DEFAULT_PROFILE else self.home / "bases" / profile

    def profile_ready(self, profile):
        folder = self.profile_base(profile)
        if not self.python.exists() or not (folder / "config.json").is_file() or not (folder / "tokenizer.json").is_file():
            return False
        try:
            if profile != DEFAULT_PROFILE:
                marker = read(folder / "atlas-profile.json", {})
                if marker.get("revision") != PROFILES[profile][2]:
                    return False
            index = read(folder / "model.safetensors.index.json", {})
            names = set(index.get("weight_map", {}).values())
        except (ValueError, OSError, AttributeError, TypeError):
            return False
        if names:
            return all(isinstance(name, str) and Path(name).name == name and (folder/name).is_file() and (folder/name).stat().st_size > 0 for name in names)
        return (folder/"model.safetensors").is_file() and (folder/"model.safetensors").stat().st_size > 0

    def version_profile(self, state, version):
        entry = next((row for row in state["versions"] if row["id"] == version), None)
        return entry.get("profile", DEFAULT_PROFILE) if entry else DEFAULT_PROFILE


    def status(self):
        with self.lock:
            state = self.data()
            return dict(
                state,
                running=self.running, activity=self.activity,
                progress=self.progress,
                ready=self.profile_ready(DEFAULT_PROFILE),
                profiles=[dict(id=key, label=value[0], repo=value[1], download=value[3], ready=self.profile_ready(key)) for key,value in PROFILES.items()],
                progress_detail=dict(self.progress_detail),
                elapsed_seconds=round(time.monotonic()-self.started,1) if self.running and self.started else None,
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
            if op in ("approve", "import"):
                if op == "approve":
                    incoming = [request]
                else:
                    incoming = request.get("examples")
                    if request.get("reviewed") is not True or not isinstance(incoming,list) or not 1 <= len(incoming) <= 500:
                        raise ValueError("Review and approve a valid set of training pairs before importing.")
                staged = list(rows)
                for item in incoming:
                    if not isinstance(item,dict):
                        raise ValueError("Invalid review pair.")
                    add_example(staged, example(item))
                data["examples"] = staged
                data.update(candidate=None, report=None)
                self.progress = ""
            elif op == "remove":
                data["examples"] = [r for r in rows if r["id"] != request.get("id")]
                if len(data["examples"]) == len(rows):
                    raise ValueError("Example not found.")
                data.update(active=None, candidate=None, report=None, versions=[])
                self.progress = ""
            elif op == "train":
                if (
                    sum(r["split"] == "train" for r in rows) < MIN_TRAIN
                    or sum(r["split"] == "test" for r in rows) < MIN_TEST
                ):
                    raise ValueError(
                        "Approve at least eight training examples and four independent checks."
                    )
                profile = request.get("profile", DEFAULT_PROFILE)
                config = options(request)
                if not self.profile_ready(profile):
                    raise ValueError("Install the selected local MLX base first.")
                if profile == "qwen8b":
                    import psutil
                    if psutil.virtual_memory().total < 15*1024**3:
                        raise ValueError("The 8B trainer requires at least 15 GiB of unified memory.")
                self.progress_detail = {"stage":"Preparing", "step":0, "total":None}
                self.started = time.monotonic()
                self.running = True
                self.activity = "training"
                self.cancelled = False
                self.progress = "Preparing reviewed examples…"
                threading.Thread(target=self.train, args=(list(rows), profile, config), daemon=True).start()
                return self.status()
            elif op == "install":
                profile = request.get("profile")
                folder = self.profile_base(profile)
                if profile == DEFAULT_PROFILE:
                    raise ValueError("The 4B CV base is installed with ATLAS; run setup if unavailable.")
                if self.profile_ready(profile):
                    return self.status()
                if not self.python.exists():
                    raise ValueError("MLX environment setup is incomplete.")
                required = (8 if profile == "qwen8b" else 4)*2**30
                if shutil.disk_usage(self.home).free < required:
                    raise ValueError("Free more disk space before downloading the selected MLX base.")
                self.running = True
                self.activity = "install"
                self.cancelled = False
                self.started = time.monotonic()
                self.progress = "Downloading the selected pinned base…"
                self.progress_detail = {"stage":"Downloading", "step":0, "total":None}
                threading.Thread(target=self.install, args=(profile,), daemon=True).start()
                return self.status()
            elif op == "enable":
                if not data["candidate"] or not qualifies(data["report"]):
                    raise ValueError("The candidate has not passed evaluation.")
                record = next((row for row in data["versions"] if row["id"] == data["candidate"]), None)
                if record and (not self.profile_ready(record["profile"]) or not (self.home/record["id"]/"adapters.safetensors").is_file()):
                    raise ValueError("The passing adapter files are unavailable.")
                data["active"] = data["candidate"]
            elif op == "rollback":
                version = request.get("id")
                record = next((row for row in data["versions"] if row["id"] == version), None)
                if (not isinstance(version,str) or not re.fullmatch(r"run-[a-f0-9]{32}",version) or not record or not qualifies(record.get("report")) or not self.profile_ready(record["profile"])
                        or not (self.home / version / "adapters.safetensors").is_file()):
                    raise ValueError("This saved passing adapter is unavailable.")
                data["active"] = version
            elif op == "delete_version":
                version = request.get("id")
                if (not isinstance(version,str) or not re.fullmatch(r"run-[a-f0-9]{32}",version)
                        or version in (data["active"],data["candidate"]) or not any(v["id"]==version for v in data["versions"])):
                    raise ValueError("Disable the adapter and select a retired version.")
                folder = self.home / version
                if folder.is_dir() and not folder.is_symlink():
                    shutil.rmtree(folder)
                data["versions"] = [v for v in data["versions"] if v["id"] != version]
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

    def spawn(self, action, run, profile=DEFAULT_PROFILE, config=None):
        return subprocess.Popen(
            [str(self.python), str(WORKER), action, str(self.profile_base(profile)), str(run), json.dumps(config or {})],
            stdin=subprocess.PIPE,
            stdout=subprocess.PIPE,
            stderr=subprocess.STDOUT,
            env={
                **os.environ,
                "PYTHONPATH": str(self.mlx) if (self.mlx / "mlx_lm").is_dir() else "",
                "PYTHONDONTWRITEBYTECODE": "1",
                "HF_HUB_OFFLINE": "0" if action == "install" else "1",
                "TOKENIZERS_PARALLELISM": "false",
                "PYTHONUNBUFFERED": "1",
            },
            text=True,
            start_new_session=True,
        )

    def install(self, profile):
        folder = self.profile_base(profile)
        try:
            folder.mkdir(parents=True, exist_ok=True)
            with self.lock:
                if self.cancelled:
                    return
                proc = self.process = self.spawn("install", folder, profile,
                    {"repo":PROFILES[profile][1],"revision":PROFILES[profile][2]})
            proc.stdin.close()
            for line in proc.stdout:
                if line.startswith("ATLAS "):
                    self.progress = line[6:].strip()[:160]
            if proc.wait() or self.cancelled or not self.profile_ready(profile):
                raise ValueError("Profile installation did not complete.")
            self.progress = "Selected model base is installed."
        except Exception:
            self.progress = "Download stopped." if self.cancelled else "Model download failed. Check internet and available disk space; retry to resume."
        finally:
            with self.lock:
                self.process = None
                self.running = False
                self.activity = None

    def update_progress(self, line):
        with self.lock:
            self.progress = line[:160]
            match = re.search(r"step (\d+) of (\d+)(?: · loss ([0-9.]+))?", line)
            if match:
                self.progress_detail = dict(stage="Training", step=int(match[1]), total=int(match[2]),
                                            loss=float(match[3]) if match[3] else None)
            elif "baseline" in line.lower() or "adapter" in line.lower() or "evaluation" in line.lower():
                self.progress_detail = dict(stage=line[:120], step=0, total=None)

    def train(self, rows, profile=DEFAULT_PROFILE, config=None):
        run = self.home / ("run-" + uuid.uuid4().hex)
        try:
            run.mkdir(mode=0o700)
            with self.lock:
                if self.cancelled:
                    raise ValueError()
                proc = self.process = self.spawn("train", run, profile, config)
            proc.stdin.write(json.dumps(rows))
            proc.stdin.close()
            for line in proc.stdout:
                if line.startswith("ATLAS "):
                    self.update_progress(line[6:].strip())
            if proc.wait() or self.cancelled:
                raise ValueError()
            with self.lock:
                if self.cancelled:
                    raise ValueError()
                metrics = read(run / "report.json", {})
                passed = qualifies(metrics)
                data = self.data()
                metrics.update(profile=profile, config=config or options({}), dataset_digest=dataset_digest(rows))
                data.update(candidate=run.name if passed else None, report=metrics, candidate_profile=profile)
                if passed:
                    data["versions"].append(dict(id=run.name, profile=profile, report=metrics, created=time.time()))
                self.progress_detail = dict(stage="Evaluation complete",step=1,total=1)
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
                self.activity = None

    def generate(self, turns):
        from .live import current

        stream = current.get()
        with self.lock:
            state = self.data()
            active = state["active"]
            if not active or self.running:
                raise AppError(
                    "Personal model unavailable. Choose a Qwen model or enable a passing candidate."
                )
            if not re.fullmatch(r"run-[a-f0-9]{32}", active):
                raise AppError("Saved Personal adapter is invalid.")
            profile = self.version_profile(state, active)
            if not self.profile_ready(profile):
                raise AppError("Install the active adapter's model base first.")
            proc = self.spawn("chat", self.home / active, profile)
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
