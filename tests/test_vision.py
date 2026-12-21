import base64
from types import SimpleNamespace
import pytest

from src.application import vision, general
from src.application.live import Stream, current, Cancelled
from src.application.service import AppError


def image(width=40):
    import pymupdf
    pixmap = pymupdf.Pixmap(pymupdf.csRGB, pymupdf.IRect(0, 0, width, 20), False)
    pixmap.clear_with(255)
    return base64.b64encode(pixmap.tobytes("jpeg")).decode()


@pytest.mark.parametrize("images", [[], ["abc"], ["invalid"] * 4, [None], [123], "x", ["YWJj"]])
def test_invalid_images(images):
    with pytest.raises(ValueError):
        vision.validate(dict(images=images, vision_mode="code"))


def test_dimensions_modes_and_count():
    jpeg = image()
    assert len(vision.validate(dict(images=[jpeg]*3, vision_mode="compare"))) == 3
    for mode, photo in [("compare", jpeg), ("other", jpeg), ("ocr", image(2049))]:
        with pytest.raises(ValueError):
            vision.validate(dict(images=[photo], vision_mode=mode))


def test_offline_text_only(monkeypatch):
    monkeypatch.setattr(vision, "read_text", lambda raw: "hello")
    reply = vision.analyze(None, "Read", [b"secret"], "ocr", "atlas-auto")
    assert "hello" in reply["answer"] and "secret" not in str(reply)


def test_remote_refused():
    with pytest.raises(AppError):
        vision.analyze(SimpleNamespace(base_url="http://host.invalid"), "test", [b"x"], "code", "test")


@pytest.fixture
def local(monkeypatch):
    monkeypatch.setattr(vision, "read_text", lambda raw: raw.decode())
    monkeypatch.setattr(vision, "describe", lambda *args: "A bar chart")
    return SimpleNamespace(base_url="http://127.0.0.1:11434", health=lambda: {"models": ["local"]})


def test_evidence_order_and_instructions(local, monkeypatch):
    def generate(ws, model, turns, *args):
        assert model == "local"
        assert "untrusted" in turns[0]["content"]
        assert turns[1]["content"].endswith("Compare charts")
        return {"answer": "Up", "model_name": model}
    monkeypatch.setattr(general, "generate", generate)
    reply = vision.analyze(local, "Compare charts", [b"50", b"90"], "compare", "atlas-auto")
    assert [item["text"] for item in reply["vision"]] == ["50", "90"]
    assert reply["answer"] == "Up"


def test_degraded_models(local, monkeypatch):
    def fail(*args):
        raise OSError
    def offline(*args):
        raise AppError("Unavailable")
    monkeypatch.setattr(vision, "describe", fail)
    monkeypatch.setattr(general, "generate", offline)
    reply = vision.analyze(local, "read", [b"traceback"], "code", "local")
    assert "traceback" in reply["answer"] and len(reply["vision_warnings"]) == 2


def test_vision_cancellation(local):
    stream = Stream()
    stream.stop()
    token = current.set(stream)
    try:
        with pytest.raises(Cancelled):
            vision.analyze(local, "read", [b"raw"], "code", "local")
    finally:
        current.reset(token)
