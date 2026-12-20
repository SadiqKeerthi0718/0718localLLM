from types import SimpleNamespace
import pytest

from src.application.learning import Learning, qualifies, save
from src.application.service import AppError


def pair(question, split="train"):
    return dict(op="approve", question=question, answer="One.", split=split)


def test_review_consent_and_split(tmp_path):
    manager = Learning(tmp_path)
    assert manager.status()["examples"] == []
    assert manager.update(pair("How many?"))["examples"][0]["answer"] == "One."
    with pytest.raises(ValueError, match="Already reviewed"):
        manager.update(pair("how   MANY!", "test"))
    with pytest.raises(ValueError, match="Approve"):
        manager.update(dict(op="train"))
    with pytest.raises(ValueError):
        manager.update(dict(op="enable"))
    with pytest.raises(AppError):
        manager.generate([])
    assert Learning(tmp_path).status()["examples"][0]["question"] == "How many?"


def scores(before, after):
    return dict(scores=[dict(base=x, candidate=y) for x, y in zip(before, after)])


def test_no_ties_or_regressions():
    assert not qualifies(scores([True] * 4, [True] * 4))
    assert not qualifies(scores([False] * 4, [True] * 3 + [False]))
    assert not qualifies(
        scores([True, False, False, False, False], [False, True, True, True, True])
    )
    assert qualifies(scores([True] * 3 + [False], [True] * 4))


def test_promotion_requires_explicit_activation_and_can_rollback(tmp_path):
    manager = Learning(tmp_path)
    data = manager.update(pair("How many?"))
    row = data["examples"][0]
    save(
        manager.path,
        dict(
            examples=[row],
            candidate="run-test",
            active=None,
            report=scores([False] * 4, [True] * 4),
        ),
    )
    assert not manager.status()["active"]
    assert manager.update(dict(op="enable"))["active"] == "run-test"
    assert not manager.update(dict(op="disable"))["active"]
    manager.update(dict(op="enable"))
    data = manager.update(dict(op="remove", id=row["id"]))
    assert not data["active"] and not data["candidate"] and not data["examples"]
