from types import SimpleNamespace
import threading

import numpy as np
import pytest

from src.application import agents, general, memory_search, symbolic
from src.application.live import Stream, current, Cancelled
from tests.test_application import request, poll, server


@pytest.mark.parametrize("question,expected", [
    ("solve x^2 = 4", "x = -2, x = 2"),
    ("differentiate x^3", "3*x**2"),
    ("integrate sin(x)", "-cos(x)"),
    ("factor x^2 - 1", "(x - 1)*(x + 1)"),
    ("expand (x+1)^2", "x**2 + 2*x + 1"),
    ("differentiate y^3 with respect to y", "3*y**2"),
])
def test_symbolic_exact_results(question, expected):
    result = symbolic.solve(symbolic.requested(question))
    assert result["result"] == expected
    assert result["steps"]


@pytest.mark.parametrize("expression", [
    "__import__('os').system('whoami')", "x.__class__", "x^100000",
    "((x^12)^12)^12", "1/0", "x/x=1",
])
def test_restricted_symbolic_invalid_expression(expression):
    operation = "solve" if "=" in expression else "simplify"
    with pytest.raises(ValueError):
        symbolic.solve({"operation": operation, "expression": expression, "variable": "x"})


def test_math_http_offline_and_agents_math(server):
    result = request(server, "/api/tasks", {"question":"solve x^2 = 4", "task":"math", "model":""})
    assert result[0] == 202
    job = poll(server, result[1]["job_id"])
    assert job["result"]["model_name"] == "ATLAS Math"
    assert "x = -2" in job["result"]["answer"]
    response = request(server, "/api/tasks", {"question":"differentiate x^3", "task":"general",
                         "model":"atlas-auto", "depth":"agents", "agent_role":"auto", "document_ids":[]})
    assert response[0] == 202
    job = poll(server, response[1]["job_id"])
    assert job["result"]["agent_workflow"]["role"] == "math"
    assert "3*x**2" in job["result"]["answer"]


@pytest.mark.parametrize("question,role", [
    ("Debug my Python function","coding"), ("Research recent literature","research"),
    ("Check this claim","verification"), ("Make a schedule","planning"), ("Solve a logic equation","math"),
])
def test_automatic_agent_roles(question, role):
    assert agents.choose_role(question, "auto", []) == role


def test_coding_agent_review_and_syntax(monkeypatch):
    def response(workspace, question, model, turns, economy, depth):
        assert depth == "thinking"
        assert "Specialist task" in turns[0]["content"]
        return {"answer":"```python\ndef bad(\n```","task_type":"general","model_name":"test",
                "reliability":{"review":"completed","reviewer":"test","status":"reviewed","flags":[]}}
    monkeypatch.setattr(general, "chat", response)
    result=agents.run(object(),"Debug Python","test",general.messages("Debug Python",[]),"coding",[])
    assert result["reliability"]["status"] == "needs_attention"
    assert "syntax" in result["reliability"]["flags"][0]
    assert result["agent_workflow"]["steps"][-1]["status"] == "needs attention"


def test_document_agent_requires_source_and_uses_claim_checks():
    turns = general.messages("Summarize PDF",[])
    result=agents.run(object(),"Summarize PDF","test",turns,"document",[])
    assert result["agent_workflow"]["steps"][-1]["status"] == "needs input"
    def ask(question, ids, verify, model, retrieval, task):
        assert verify and ids == ["a"*64] and retrieval == "adaptive" and task == "qa"
        return {"answer":"Document answer", "task_type":"qa", "verification":{"claim_count":1}}
    result=agents.run(SimpleNamespace(ask=ask),"Summarize PDF","test",turns,"document",["a"*64])
    assert result["agent_workflow"]["steps"][-1]["status"] == "completed"


def test_agent_cancellation_and_validation():
    stream=Stream()
    stream.stop()
    token=current.set(stream)
    try:
        with pytest.raises(Cancelled):
            agents.run(object(),"Solve x^2 = 4","test",general.messages("Solve x^2 = 4",[]),"auto",[])
    finally:
        current.reset(token)
    with pytest.raises(ValueError):
        agents.validate("magic",[])
    with pytest.raises(ValueError):
        agents.validate("auto",["not-a-document"])


def test_semantic_memory_search_and_keyword_fallback():
    ws=SimpleNamespace(_corpus_lock=threading.Lock(),
                       embedder=SimpleNamespace(embed_batch=lambda text: np.array([[1,0],[1,0],[0,1]])))
    result=memory_search.rank(ws,"automobile",["car maintenance","flower garden"])
    assert result["engine"] == "semantic + keyword"
    assert result["matches"][0]["index"] == 0
    def unavailable(text):
        raise RuntimeError("offline")
    ws.embedder=SimpleNamespace(embed_batch=unavailable)
    result=memory_search.rank(ws,"garden",["car maintenance","flower garden"])
    assert result == {"engine":"keyword","matches":[{"index":1,"score":1.0}]}
    with pytest.raises(ValueError):
        memory_search.validate("search", ["x"*701])
