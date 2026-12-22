"""Deterministic routing and concurrency checks without installed models."""
from types import SimpleNamespace
import threading

import pytest

from src.application.auto import choose, routed_task, INSTRUCT_MODEL, SMALL, LARGE
from src.application.server import Jobs
from src.application.service import AppError

MODELS = [SMALL, LARGE, INSTRUCT_MODEL]


@pytest.mark.parametrize("text,task,expected", [
    ("Hello", "general", INSTRUCT_MODEL),
    ("prove this identity", "general", LARGE),
    ("debug my algorithm", "general", LARGE),
    ("solve this equation", "general", SMALL),
    ("Build a form", "code", LARGE),
    ("Outline this", "summary", SMALL),
])
def test_auto(text, task, expected, monkeypatch):
    import psutil
    monkeypatch.setattr(psutil, "virtual_memory", lambda: SimpleNamespace(available=8 * 1024**3))
    assert choose(text, task, MODELS)[0] == expected
    assert choose(text, task, ["other"])[0] == "other"
    with pytest.raises(AppError):
        choose(text, task, [])


def test_auto_compare_uses_different_models():
    workspace = SimpleNamespace(health=lambda: {"models": MODELS},
                                perform_task=lambda *args: {"models": [args[3], args[6]]})
    result = routed_task(workspace, "Compare outputs", [], True, "atlas-auto", "hybrid", "compare", None, "qa")
    assert result["models"] == [INSTRUCT_MODEL, LARGE]


def test_duplicate_submit_and_quick_lane():
    jobs = Jobs()
    gate = threading.Event()
    try:
        first = jobs.submit(gate.wait, 4, request_id="same")
        duplicate = jobs.submit(lambda: pytest.fail("duplicate execution"), request_id="same")
        assert first == duplicate
        fast = jobs.submit(lambda: "definition", quick=True)
        jobs.quick.shutdown(wait=True)
        assert jobs.get(fast)["result"] == "definition"
        assert jobs.get(first)["status"] != "done"
    finally:
        gate.set()
        jobs.pool.shutdown(wait=True)
        jobs.quick.shutdown(wait=True)
