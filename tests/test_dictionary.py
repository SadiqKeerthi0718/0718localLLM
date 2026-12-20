import json

import pytest

from scripts.build_dictionary import build
from src.application import dictionary, general
from src.application.service import AppError


@pytest.fixture
def indexed(tmp_path, monkeypatch):
    target = tmp_path / "english.sqlite3"
    monkeypatch.setattr(dictionary, "INDEX", target)

    def row(lang, gloss):
        return json.dumps(dict(lang_code=lang, word="break the ice", pos="verb",
                               sounds=[{"ipa": "/test/"}],
                               senses=[dict(glosses=[gloss], tags=["idiomatic"],
                                            examples=[dict(type="example", text="We broke the ice.")])])).encode()

    build([row("de", "FOREIGN"), row("en", "Start a conversation.")] +
          [row("en", str(i)) for i in range(7)], target)
    return target


@pytest.mark.parametrize("prompt", [
    "What does “break the ice” mean?",
    "Please define break the ice.",
    "What’s the meaning of the phrase break the ice?",
    "break the ice meaning in English",
    "/dict break the ice",
])
def test_general_uses_dictionary_without_ollama(indexed, prompt):
    response = general.chat(None, prompt, "", [])
    assert "Start a conversation." in response["answer"]
    assert "/test/" in response["answer"]
    assert "We broke the ice." in response["answer"]
    assert "FOREIGN" not in response["answer"]
    assert len(response["extra_senses"]) == 2


def test_case_spaces_unknown_and_missing(indexed):
    assert dictionary.lookup("BREAK  the Ice")
    assert "No exact" in dictionary.result("x' OR 1=1 --")["answer"]
    indexed.unlink()
    with pytest.raises(AppError, match="unavailable"):
        dictionary.lookup("break the ice")


def test_failed_rebuild_preserves_index(indexed):
    with pytest.raises(ValueError):
        build([b'{"lang_code":"en"'], indexed)
    assert dictionary.lookup("break the ice")


def test_normal_conversation():
    assert not dictionary.requested_term("What does it mean?")
    assert not dictionary.requested_term("Define a function that sorts a list")
    assert not dictionary.requested_term("Write a story about an ice rink")
    assert dictionary.context_term("What does 'bank' mean in this sentence?") == "bank"


def test_sentence_clues_can_surface_a_later_sense(indexed):
    rows = [json.dumps({"lang_code":"en", "word":"bank", "pos":"noun",
                        "senses":[{"glosses":[str(i)]} for i in range(10)] +
                                 [{"glosses":["Land along a river."]}]}).encode()]
    build(rows, indexed)
    assert "river" not in dictionary.lookup("bank")
    assert "river" in dictionary.lookup("bank", sentence="We sat on the river bank.")
