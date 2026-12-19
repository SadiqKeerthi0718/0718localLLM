"""Startup checks and model-discovery failures must not crash the workspace."""
import io
import json
from importlib import metadata

import pytest

from src.application import readiness
from src.application.service import INSTRUCT_MODEL, Workspace
from tests.test_application import request, server


def test_readiness_is_metadata_only(monkeypatch):
    monkeypatch.setattr(readiness.metadata, "version", lambda name: "1.0")
    result = readiness.installation_status()
    assert result["dependencies_installed"]
    assert result["missing"] == []
    assert "inference" in result["scope"]
    assert len(result["groups"]) == 3


def test_missing_dependency(monkeypatch):
    def version(name):
        if name == "torch":
            raise metadata.PackageNotFoundError(name)
        return "1.0"

    monkeypatch.setattr(readiness.metadata, "version", version)
    result = readiness.installation_status()
    assert not result["dependencies_installed"]
    assert result["missing"] == ["torch"]
    assert readiness.main() == 1


def test_readiness_http_route(server):
    status, body = request(server, "/api/readiness")
    assert status == 200
    assert isinstance(body["missing"], list)
    assert request(server, "/api/readiness", headers={"Origin": "https://example.com"})[0] == 403


@pytest.mark.parametrize("payload", [None, [], {}, {"models": None}, {"models": "bad"}])
def test_invalid_model_manifest(tmp_path, monkeypatch, payload):
    monkeypatch.setattr("urllib.request.urlopen", lambda *a, **k: io.BytesIO(json.dumps(payload).encode()))
    health = Workspace(tmp_path).health()
    assert not health["ollama"]
    assert health["models"] == []


def test_valid_models_filtered_and_default_preserved(tmp_path, monkeypatch):
    payload = {"models": [None, {}, {"name": 42}, {"name": ""}, {"name": "qwen3:4b"},
                          {"name": "qwen3:4b"}, {"name": INSTRUCT_MODEL}]}
    monkeypatch.setattr("urllib.request.urlopen", lambda *a, **k: io.BytesIO(json.dumps(payload).encode()))
    monkeypatch.setenv("AEG_MODEL", "nonexistent")
    health = Workspace(tmp_path).health()
    assert health["ollama"]
    assert health["models"] == ["qwen3:4b", INSTRUCT_MODEL]
    assert health["default_model"] == "qwen3:4b"
    monkeypatch.setenv("AEG_MODEL", INSTRUCT_MODEL)
    assert Workspace(tmp_path).health()["default_model"] == INSTRUCT_MODEL
