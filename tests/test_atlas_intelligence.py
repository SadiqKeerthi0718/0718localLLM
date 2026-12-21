from types import SimpleNamespace
import threading

import numpy as np
import pytest

from src.application import auto, general
from src.application.assistant_tools import semantic_notes
from src.application.server import Jobs
from src.application.service import AppError

MODELS = [auto.INSTRUCT_MODEL, auto.SMALL, auto.LARGE]
STATS = dict(low_ram=False, low_battery=False, thermal=False)


@pytest.mark.parametrize("prompt,depth,limit,expected", [
    ("Fix my grammar", "instant", None, auto.INSTRUCT_MODEL),
    ("Differentiate this", "instant", None, auto.LARGE),
    ("Hello", "thinking", None, auto.LARGE),
    ("Prove this", "thinking", "low_ram", auto.INSTRUCT_MODEL),
    ("Prove this", "thinking", "low_battery", auto.INSTRUCT_MODEL),
    ("Prove this", "instant", "thermal", auto.INSTRUCT_MODEL),
])
def test_plan(prompt, depth, limit, expected):
    stats = dict(STATS)
    if limit:
        stats[limit] = True
    assert auto.plan(prompt, MODELS, False, depth, stats)[0] == expected


def test_rate_threshold():
    samples = {auto.SMALL: [41, 40], auto.INSTRUCT_MODEL: [30, 31, 32]}
    assert auto.fastest_compact(MODELS, samples) is None
    samples[auto.SMALL].append(39)
    assert auto.fastest_compact(MODELS, samples) == auto.SMALL


@pytest.fixture
def workspace(monkeypatch):
    monkeypatch.setattr(auto, "resources", lambda: STATS)
    return SimpleNamespace(health=lambda: {"models": MODELS})


def test_manual_model_does_not_fall_back(workspace, monkeypatch):
    tried = []
    def generate(ws, model, *args):
        tried.append(model)
        if model == auto.INSTRUCT_MODEL:
            raise AppError("offline")
        return {"answer": "Hello"}
    monkeypatch.setattr(general, "generate", generate)
    with pytest.raises(AppError):
        general.chat(workspace, "hello", auto.INSTRUCT_MODEL, [])
    assert tried == [auto.INSTRUCT_MODEL]
    assert general.chat(workspace, "hello", "atlas-auto", [])["answer"] == "Hello"
    assert tried[-1] == auto.SMALL


@pytest.mark.parametrize("fail", [True, False])
def test_review(workspace, monkeypatch, fail):
    calls = []
    def generate(ws, model, turns, *args):
        calls.append(turns)
        if fail and len(calls) > 1:
            raise AppError("offline")
        return {"answer": str(len(calls)), "is_truncated": False}
    monkeypatch.setattr(general, "generate", generate)
    reply = general.chat(workspace, "hello", "atlas-auto", general.messages("hello", []), depth="thinking")
    assert len(calls) == 2
    assert calls[1][-2]["content"] == "1"
    assert reply["answer"] == ("1" if fail else "2")


def test_semantic_notes():
    encoder = SimpleNamespace(embed_batch=lambda lines: np.array([[1,0],[0,1],[1,0]]))
    ws = SimpleNamespace(_corpus_lock=threading.Lock(), embedder=encoder)
    notes = semantic_notes(ws, "my pet", "* Be concise\nI use Java\nMy cat is Mimi", "")
    assert notes == "* Be concise\nMy cat is Mimi"


def test_indexing_is_independent_and_temporary_jobs_are_erased():
    jobs = Jobs()
    gate = threading.Event()
    try:
        indexing = jobs.submit(gate.wait, 5, indexing=True)
        chat = jobs.submit(lambda: "temporary")
        jobs.pool.shutdown(wait=True)
        assert jobs.get(chat)["result"] == "temporary"
        assert jobs.get(indexing)["status"] != "done"
        jobs.discard(chat)
        assert jobs.get(chat) is None
        jobs.discard(indexing)
    finally:
        gate.set()
        jobs.indexer.shutdown(wait=True)
        jobs.quick.shutdown(wait=True)
    assert jobs.get(indexing) is None
