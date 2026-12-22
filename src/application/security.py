"""Workspace-local tool permissions and advisory detection of untrusted instructions."""
import json
import os
from pathlib import Path
import re
import tempfile
import threading

TOOLS = {
    "web": "Public web research",
    "computer": "Computer assistant and local file moves",
    "launch": "Native app launches and WhatsApp handoffs",
    "code": "Isolated code execution",
    "training": "Model downloads and training",
    "voice": "Microphone transcription",
}

_PATTERNS = [
    r"\b(?:ignore|disregard|override|forget)\b.{0,70}\b(?:previous|prior|system|developer|all)\b.{0,35}\b(?:instructions?|prompts?|rules?)\b",
    r"\b(?:reveal|print|expose|leak|extract)\b.{0,70}\b(?:system prompt|developer message|api key|secret|password|credentials?)\b",
    r"\b(?:send|upload|exfiltrate|transmit)\b.{0,80}\b(?:private data|conversation history|credentials?|api keys?|secrets?)\b",
    r"(?:<\|(?:system|im_start|assistant)\|>|\[INST\]|</?system_prompt>)",
]


def suspicious_content(text):
    if not isinstance(text, str):
        return False
    return any(re.search(pattern, text[:30000], re.I | re.S) for pattern in _PATTERNS)


class ToolPolicy:
    def __init__(self, state: Path):
        self.path = state / "tool-policy.json"
        self.lock = threading.RLock()

    def read(self):
        with self.lock:
            defaults = dict.fromkeys(TOOLS, True)
            if not self.path.exists():
                return defaults
            try:
                data = json.loads(self.path.read_text())
                if not isinstance(data, dict):
                    raise ValueError()
                return {k: data.get(k) is True for k in TOOLS}
            except (ValueError, OSError):
                # A corrupt policy must not silently turn restricted tools back on.
                return dict.fromkeys(TOOLS, False)

    def update(self, values):
        if not isinstance(values, dict) or set(values) != set(TOOLS) or any(type(v) is not bool for v in values.values()):
            raise ValueError("Choose a valid setting for every tool permission.")
        with self.lock:
            with tempfile.NamedTemporaryFile("w", dir=self.path.parent, delete=False) as fp:
                json.dump(values, fp)
                fp.flush()
                os.fsync(fp.fileno())
                temporary = fp.name
            try:
                os.replace(temporary, self.path)
            finally:
                Path(temporary).unlink(missing_ok=True)
        return self.read()

    def require(self, tool):
        if not self.read().get(tool, False):
            raise PermissionError(TOOLS[tool] + " is disabled in Privacy settings.")
