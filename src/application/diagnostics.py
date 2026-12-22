"""Read-only local metrics. Never include message or file contents."""
import importlib.util
import shutil
from pathlib import Path
from collections import Counter
import psutil
from .service import ROOT


def report(server):
    base = ROOT / ".aeg_workspace"
    with server.jobs.lock:
        jobs = list(server.jobs.items.values())
        counts = Counter(job["status"] for job in jobs)
        samples = [j["result"] for j in jobs if isinstance(j.get("result"),dict) and j["result"].get("performance")]
    memory = psutil.virtual_memory()
    ollama = 0
    for process in psutil.process_iter(["name","memory_info"]):
        try:
            if (process.info["name"] or "").lower().startswith("ollama") and process.info["memory_info"]:
                ollama += process.info["memory_info"].rss
        except psutil.Error:
            continue
    health = server.workspace.health()
    from .auto import resources
    observations = getattr(server.workspace, "model_observations", None)
    loaded = server.workspace.loaded_models() if hasattr(server.workspace, "loaded_models") else []
    return dict(cpu=psutil.cpu_percent(), resources=resources(), online=health["ollama"], models=health["models"], jobs=counts, model_observations=observations.snapshot() if observations else {}, loaded_models=loaded,
                python_mib=round(psutil.Process().memory_info().rss/2**20), ollama_mib=round(ollama/2**20),
                available_gib=round(memory.available/2**30,1), total_gib=round(memory.total/2**30,1),
                free_disk_gib=round(shutil.disk_usage(ROOT).free/2**30,1),
                checks={"Dictionary": (base/"english.sqlite3").is_file(), "WordNet": (base/"wordnet.sqlite3").is_file(),
                        "Whisper": (base/"ggml-base.en.bin").is_file() and bool(shutil.which("whisper-cli") or
                                    (Path("/opt/homebrew/bin/whisper-cli")).is_file()),
                        "Python WASM": (base/"python.wasm").is_file() and bool(importlib.util.find_spec("wasmtime")),
                        "QuickJS": bool(importlib.util.find_spec("quickjs"))},
                samples=[{key:s.get(key) for key in ("model_name","tokens_per_second","context_window",
                                                     "prompt_tokens","load_seconds","prefill_seconds","performance")} for s in samples[-10:]])
