"""Concurrent RSS samples for the service and local Ollama processes."""
from threading import Event, Thread
import psutil


class MemoryProbe:
    def __init__(self):
        self.stop = Event()
        self.worker = Thread(target=self.watch, daemon=True)
        self.peaks = dict(python=0, ollama=0, combined=0)
        self.samples = 0
        self.resident = None

    def sample(self):
        python = psutil.Process().memory_info().rss
        ollama = 0
        for process in psutil.process_iter(["name"]):
            if (process.info["name"] or "").lower().startswith("ollama"):
                try:
                    ollama += process.memory_info().rss
                except psutil.Error:
                    continue
        for key, size in (("python", python), ("ollama", ollama), ("combined", python + ollama)):
            self.peaks[key] = max(size, self.peaks[key])
        if self.samples % 5 == 0:
            import json
            import urllib.request
            try:
                with urllib.request.urlopen("http://127.0.0.1:11434/api/ps", timeout=.3) as response:
                    size = sum(m["size"] for m in json.load(response)["models"])
                    self.resident = max(self.resident or 0, size)
            except (OSError, ValueError, KeyError, TypeError):
                pass
        self.samples += 1

    def watch(self):
        while not self.stop.wait(.15):
            self.sample()

    def __enter__(self):
        self.sample()
        self.worker.start()
        return self

    def __exit__(self, *args):
        self.stop.set()
        self.worker.join()
        self.sample()

    def report(self):
        return dict(samples=self.samples, models=None if self.resident is None else round(self.resident / 1048576), **{k: round(v / 1048576, 1) for k, v in self.peaks.items()})
