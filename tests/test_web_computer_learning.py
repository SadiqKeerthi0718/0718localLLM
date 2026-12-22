from datetime import datetime, timedelta, timezone
from pathlib import Path
from types import SimpleNamespace
import json
import socket
import subprocess
import time

import pytest

from src.application import computer, web_research as web, general
from src.application.learning import Learning, options, save
from src.application.service import AppError
from tests.test_application import request, server


@pytest.mark.parametrize("url", ["file:///etc/passwd", "https://user:secret@example.org", "http://127.0.0.1:8765", "http://example.org:8080"])
def test_web_rejects_nonpublic_or_nonstandard_urls(url):
    with pytest.raises(ValueError):
        web.public_target(url)


def test_web_rejects_private_dns(monkeypatch):
    monkeypatch.setattr(socket,"getaddrinfo",lambda *a,**kw:[(0,0,0,"",("192.168.0.1",443))])
    with pytest.raises(ValueError,match="Private"):
        web.public_target("https://example.org")


def test_web_page_text_and_citation_warnings(monkeypatch):
    parser=web.PageText()
    parser.feed("<title>Test</title><script>secret</script><p>Visible paragraph.</p>")
    assert "secret" not in " ".join(parser.chunks)
    assert parser.blocks==["Visible paragraph."]
    monkeypatch.setattr(web,"search",lambda q: ("Fixture",[{"title":"Reference","url":"https://example.org/main"}]))
    monkeypatch.setattr(web,"source_page",lambda row,q: dict(title="Reference",url=row["url"],domain="example.org",source_type="Public website",excerpt="Example fact",read_status="page read"))
    monkeypatch.setattr(general,"generate",lambda *args: {"answer":"Fact [W9]","model_name":"test"})
    response=web.research(SimpleNamespace(health=lambda:{"models":["test"]}),"Find a fact","test")
    assert response["web_sources"][0]["id"]=="W1"
    assert response["task_type"]=="web"
    assert any("unknown" in warning for warning in response["web_warnings"])
    assert request is not None


def test_web_research_offline_preference_blocks_network(server):
    status, result=request(server,"/api/tasks",dict(task="web",question="latest news",model="",offline_only=True))
    assert status==400
    assert "Offline-only" in result["error"]


def test_file_search_preview_move_and_no_overwrite(tmp_path):
    root=tmp_path/"files";root.mkdir()
    source=root/"sample.txt";source.write_text("hello")
    other=root/"occupied";other.mkdir();(other/source.name).write_text("keep")
    ca=computer.ComputerAssistant(tmp_path)
    found=ca.search(str(root),".txt")
    assert {m["path"] for m in found["matches"]}=={"sample.txt","occupied/sample.txt"}
    with pytest.raises(ValueError):ca.preview_move(str(root),"sample.txt","occupied")
    with pytest.raises(ValueError):ca.preview_move(str(root),"sample.txt","../escape")
    token=ca.preview_move(str(root),"sample.txt","Archive")["token"]
    assert source.exists()
    moved=ca.move(token)
    assert Path(moved["destination"]).read_text()=="hello"
    assert not source.exists()
    with pytest.raises(ValueError):ca.move(token)
    assert (other/source.name).read_text()=="keep"


def test_file_changed_after_approval_and_symlinks(tmp_path):
    root=tmp_path/"root";root.mkdir()
    source=root/"a.txt";source.write_text("before")
    (root/"link").symlink_to(tmp_path)
    ca=computer.ComputerAssistant(tmp_path)
    with pytest.raises(ValueError):ca.preview_move(str(root),"a.txt","link")
    token=ca.preview_move(str(root),"a.txt","archive")["token"]
    source.write_text("changed")
    with pytest.raises(ValueError,match="changed"):ca.move(token)
    assert source.read_text()=="changed"


def test_schedule_persistence_and_native_fixed_arguments(tmp_path,monkeypatch):
    calls=[]
    ca=computer.ComputerAssistant(tmp_path,runner=lambda command,**kwargs:calls.append((command,kwargs)),platform="darwin")
    future=datetime.now(timezone.utc)+timedelta(hours=1)
    item=ca.schedule(dict(title="Review",due=future.isoformat(),app="notes"))["schedules"][0]
    assert not item["ready"]
    assert computer.ComputerAssistant(tmp_path).status()["schedules"][0]["title"]=="Review"
    monkeypatch.setattr(computer.time,"time",lambda:future.timestamp()+1)
    assert ca.status()["schedules"][0]["ready"]
    ca.dismiss(item["id"])
    assert not ca.status()["schedules"]
    title='Quote " and AppleScript text'
    result=ca.native(dict(kind="calendar",title=title,collection="Test",due=future.isoformat(),end=(future+timedelta(hours=1)).isoformat()))
    command,kwargs=calls[0]
    assert title not in command[2] and title in command[3:]
    assert kwargs["shell"] is False and result["status"]=="created"


def test_reviewed_import_is_atomic_and_independent(tmp_path):
    trainer=Learning(tmp_path)
    rows=[{"question":"What is the capital of France?","answer":"Paris","split":"train"},
          {"question":"What is the capital of France?!","answer":"Paris","split":"test"}]
    with pytest.raises(ValueError):trainer.update(dict(op="import",examples=rows,reviewed=True))
    assert trainer.data()["examples"]==[]
    with pytest.raises(ValueError):trainer.update(dict(op="import",examples=rows[:1],reviewed=False))
    assert trainer.update(dict(op="import",examples=rows[:1],reviewed=True))["examples"][0]["answer"]=="Paris"
    with pytest.raises(ValueError):options({"rank":128})


def test_profile_readiness_and_saved_version_rollback(tmp_path,monkeypatch):
    trainer=Learning(tmp_path)
    profile="qwen4b"
    folder=trainer.profile_base(profile);folder.mkdir(parents=True)
    trainer.python.parent.mkdir(parents=True);trainer.python.touch()
    (folder/"config.json").write_text("{}");(folder/"tokenizer.json").write_text("{}")
    assert not trainer.profile_ready(profile)
    from src.application.learning import PROFILES
    (folder/"atlas-profile.json").write_text(json.dumps({"revision":PROFILES[profile][2]}))
    (folder/"model.safetensors").write_bytes(b"weights")
    assert trainer.profile_ready(profile)
    key="run-"+"a"*32
    run=trainer.home/key;run.mkdir();(run/"adapters.safetensors").touch()
    state=trainer.data();record=dict(id=key,profile=profile,created=1,report={"scores":[{"base":False,"candidate":True}]*4})
    state["versions"]=[record];save(trainer.path,state)
    assert trainer.update(dict(op="rollback",id=key))["active"]==key
    assert trainer.version_profile(trainer.data(),key)==profile
    trainer.update(dict(op="disable"))
    trainer.update(dict(op="delete_version",id=key))
    assert not run.exists()


@pytest.mark.skipif(not Path("/usr/bin/osacompile").is_file(),reason="macOS AppleScript compiler")
def test_native_scripts_compile_without_creating_items(tmp_path):
    scripts=[]
    assistant=computer.ComputerAssistant(tmp_path,runner=lambda cmd,**kwargs:scripts.append(cmd[2]),platform="darwin")
    start=datetime.now(timezone.utc)
    for kind in ("calendar","reminder"):
        assistant.native(dict(kind=kind,title="Test",collection="Synthetic",due=start.isoformat(),end=(start+timedelta(hours=1)).isoformat()))
    for i,script in enumerate(scripts):
        source=tmp_path/f"native{i}.applescript";source.write_text(script)
        subprocess.run(["/usr/bin/osacompile","-o",str(tmp_path/f"native{i}.scpt"),str(source)],check=True,capture_output=True)


def test_voice_text_reminder_requires_approval():
    plan=computer.reminder_plan("Remind me in five minutes to review notes")
    assert plan["computer_plan"]["title"]=="review notes"
    assert plan["task_type"]=="computer"
    due=datetime.fromisoformat(plan["computer_plan"]["due"])
    assert 290 < (due-datetime.now(timezone.utc)).total_seconds() <= 300
    assert computer.reminder_plan("What is a reminder?") is None
    with pytest.raises(ValueError):computer.reminder_plan("Remind me in 900 days to study")
