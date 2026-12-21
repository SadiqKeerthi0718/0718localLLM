import json
from types import SimpleNamespace

import pytest

from src.application import assistant_tools as tools, diagnostics, studio
from src.application.general import messages
from src.application.server import Jobs


def test_notes_are_bounded_and_request_scoped():
    turns = messages("What flower?", [])
    changed = tools.add_context(turns, {"memory":"purple tulip", "recap":"garden", "project":"main.py"})
    assert "purple tulip" in changed[0]["content"]
    assert "main.py" in changed[0]["content"]
    assert "tulip" not in turns[0]["content"]
    assert tools.add_context(turns, {}) is turns
    for data in ({"project": "x"*8501}, {"memory": ["note"]}, {"recap":"x"*1801}):
        with pytest.raises(ValueError):
            tools.add_context(turns, data)


def test_direct_answers():
    assert tools.direct_answer("What is 8 * 7?")["answer"] == "56"
    assert tools.direct_answer("What's today's weather?")["model_name"] == "Offline availability check"
    assert tools.direct_answer("Explain 8 * 7") is None


def test_verbatim_and_abstention():
    evidence = [SimpleNamespace(text="The orange tree is flowering. Birds are singing.",
                                metadata={"document_id":"a"*64,"filename":"garden.pdf","page_number":7}),
                SimpleNamespace(text="Unverified visual interpretation orange tree",metadata={})]
    ws = SimpleNamespace(_retrieve=lambda *args:(evidence,None))
    result = tools.source_answer(ws,"orange tree",["a"*64],"hybrid")
    assert len(result["evidence"]) == 1
    assert result["evidence"][0]["text"] == "The orange tree is flowering."
    assert result["evidence"][0]["page"] == 7
    assert not tools.source_answer(ws,"football league",["a"*64],"hybrid")["evidence"]


def test_diagnostics_exclude_chat_content():
    jobs = Jobs()
    with jobs.pool:
        jobs.submit(lambda: dict(task_type="general",answer="confidential",model_name="test"))
    ws = SimpleNamespace(health=lambda:dict(ollama=False,models=[]))
    report = diagnostics.report(SimpleNamespace(workspace=ws,jobs=jobs))
    assert "confidential" not in json.dumps(report)
    assert report["jobs"]["done"] == 1
    assert report["samples"][0]["performance"]["seconds"] >= 0


def test_git_patch_and_invalid_paths():
    data = dict(operation="patch",name="src/main.py",source="after",original="before")
    patch = studio.handle(data)["output"]
    assert "+++ b/src/main.py" in patch and "+after" in patch
    for name in ("/etc/file","../filename","src/../../file",".git/config"):
        with pytest.raises(ValueError):
            studio.handle(dict(data,name=name))


def test_syntax_and_execution():
    data = dict(operation="check",language="python",source="def broken(")
    assert not studio.handle(data)["ok"]
    with pytest.raises(ValueError):
        studio.handle(dict(data,language="shell"))
    with pytest.raises(ValueError):
        studio.handle(dict(data,source="x"*65000))
    pytest.importorskip("quickjs")
    js = dict(operation="run",language="javascript",source="console.log(9+5)")
    assert studio.handle(js)["output"].strip() == "14"
    assert not studio.handle(dict(js,source="require('fs')"))["ok"]


@pytest.mark.skipif(not studio.WASM.is_file(),reason="optional Python WASI runtime")
def test_wasm_execution_limits():
    pytest.importorskip("wasmtime")
    data = dict(operation="run",language="python",source="print(21*2)")
    assert studio.handle(data)["output"].strip() == "42"
    assert not studio.handle(dict(data,source="open('/etc/hosts').read()"))["ok"]
    assert not studio.handle(dict(data,source="while True: pass"))["ok"]


@pytest.mark.skipif(not __import__("shutil").which("git"), reason="Git not installed")
def test_studio_project_patch(tmp_path):
    import subprocess

    def git(*args):
        subprocess.run(["git", *args], cwd=tmp_path, check=True, capture_output=True)

    git("init", "-q")
    (tmp_path / "example.py").write_text("old")
    patch = studio.handle(dict(operation="patch", source="new", original="old", name="example.py"))["output"]
    patch += studio.handle(dict(operation="patch", name="tests/new.py", source="print(7)\n",
                                original="", new=True))["output"]
    (tmp_path / "changes.patch").write_text(patch)
    git("apply", "--check", "changes.patch")
    git("apply", "changes.patch")
    assert (tmp_path / "example.py").read_text() == "new"
    assert (tmp_path / "tests/new.py").read_text() == "print(7)\n"


@pytest.mark.parametrize("name", ["folder/.GIT/config", "folder/../other", "dir./name.py"])
def test_studio_reject_unsafe_paths(name):
    with pytest.raises(ValueError):
        studio.handle(dict(operation="patch", name=name, source="hello", original="", new=True))


def test_studio_reject_new_with_baseline():
    with pytest.raises(ValueError):
        studio.handle(dict(operation="patch", name="test.py", source="hello", original="old", new=True))
