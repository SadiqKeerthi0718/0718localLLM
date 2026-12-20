"""Offline regression tests. No running Ollama, microphone or weights required."""
import io
import subprocess
import sys
import threading

import pytest

from src.application import voice
from src.application.live import Stream, current
from src.application.server import Jobs
from src.application.service import AppError


@pytest.mark.parametrize("line", [b'{"response":"partial"}', b'bad json', b'{"error":"busy"}'])
def test_broken_stream_is_never_success(line):
    with pytest.raises((ValueError, OSError)):
        Stream().read(io.BytesIO(line))


def test_preview_hides_reasoning_and_joins_chunks():
    stream = Stream()

    def frames():
        yield b'{"message":{"content":"<think>secret"}}'
        assert stream.preview == ""
        yield b'{"message":{"content":"</think>Hello"}}'
        assert stream.preview == "Hello"
        yield b'{"message":{"content":"!"},"done":true}'

    assert stream.read(frames(), chat=True)["message"]["content"].endswith("Hello!")
    assert stream.preview == "Hello!"


def test_cancel_and_recover():
    jobs = Jobs()
    started = threading.Event()
    ran = threading.Event()

    def block():
        started.set()
        assert current.get().cancelled.wait(3)
        current.get().check()

    with jobs.pool:
        running = jobs.submit(block)
        assert started.wait(2)
        queued = jobs.submit(ran.set)
        assert jobs.cancel(queued)
        assert jobs.cancel(running)
        failed = jobs.submit(lambda: Stream().read([]))
        recovered = jobs.submit(lambda: "OK")
    assert not ran.is_set()
    assert jobs.get(running)["status"] == jobs.get(queued)["status"] == "cancelled"
    assert jobs.get(failed)["status"] == "error"
    assert jobs.get(recovered)["result"] == "OK"
    assert not jobs.cancel(recovered)
    assert not jobs.streams


def test_offline_voice_failures(tmp_path, monkeypatch):
    monkeypatch.setattr(voice, "ROOT", tmp_path)
    monkeypatch.setattr(voice.shutil, "which", lambda _: sys.executable)
    with pytest.raises(AppError, match="Install"):
        voice.transcribe(bytes(8000))
    model = tmp_path / ".aeg_workspace/ggml-base.en.bin"
    model.parent.mkdir()
    model.touch()
    for size in (7999, 8001, 1440002):
        with pytest.raises(AppError, match="Record"):
            voice.transcribe(bytes(size))

    def timeout(*args, **kwargs):
        raise subprocess.TimeoutExpired("whisper", 60)

    monkeypatch.setattr(subprocess, "run", timeout)
    with pytest.raises(AppError, match="transcription failed"):
        voice.transcribe(bytes(8000))
    monkeypatch.setattr(subprocess, "run", lambda *a, **kw: subprocess.CompletedProcess([], 0, "[BLANK_AUDIO]"))
    with pytest.raises(AppError, match="No speech"):
        voice.transcribe(bytes(8000))
