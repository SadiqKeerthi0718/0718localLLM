"""Request-scoped Ollama streaming and cooperative cancellation."""
from contextvars import ContextVar
import json
import re
import socket
import threading
import time

current = ContextVar("live_generation", default=None)


class Cancelled(Exception):
    pass


class Stream:
    def __init__(self):
        self.cancelled = threading.Event()
        self.response = None
        self.first_text = None
        self.preview = ""

    def stop(self):
        self.cancelled.set()
        try:
            self.response.fp.raw._sock.shutdown(socket.SHUT_RDWR)
        except (AttributeError, OSError, ValueError):
            pass

    def check(self):
        if self.cancelled.is_set():
            raise Cancelled()

    def read(self, response, chat=False, deadline_seconds=300):
        self.response = response
        self.preview = ""
        text = ""
        thinking = ""
        expired = threading.Event()
        def expire():
            expired.set()
            try:
                response.fp.raw._sock.shutdown(socket.SHUT_RDWR)
            except (AttributeError, OSError, ValueError):
                pass
        timer = threading.Timer(deadline_seconds, expire)
        timer.daemon = True
        timer.start()
        try:
            self.check()
            for line in response:
                self.check()
                if expired.is_set():
                    raise TimeoutError("Generation deadline exceeded")
                if not line.strip():
                    continue
                frame = json.loads(line)
                if not isinstance(frame, dict) or frame.get("error"):
                    raise ValueError("Invalid generation stream")
                part = frame.get("message", {}) if chat else frame
                text += part.get("content" if chat else "response", "")
                thinking += part.get("thinking", "")
                visible = text.rsplit("</think>", 1)[-1].split("<think>", 1)[0]
                self.preview = re.sub(r"<(?:t(?:h(?:i(?:n(?:k)?)?)?)?)?$", "", visible.rstrip())
                if self.preview and self.first_text is None:
                    self.first_text = time.monotonic()
                if frame.get("done") is True:
                    if chat:
                        frame["message"] = {"content": text}
                    else:
                        frame.update(response=text, thinking=thinking)
                    if expired.is_set():
                        raise TimeoutError("Generation deadline exceeded")
                    return frame
            raise OSError("Incomplete local response")
        finally:
            timer.cancel()
            self.response = None
            self.check()
