from types import SimpleNamespace
import threading
import time

import pytest

from src.application import auto, general
from src.application.live import Stream
from src.application.reliability import ModelObservations, assessment, prefer_healthy
from src.application.server import Jobs
from src.application.service import AppError


MODELS = [auto.INSTRUCT_MODEL, auto.SMALL, auto.LARGE]


def test_model_observations_need_evidence_and_votes_are_replaceable():
    stats = ModelObservations()
    for _ in range(3):
        stats.record(auto.INSTRUCT_MODEL, False)
        stats.record(auto.SMALL, True, 40)
    assert prefer_healthy(auto.INSTRUCT_MODEL, MODELS[:2], stats.snapshot())[0] == auto.INSTRUCT_MODEL
    stats.record(auto.INSTRUCT_MODEL, False)
    assert prefer_healthy(auto.INSTRUCT_MODEL, MODELS[:2], stats.snapshot())[0] == auto.SMALL
    key = 'a' * 32
    stats.feedback(key, auto.SMALL, 1)
    stats.feedback(key, auto.SMALL, -1)
    assert stats.snapshot()[auto.SMALL]["feedback"] == 1
    assert stats.snapshot()[auto.SMALL]["helpful"] == 0
    stats.feedback(key, auto.SMALL, 0)
    assert stats.snapshot()[auto.SMALL]["feedback"] == 0
    with pytest.raises(ValueError):
        stats.feedback(key, auto.SMALL, True)


def test_auto_cross_model_review_and_failed_repair(monkeypatch):
    monkeypatch.setattr(auto, "resources", lambda: dict(low_ram=False, low_battery=False, thermal=False))
    ws = SimpleNamespace(health=lambda: {"models": MODELS}, model_observations=ModelObservations())
    calls = []

    def generate(workspace, model, turns, *args):
        calls.append(model)
        if len(calls) == 1:
            return {"answer": "Draft", "is_truncated": True, "model_name": model}
        return {"answer": "Completed", "is_truncated": False, "model_name": model}

    monkeypatch.setattr(general, "generate", generate)
    reply = general.chat(ws, "Hello", "atlas-auto", general.messages("Hello", []))
    assert calls == [auto.INSTRUCT_MODEL, auto.LARGE]
    assert reply["answer"] == "Completed"
    assert reply["reliability"]["status"] == "reviewed"
    assert reply["reliability"]["reviewer"] == auto.LARGE
    assert ws.model_observations.snapshot()[auto.INSTRUCT_MODEL]["failures"] == 1

    def fail(workspace, model, turns, *args):
        if len(turns) > 2:
            raise AppError("review unavailable")
        return {"answer": "Draft", "is_truncated": True, "model_name": model}

    monkeypatch.setattr(general, "generate", fail)
    reply = general.chat(ws, "Hello", auto.SMALL, general.messages("Hello", []))
    assert reply["answer"] == "Draft"
    assert reply["reliability"]["status"] == "needs_attention"
    assert reply["reliability"]["review"] == "unavailable"


def test_inference_priority_preserves_fifo_for_equal_rank():
    jobs = Jobs()
    gate = threading.Event()
    started = threading.Event()
    order = []
    def block():
        started.set()
        gate.wait(3)
    try:
        jobs.submit(block)
        assert started.wait(2)
        low = jobs.submit(lambda: order.append("low"), priority="low")
        high = jobs.submit(lambda: order.append("high"), priority="high")
        normal = jobs.submit(lambda: order.append("normal"), priority="normal")
        gate.set()
        jobs.pool.shutdown(wait=True)
        assert order == ["high", "normal", "low"]
        assert jobs.get(high)["queue_seconds"] >= 0
        assert jobs.get(normal)["status"] == jobs.get(low)["status"] == "done"
    finally:
        gate.set()
        jobs.pool.shutdown(wait=True)
        jobs.quick.shutdown()
        jobs.indexer.shutdown()


def test_stream_deadline_cannot_report_success():
    def replies():
        time.sleep(.04)
        yield b'{"response":"late","done":true}'
    with pytest.raises(TimeoutError):
        Stream().read(replies(), deadline_seconds=.01)


def test_document_reliability_exposes_claim_failures():
    result = {"answer": "A claim", "verification": {"claim_count": 2,
               "verdict_counts": {"supported": 1, "not_enough_info": 1}}}
    check = assessment(result)
    assert check["status"] == "needs_attention"
    assert "not enough info" in check["flags"][0]


def test_repeated_prior_answer_is_not_silently_accepted(monkeypatch):
    monkeypatch.setattr(auto, "resources", lambda: dict(low_ram=False, low_battery=False, thermal=False))
    ws = SimpleNamespace(health=lambda: {"models": MODELS})
    calls = []
    def generate(workspace, model, turns, *args):
        calls.append(turns)
        return {"answer": "READY", "is_truncated": False, "model_name": model}
    monkeypatch.setattr(general, "generate", generate)
    question = "What is the capital of France?"
    turns = general.messages(question, [["Say READY", "READY"]])
    result = general.chat(ws, question, auto.INSTRUCT_MODEL, turns)
    assert len(calls) == 2
    assert question in calls[1][-1]["content"]
    assert result["reliability"]["status"] == "needs_attention"
    assert "earlier response" in result["reliability"]["flags"][0]
