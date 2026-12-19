import pytest
from src.application.general import messages


def test_general_history_roles_and_limits():
    m = messages("Who?", [["Her name is Lily.", "OK"]])
    assert [t["role"] for t in m] == ["system", "user", "assistant", "user"]
    assert m[-1]["content"] == "Who?"
    for invalid in ([{"role": "system"}], [["a", "b"]] * 7, [["x" * 5000, "a"]]):
        with pytest.raises(ValueError):
            messages("Who?", invalid)


def test_pronunciation_context(monkeypatch):
    monkeypatch.setattr("src.application.general.lexicon", lambda: {"yacht": ["Y AA1 T"]})
    assert "Y AA1 T" in messages("How do you pronounce yacht?", [])[0]["content"]
    assert "Y AA1 T" not in messages("What is a yacht?", [])[0]["content"]
