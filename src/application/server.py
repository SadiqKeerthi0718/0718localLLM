"""Loopback application server with a bounded, sequential inference queue."""

from __future__ import annotations

import argparse
from concurrent.futures import ThreadPoolExecutor
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
import json
import logging
import os
import signal
from pathlib import Path
import threading
import time
from urllib.parse import parse_qs, urlsplit
import uuid

from src.application.live import Stream, current
from src.application.service import AppError, ROOT, Workspace

LOG = logging.getLogger(__name__)
MAX_UPLOAD = 20 * 1024 * 1024


class PriorityPool(ThreadPoolExecutor):
    """One inference worker, with FIFO ties and aging for background requests."""
    def __init__(self):
        super().__init__(max_workers=1, thread_name_prefix="aeg-ml")
        self.pending = []
        self.pending_lock = threading.Lock()
        self.sequence = 0

    def submit(self, fn, *, priority="normal"):
        with self.pending_lock:
            self.sequence += 1
            entry = ({"low": 0, "normal": 1, "high": 2}[priority], time.monotonic(), self.sequence, fn)
            self.pending.append(entry)
            try:
                return super().submit(self._dispatch)
            except Exception:
                self.pending.remove(entry)
                raise

    def _dispatch(self):
        with self.pending_lock:
            now = time.monotonic()
            entry = max(self.pending, key=lambda e: (min(2, e[0] + int((now-e[1])/30)), -e[2]))
            self.pending.remove(entry)
        return entry[3]()


class Jobs:
    def __init__(self):
        self.pool = PriorityPool()
        self.indexer = ThreadPoolExecutor(max_workers=1, thread_name_prefix="atlas-index")
        self.quick = ThreadPoolExecutor(max_workers=2, thread_name_prefix="dictionary")
        self.slots = threading.BoundedSemaphore(4)
        self.lock = threading.Lock()
        self.items = {}
        self.streams = {}
        self.discarded = set()

    def submit(self, action, *args, quick=False, request_id=None, indexing=False, priority="normal"):
        if priority not in ("low", "normal", "high"):
            raise ValueError("Invalid queue priority.")
        job_id = request_id or uuid.uuid4().hex
        with self.lock:
            if job_id in self.items:
                return job_id
            if not self.slots.acquire(blocking=False):
                raise AppError("The queue is full. Wait for the current task to finish.")
            finished = [k for k, v in self.items.items() if v["status"] in {"done", "error", "cancelled"}]
            for key in finished[:-50]:
                del self.items[key]
            stream = self.streams[job_id] = Stream()
            submitted = time.monotonic()
            self.items[job_id] = {"id": job_id, "status": "queued", "priority": priority}

        def run():
            with self.lock:
                self.items[job_id]["status"] = "running"
                started = time.monotonic()
                self.items[job_id]["queue_seconds"] = round(started - submitted, 2)
            token = current.set(stream)
            try:
                stream.check()
                result = action(*args)
                with self.lock:
                    stream.check()
                    if isinstance(result, dict) and result.get("task_type"):
                        from .reliability import assessment
                        from .fact_checks import audit
                        result["fact_audit"] = audit(result)
                        if result["fact_audit"]["status"] == "needs_attention":
                            check = result.get("reliability") or assessment(result)
                            check["status"] = "needs_attention"
                            check["flags"] = [*check.get("flags",[]), "Deterministic fact checks flagged details for review"]
                            result["reliability"] = check
                        if "reliability" not in result:
                            result["reliability"] = assessment(result)
                        result = dict(result, performance={"seconds": round(time.monotonic()-started,2),
                                      "first_text": round(stream.first_text-started,2) if stream.first_text else None,
                                      "queue_seconds": round(started-submitted, 2)})
                    self.items[job_id].update(status="done", result=result)
            except Exception as exc:
                if stream.cancelled.is_set():
                    with self.lock:
                        self.items[job_id].update(status="cancelled")
                    return
                LOG.exception("Job failed: %s", job_id)
                error = str(exc) if isinstance(exc, AppError) else "Task failed. See the server terminal for details."
                with self.lock:
                    self.items[job_id].update(status="error", error=error)
            finally:
                current.reset(token)
                with self.lock:
                    self.streams.pop(job_id, None)
                    if job_id in self.discarded:
                        self.items.pop(job_id, None)
                        self.discarded.remove(job_id)
                self.slots.release()

        try:
            pool = self.indexer if indexing else self.quick if quick else self.pool
            if pool is self.pool:
                pool.submit(run, priority=priority)
            else:
                pool.submit(run)
        except Exception:
            self.slots.release()
            with self.lock:
                self.streams.pop(job_id, None)
                del self.items[job_id]
            raise
        return job_id

    def get(self, job_id):
        with self.lock:
            if job_id not in self.items:
                return None
            job = dict(self.items[job_id])
            if job_id in self.streams:
                job["preview"] = self.streams[job_id].preview
            return job

    def discard(self, job_id):
        with self.lock:
            if job_id in self.streams:
                self.discarded.add(job_id)
                self.streams[job_id].stop()
            else:
                self.items.pop(job_id, None)

    def cancel(self, job_id):
        with self.lock:
            stream = self.streams.get(job_id)
            if stream and self.items[job_id]["status"] in {"running", "queued"}:
                stream.stop()
                return True
            return False


class AppServer(ThreadingHTTPServer):
    request_queue_size = 64
    daemon_threads = True

    def __init__(self, address, workspace):
        from .learning import Learning
        self.workspace = workspace
        self.learning = Learning(workspace.state) if hasattr(workspace, 'state') else None
        self.jobs = Jobs()
        self.maintenance_stop = threading.Event()
        super().__init__(address, Handler)
        if hasattr(workspace, "maintenance"):
            threading.Thread(target=self.maintain, name="atlas-maintenance", daemon=True).start()

    def maintain(self):
        # Leave startup and interactive jobs alone; snapshot periodically while idle.
        if self.maintenance_stop.wait(60):
            return
        while not self.maintenance_stop.is_set():
            if not self.jobs.streams and not (self.learning and self.learning.running):
                self.workspace.maintenance.auto_backup()
            if self.maintenance_stop.wait(3600):
                return

    def server_close(self):
        self.maintenance_stop.set()
        for key in list(self.jobs.streams):
            self.jobs.cancel(key)
        if self.learning and self.learning.running:
            self.learning.update({"op":"stop"})
        super().server_close()
        self.jobs.pool.shutdown(wait=True)
        self.jobs.quick.shutdown(wait=True)
        self.jobs.indexer.shutdown(wait=True)


class Handler(BaseHTTPRequestHandler):
    def setup(self):
        super().setup()
        self.connection.settimeout(30)

    def send(self, status, value, mime="application/json; charset=utf-8"):
        data = json.dumps(value, allow_nan=False).encode() if mime.startswith("application/json") else value
        self.send_response(status)
        self.send_header("Content-Type", mime)
        self.send_header("Content-Length", str(len(data)))
        self.send_header("Cache-Control", "no-store")
        self.send_header("X-Content-Type-Options", "nosniff")
        self.send_header("Referrer-Policy", "no-referrer")
        self.send_header("X-Frame-Options", "DENY")
        self.send_header(
            "Content-Security-Policy",
            "default-src 'self'; script-src 'self'; style-src 'self'; "
            "connect-src 'self'; img-src 'self' data:; frame-ancestors 'none'; base-uri 'none'",
        )
        self.end_headers()
        try:
            self.wfile.write(data)
        except (BrokenPipeError, ConnectionResetError):
            pass

    def trusted(self):
        hosts = {"127.0.0.1:" + str(self.server.server_port), "localhost:" + str(self.server.server_port)}
        origin = self.headers.get("Origin")
        return self.headers.get("Host") in hosts and (origin is None or origin in {"http://" + h for h in hosts})

    def events(self, job_id):
        self.send_response(200)
        self.send_header("Content-Type", "text/event-stream")
        self.send_header("Cache-Control", "no-store")
        self.end_headers()
        previous = None
        last = 0
        try:
            while True:
                job = self.server.jobs.get(job_id) or {"status": "missing"}
                now = time.monotonic()
                if job != previous or now - last > 8:
                    self.wfile.write(b"data: " + json.dumps(job).encode() + b"\n\n")
                    self.wfile.flush()
                    previous, last = job, now
                if job["status"] not in {"running", "queued"}:
                    return
                time.sleep(.08)
        except OSError:
            return

    def do_GET(self):
        if not self.trusted():
            return self.send(403, {"error": "Local origin required."})
        parsed = urlsplit(self.path)
        path = parsed.path
        try:
            if path.startswith("/api/events/"):
                return self.events(path.rsplit("/", 1)[-1])
            if path.startswith("/vendor/"):
                file = ROOT / "ui/static/vendor" / Path(path).name
                if file.suffix in {".js", ".css"} and file.is_file():
                    mime = "text/javascript" if file.suffix == ".js" else "text/css"
                    return self.send(200, file.read_bytes(), mime)
            if path == "/api/learning":
                return self.send(200, self.server.learning.status())
            if path == "/api/desktop":
                return self.send(200, {"application":"ATLAS","protocol":11,"build":"phase35"})
            if path == "/learning.js":
                return self.send(200, (ROOT/"ui/static/learning.js").read_bytes(), "text/javascript")
            if path == "/api/diagnostics":
                from .diagnostics import report
                return self.send(200, report(self.server))
            if path == "/tools.js":
                return self.send(200, (ROOT / "ui/static/tools.js").read_bytes(), "text/javascript")
            if path == "/computer.js":
                return self.send(200, (ROOT / "ui/static/computer.js").read_bytes(), "text/javascript")
            if path == "/memory.js":
                return self.send(200, (ROOT / "ui/static/memory.js").read_bytes(), "text/javascript")
            if path == "/workspace.js":
                return self.send(200, (ROOT / "ui/static/workspace.js").read_bytes(), "text/javascript")
            if path == "/evaluation.js":
                return self.send(200, (ROOT/"ui/static/evaluation.js").read_bytes(), "text/javascript")
            if path == "/api/evaluation":
                return self.send(200,self.server.workspace.evaluation.status())
            if path == "/privacy.js":
                return self.send(200, (ROOT/"ui/static/privacy.js").read_bytes(), "text/javascript")
            if path == "/workbench.js":
                return self.send(200, (ROOT/"ui/static/workbench.js").read_bytes(), "text/javascript")
            if path == "/api/privacy":
                return self.send(200, {"permissions":self.server.workspace.policy.read()})
            if path == "/api/maintenance":
                return self.send(200, self.server.workspace.maintenance.status())
            if path.startswith("/api/vault-backup/"):
                try:
                    return self.send(200, self.server.workspace.maintenance.get_vault(path.rsplit("/",1)[-1]), "application/octet-stream")
                except (ValueError,OSError) as exc:
                    return self.send(404, {"error":str(exc)})
            if path == "/api/computer":
                return self.send(200, self.server.workspace.computer.status())
            if path == "/api/connections":
                return self.send(200, self.server.workspace.connections.status())
            if path == "/api/tasks":
                from src.application.tasks import catalog

                return self.send(200, {"tasks": catalog(), "execution": "bounded arithmetic only",
                                       "desktop_control": "allowlisted app launch only; no internal app control"})
            if path == "/api/artifacts":
                return self.send(200, {"artifacts": self.server.workspace.artifacts.list()})
            if path.startswith("/api/artifacts/"):
                from src.application.artifacts import ArtifactError

                parts = path.split("/")
                revision_text = parse_qs(parsed.query).get("revision", [None])[0]
                try:
                    revision = int(revision_text) if revision_text else None
                    item = self.server.workspace.artifacts.get(parts[3], revision)
                    if len(parts) == 5 and parts[4] == "pdf":
                        return self.send(200, self.server.workspace.artifacts.pdf(item["id"], item["revision"]),
                                         "application/pdf")
                    if len(parts) == 5 and parts[4] == "text":
                        return self.send(200, item["content"].encode(), "text/plain; charset=utf-8")
                    if len(parts) != 4:
                        return self.send(404, {"error": "Saved output not found."})
                    return self.send(200, item)
                except (ArtifactError, ValueError) as exc:
                    return self.send(404, {"error": str(exc)})
            if path == "/api/readiness":
                from src.application.readiness import installation_status

                return self.send(200, installation_status())
            if path == "/api/health":
                health = self.server.workspace.health()
                if getattr(self.server, "learning", None):
                    health["personal"] = bool(self.server.learning.data()["active"])
                return self.send(200, health)
            if path == "/api/knowledge":
                return self.send(200, self.server.workspace.knowledge.status())
            if path == "/api/documents":
                return self.send(200, {"documents": self.server.workspace.documents()})
            if path.startswith("/api/jobs/"):
                job = self.server.jobs.get(path.rsplit("/", 1)[-1])
                return self.send(200, job) if job else self.send(404, {"error": "Task not found."})
            if path.startswith("/api/page/"):
                parts = path.split("/")
                if (len(parts) != 5 or len(parts[3]) != 64 or
                        any(c not in "0123456789abcdef" for c in parts[3]) or
                        not parts[4].isascii() or not parts[4].isdigit() or len(parts[4]) > 6):
                    return self.send(400, {"error": "Invalid page address."})
                image = self.server.workspace.page_image(parts[3], int(parts[4]))
                return self.send(200, image, "image/png")
            if path.startswith("/api/pdf/"):
                doc_id = path.rsplit("/", 1)[-1]
                if len(doc_id) != 64 or any(c not in "0123456789abcdef" for c in doc_id):
                    return self.send(404, {"error": "Document not found."})
                return self.send(200, self.server.workspace.pdf(doc_id), "application/pdf")
            files = {
                "/": ("index.html", "text/html; charset=utf-8"),
                "/interface.js": ("interface.js", "application/javascript; charset=utf-8"),
                "/interface.css": ("interface.css", "text/css; charset=utf-8"),
                "/voice.js": ("voice.js", "application/javascript; charset=utf-8"),
                "/vision.js": ("vision.js", "application/javascript; charset=utf-8"),
                "/studio.js": ("studio.js", "application/javascript; charset=utf-8"),
                "/app.js": ("app.js", "application/javascript; charset=utf-8"),
                "/style.css": ("style.css", "text/css; charset=utf-8"),
            }
            if path in files:
                name, mime = files[path]
                return self.send(200, (ROOT / "ui/static" / name).read_bytes(), mime)
            if path == "/favicon.ico":
                return self.send(204, b"", "image/x-icon")
            return self.send(404, {"error": "Not found."})
        except AppError as exc:
            return self.send(404, {"error": str(exc)})
        except Exception:
            LOG.exception("GET failed")
            return self.send(500, {"error": "Request failed. See the server terminal."})

    def tool_permission(self, tool):
        policy = getattr(self.server.workspace, "policy", None)
        if policy:
            policy.require(tool)

    def do_POST(self):
        if not self.trusted():
            return self.send(403, {"error": "Local origin required."})
        parsed = urlsplit(self.path)
        allowed_paths = {"/api/evaluation", "/api/privacy", "/api/maintenance", "/api/vault-backup", "/api/computer", "/api/memory-search", "/api/model-feedback", "/api/vision", "/api/discard", "/api/learning", "/api/studio", "/api/preload", "/api/cancel", "/api/voice", "/api/documents", "/api/chat", "/api/delete",
                         "/api/tasks", "/api/artifacts", "/api/calculate",
                         "/api/connections/launch", "/api/connections/whatsapp/draft"}
        if parsed.path not in allowed_paths:
            return self.send(404, {"error": "Not found."})
        try:
            length = int(self.headers.get("Content-Length", "0"))
            limits = {"/api/vault-backup": 32*1024**2, "/api/learning": 2000000, "/api/memory-search": 260000, "/api/vision": 4900000, "/api/studio": 300000, "/api/tasks": 120000, "/api/voice": 1440000, "/api/documents": MAX_UPLOAD, "/api/artifacts": 128 * 1024}
            limit = limits.get(parsed.path, 32 * 1024)
            if length <= 0 or length > limit:
                return self.send(413, {"error": "Empty request or file exceeds the size limit."})
            if self.headers.get("Transfer-Encoding"):
                return self.send(400, {"error": "Chunked uploads are not supported."})
            body = self.rfile.read(length)
            if len(body) != length:
                return self.send(400, {"error": "Incomplete upload. Please retry."})
            if parsed.path == "/api/voice":
                self.tool_permission("voice")
                from src.application.voice import transcribe
                job_id = self.server.jobs.submit(transcribe, body, parsed.query == "hands=1")
            elif parsed.path == "/api/documents":
                name = parse_qs(parsed.query).get("name", ["document.pdf"])[0]
                name = name.replace("\\", "/").rsplit("/", 1)[-1]
                if not name.lower().endswith(".pdf") or not body.startswith(b"%PDF-") or len(name) > 200:
                    return self.send(400, {"error": "Choose a valid PDF with a filename under 200 characters."})
                extra = (True,) if parse_qs(parsed.query).get("vision") == ["1"] else ()
                job_id = self.server.jobs.submit(self.server.workspace.ingest, name, body, *extra, indexing=not extra)
            else:
                data = json.loads(body)
                if not isinstance(data, dict):
                    raise ValueError("Expected a JSON object.")
                if parsed.path == "/api/evaluation":
                    models=data.get("models")
                    learning=getattr(self.server,"learning",None)
                    available=self.server.workspace.health()["models"]
                    if learning and learning.data().get("active"):
                        available=[*available,"atlas-personal"]
                    if not isinstance(models,list) or not 1<=len(models)<=3 or not all(isinstance(m,str) and m in available for m in models) or len(set(models))!=len(models):
                        raise ValueError("Choose one to three installed evaluation models.")
                    if learning and learning.running:
                        raise AppError("Finish training before evaluating models.")
                    if self.server.workspace.evaluation.progress:
                        raise AppError("Evaluation is already running.")
                    if type(data.get("full",False)) is not bool:
                        raise ValueError("Choose a valid evaluation suite.")
                    job=self.server.jobs.submit(self.server.workspace.evaluation.run,self.server.workspace,learning,models,data.get("full",False),priority="low")
                    return self.send(202,{"job_id":job})
                if parsed.path == "/api/privacy":
                    if self.headers.get("X-Atlas-Privacy") != "1":
                        return self.send(403, {"error":"Use the local Privacy panel."})
                    return self.send(200, {"permissions":self.server.workspace.policy.update(data.get("permissions"))})
                if parsed.path == "/api/maintenance":
                    manager=self.server.workspace.maintenance
                    op=data.get("op")
                    if op=="check":
                        return self.send(200,manager.integrity())
                    if op=="backup":
                        if getattr(self.server,"learning",None) and self.server.learning.running:
                            raise ValueError("Finish training before creating a workspace backup.")
                        return self.send(202,{"job_id":self.server.jobs.submit(manager.snapshot_job,indexing=True)})
                    if op=="verify":
                        return self.send(202,{"job_id":self.server.jobs.submit(manager.verify_job,data.get("id"),indexing=True)})
                    raise ValueError("Unknown maintenance operation.")
                if parsed.path == "/api/vault-backup":
                    return self.send(200,self.server.workspace.maintenance.save_vault(data))
                if parsed.path == "/api/computer":
                    self.tool_permission("computer")
                    if self.headers.get("X-Atlas-Action") != "1":
                        return self.send(403, {"error":"Use the local Computer Assistant panel to approve actions."})
                    return self.send(200, self.server.workspace.computer.update(data))
                if parsed.path == "/api/memory-search":
                    from .memory_search import rank, validate
                    query, candidates = data.get("query"), data.get("candidates")
                    validate(query, candidates)
                    job_id = self.server.jobs.submit(rank, self.server.workspace, query, candidates, indexing=True)
                    return self.send(202, {"job_id": job_id})
                if parsed.path == "/api/model-feedback":
                    self.server.workspace.model_observations.feedback(data.get("id"), data.get("model"), data.get("vote"))
                    return self.send(200, {"saved": True})
                if parsed.path == "/api/learning":
                    if self.headers.get("X-Atlas-Review") != "1":
                        return self.send(403, {"error":"Use the local Learning panel."})
                    if data.get("op") in ("train","install"):
                        self.tool_permission("training")
                    if data.get("op") == "train" and self.server.jobs.streams:
                        raise ValueError("Finish current model jobs before starting training.")
                    return self.send(200, self.server.learning.update(data))
                if parsed.path == "/api/studio":
                    if data.get("operation")=="run":
                        self.tool_permission("code")
                    from .studio import handle
                    return self.send(200, handle(data))
                if parsed.path == "/api/preload":
                    from src.application.auto import preload
                    model = data.get("model")
                    if not isinstance(model, str) or not model:
                        raise ValueError("Select a model to load.")
                    job_id = self.server.jobs.submit(preload, self.server.workspace, model)
                    return self.send(202, {"job_id": job_id})
                if parsed.path == "/api/discard":
                    self.server.jobs.discard(str(data.get("id")))
                    return self.send(200, {"discarded": True})
                if parsed.path == "/api/cancel":
                    return self.send(200, {"accepted": self.server.jobs.cancel(str(data.get("id")))})
                if parsed.path == "/api/connections/launch":
                    self.tool_permission("launch")
                    app_id, url = data.get("app_id"), data.get("url")
                    if not isinstance(app_id, str) or (url is not None and not isinstance(url, str)):
                        raise ValueError("Choose a supported application and valid URL.")
                    return self.send(200, self.server.workspace.connections.launch(app_id, url))
                if parsed.path == "/api/connections/whatsapp/draft":
                    self.tool_permission("launch")
                    from src.application.connections import whatsapp_draft

                    return self.send(200, whatsapp_draft(data.get("phone"), data.get("message")))
                if parsed.path == "/api/calculate":
                    from src.application.calculator import run_calculation

                    return self.send(200, run_calculation(data.get("source")))
                if parsed.path == "/api/artifacts":
                    artifact_id = data.get("artifact_id")
                    metadata = {}
                    if artifact_id:
                        old = self.server.workspace.artifacts.get(artifact_id)
                        metadata = dict(old["metadata"], verification=None, citation_audit=None,
                                        edited_not_reverified=True)
                    item = self.server.workspace.artifacts.save(
                        data.get("title"), data.get("content"), metadata=metadata, artifact_id=artifact_id,
                        expected_revision=data.get("expected_revision"))
                    return self.send(200, item)
                if parsed.path == "/api/delete":
                    doc_id = data.get("document_id")
                    if not isinstance(doc_id, str) or len(doc_id) != 64:
                        raise ValueError("Invalid document ID.")
                    job_id = self.server.jobs.submit(self.server.workspace.delete, doc_id)
                else:
                    question, ids = data.get("question"), data.get("document_ids")
                    verify, model = data.get("verify", True), data.get("model")
                    retrieval = data.get("retrieval", "hybrid")
                    if not isinstance(question, str) or not 1 <= len(question.strip()) <= 2000:
                        raise ValueError("Enter a question between 1 and 2,000 characters.")
                    priority = data.get("priority", "normal")
                    if priority not in ("low", "normal", "high"):
                        raise ValueError("Invalid queue priority.")
                    request_id = data.get("request_id")
                    if request_id is not None and (not isinstance(request_id, str) or uuid.UUID(request_id).hex != request_id):
                        raise ValueError("Invalid request ID.")
                    if parsed.path == "/api/vision":
                        from .vision import analyze, validate
                        images = validate(data)
                        if not isinstance(model, str) or not model or len(model) > 200:
                            raise ValueError("Choose a vision response model.")
                        job_id = self.server.jobs.submit(analyze, self.server.workspace, question.strip(),
                                                         images, data["vision_mode"], model, request_id=request_id, priority=priority)
                        return self.send(202, {"job_id": job_id})
                    task_type = data.get("task", "auto")
                    learning = getattr(self.server, "learning", None)
                    if learning and learning.running and learning.activity == "training" and task_type not in ("math", "dictionary", "app", "sources"):
                        raise AppError("Local training is running. Stop or finish it before starting model inference.")
                    code_task = False
                    if parsed.path == "/api/tasks":
                        from src.application.tasks import resolve_task

                        if task_type == "web":
                            self.tool_permission("web")
                            from .web_research import research
                            if data.get("offline_only") is True:
                                raise ValueError("Offline-only mode is enabled. Turn it off to use Web research.")
                            if not isinstance(model, str) or len(model) > 200:
                                raise ValueError("Select a local synthesis model.")
                            job_id = self.server.jobs.submit(research, self.server.workspace, question.strip(),
                                model, data.get("economy") is True, request_id=request_id, priority=priority)
                            return self.send(202, {"job_id": job_id})
                        if task_type == "math":
                            from . import symbolic
                            from .assistant_tools import direct_answer
                            math_request = symbolic.requested(question.strip())
                            if math_request:
                                job_id = self.server.jobs.submit(symbolic.answer, math_request, quick=True,
                                                                 request_id=request_id, priority=priority)
                            else:
                                simple = direct_answer(question.strip())
                                if not simple or simple.get("model_name") != "Local calculator":
                                    raise ValueError("Use arithmetic, or a symbolic command such as solve x^2 = 4.")
                                job_id = self.server.jobs.submit(lambda: simple, quick=True, request_id=request_id, priority=priority)
                            return self.send(202, {"job_id": job_id})
                        if task_type == "dictionary":
                            from src.application.dictionary import result
                            job_id = self.server.jobs.submit(result, question.strip(), quick=True, request_id=request_id, priority=priority)
                            return self.send(202, {"job_id": job_id})
                        if task_type == "wikipedia":
                            if not isinstance(model, str) or not model:
                                raise ValueError("Select a local model for offline Wikipedia.")
                            job_id = self.server.jobs.submit(self.server.workspace.knowledge.answer,
                                self.server.workspace, question.strip(), model, request_id=request_id, priority=priority)
                            return self.send(202, {"job_id": job_id})
                        if task_type == "general":
                            from src.application.general import chat, messages
                            from .assistant_tools import add_context, direct_answer
                            raw_turns = messages(question.strip(), data.get("history", []))
                            instructions = data.get("instructions", "")
                            if not isinstance(instructions, str) or len(instructions) > 1200:
                                raise ValueError("Limit project instructions to 1,200 characters.")
                            if instructions.strip():
                                raw_turns[0]["content"] += (
                                    "\nUser preferences for this project, subject to the current request: "
                                    + instructions.strip())
                            turns = add_context(raw_turns, data)
                            bank = data.get("note_bank", "")
                            if not isinstance(bank, str) or len(bank) > 12000:
                                raise ValueError("Invalid note bank.")
                            if not isinstance(model, str) or not model or len(model) > 200:
                                raise ValueError("Select a local chat model.")
                            from src.application.dictionary import INDEX, requested_term, context_term
                            fast = INDEX.is_file() and bool(requested_term(question)) and not context_term(question)
                            depth = data.get("depth", "instant")
                            if depth not in ("instant", "thinking", "agents", "adaptive"):
                                raise ValueError("Unknown response mode.")
                            if depth in ("thinking", "agents", "adaptive") and (model == "atlas-personal" or data.get("mode") == "compare"):
                                raise ValueError("For Thinking or Agents, select a single Ollama model or ATLAS Auto.")
                            from . import symbolic
                            from .tasks import resolve_task
                            if question.strip().lower().startswith(("open ", "launch ", "please open ", "please launch ")) and resolve_task(question.strip(), "auto") == "app":
                                prepared = self.server.workspace.connections.plan(question.strip())
                                job_id = self.server.jobs.submit(lambda: prepared, quick=True, request_id=request_id, priority=priority)
                                return self.send(202, {"job_id":job_id})
                            from .computer import reminder_plan
                            prepared_reminder = reminder_plan(question.strip())
                            if prepared_reminder:
                                job_id = self.server.jobs.submit(lambda: prepared_reminder, quick=True, request_id=request_id, priority=priority)
                                return self.send(202, {"job_id":job_id})
                            math_request = symbolic.requested(question.strip())
                            if depth == "agents":
                                from .agents import run, validate
                                role = data.get("agent_role", "auto")
                                doc_ids = validate(role, data.get("document_ids", []))
                                context = {k: data[k] for k in ("memory", "recap") if k in data}
                                agent_turns = raw_turns if bank else turns
                                job_id = self.server.jobs.submit(run, self.server.workspace, question.strip(), model,
                                    agent_turns, role, doc_ids, data.get("economy") is True, bank, context,
                                    request_id=request_id, priority=priority)
                                return self.send(202, {"job_id": job_id})
                            if math_request:
                                job_id = self.server.jobs.submit(symbolic.answer, math_request, quick=True,
                                                                 request_id=request_id, priority=priority)
                                return self.send(202, {"job_id": job_id})
                            direct = direct_answer(question.strip())
                            if direct:
                                job_id = self.server.jobs.submit(lambda: direct, quick=True, request_id=request_id, priority=priority)
                                return self.send(202, {"job_id": job_id})
                            if model == "atlas-personal" and not fast:
                                job_id = self.server.jobs.submit(self.server.learning.generate, turns, request_id=request_id, priority=priority)
                                return self.send(202, {"job_id":job_id})
                            args = [self.server.workspace, question.strip(), model, turns]
                            if data.get("mode") == "compare" and not fast:
                                from src.application.general import compare_chat
                                advanced = data.get("large_model")
                                if advanced is not None and not isinstance(advanced, str):
                                    raise ValueError("Invalid advanced model.")
                                args.append(advanced)
                                chat = compare_chat
                            elif bank and not fast and not data.get("project"):
                                from .assistant_tools import contextual_chat
                                chat = contextual_chat
                                args = [self.server.workspace, question.strip(), model, raw_turns,
                                        data.get("economy") is True, depth, bank,
                                        {k: data[k] for k in ("memory", "recap") if k in data}]
                            elif depth in ("thinking", "adaptive") or data.get("economy") is True:
                                args.extend([data.get("economy") is True, depth])
                            job_id = self.server.jobs.submit(chat, *args, quick=fast, request_id=request_id, priority=priority)
                            return self.send(202, {"job_id": job_id})
                        if task_type == "sources":
                            from .assistant_tools import source_answer
                            if not isinstance(ids, list) or not 1 <= len(ids) <= 20 or not all(
                                    isinstance(i, str) and len(i) == 64 for i in ids):
                                raise ValueError("Select indexed documents.")
                            job_id = self.server.jobs.submit(source_answer, self.server.workspace, question.strip(),
                                                             ids, "hybrid", request_id=request_id, priority=priority)
                            return self.send(202, {"job_id": job_id})
                        task_type = resolve_task(question.strip(), task_type)
                        code_task = task_type in {"code", "edit", "app"}
                    if (
                        not isinstance(ids, list)
                        or not (0 if code_task else 1) <= len(ids) <= 20
                        or not all(isinstance(i, str) and len(i) == 64 for i in ids)
                    ):
                        raise ValueError("Select between 1 and 20 indexed documents.")
                    if not isinstance(verify, bool) or not isinstance(model, str) or len(model) > 200:
                        raise ValueError("Select a local model and a valid verification setting.")
                    if retrieval not in {"hybrid", "adaptive", "advanced"}:
                        raise ValueError("Unknown retrieval mode.")
                    if data.get("research") is True and task_type == "qa":
                        retrieval, verify = "advanced", True
                    mode = data.get("mode", "single")
                    large = data.get("large_model")
                    if mode not in {"single", "auto", "review", "compare"}:
                        raise ValueError("Unknown model mode.")
                    if large is not None and (not isinstance(large, str) or len(large) > 200):
                        raise ValueError("Invalid advanced model.")
                    args = [question.strip(), list(dict.fromkeys(ids)), verify, model, retrieval]
                    if mode != "single":
                        args.extend([mode, large])
                    if parsed.path == "/api/tasks":
                        args = [question.strip(), list(dict.fromkeys(ids)), verify, model, retrieval,
                                mode, large, task_type]
                        if task_type == "edit":
                            artifact_id = data.get("artifact_id")
                            revision = data.get("expected_revision")
                            if not isinstance(artifact_id, str) or type(revision) is not int or revision < 1:
                                raise ValueError("Load a saved output and choose a valid revision before AI editing.")
                            args.extend([artifact_id, revision])
                        if model == "atlas-auto" and task_type != "app":
                            from src.application.auto import routed_task
                            job_id = self.server.jobs.submit(routed_task, self.server.workspace, *args, request_id=request_id, priority=priority)
                        else:
                            job_id = self.server.jobs.submit(self.server.workspace.perform_task, *args, request_id=request_id, priority=priority)
                    else:
                        job_id = self.server.jobs.submit(self.server.workspace.ask, *args, priority=priority)
            return self.send(202, {"job_id": job_id})
        except PermissionError as exc:
            return self.send(403, {"error":str(exc)})
        except AppError as exc:
            return self.send(429, {"error": str(exc)})
        except (ValueError, TypeError, UnicodeDecodeError) as exc:
            return self.send(400, {"error": str(exc)})
        except Exception:
            LOG.exception("POST failed")
            return self.send(500, {"error": "Request failed. See the server terminal."})


def main():
    parser = argparse.ArgumentParser(description="Run the local ATLAS application")
    parser.add_argument("--port", type=int, default=8765)
    parser.add_argument("--state-dir", type=Path, default=ROOT / ".aeg_workspace")
    args = parser.parse_args()
    os.umask(0o077)
    logging.basicConfig(level=logging.INFO)
    def terminate(signum, frame):
        raise KeyboardInterrupt
    signal.signal(signal.SIGTERM, terminate)
    server = AppServer(("127.0.0.1", args.port), Workspace(args.state_dir))
    print(f"ATLAS running at http://127.0.0.1:{server.server_port}", flush=True)
    try:
        server.serve_forever()
    except KeyboardInterrupt:
        pass
    finally:
        server.server_close()


if __name__ == "__main__":
    main()
