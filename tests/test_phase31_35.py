from types import SimpleNamespace
from src.application import intelligence, fact_checks, advanced_retrieval, evaluation, general, auto
from src.retrieval.hybrid_retriever import HybridSearchResult
from src.application.service import Workspace
import pytest


def test_effort_and_comparison():
    assert intelligence.effort("fix it",[])[0]=="clarify"
    assert intelligence.effort("Hello",[])[0]=="direct"
    assert intelligence.effort("Compare two algorithms and verify complexity",[])[0]=="consensus"
    assert intelligence.effort("Compare two algorithms",[],True)[0]=="review"
    assert intelligence.compare_answers("Paris.","PARIS")=="exact agreement"


def test_audit_flags_math_dates_and_cited_numbers():
    result=dict(answer="2 + 2 = 5. Date 2026-02-30. The report states 99 units [S1].",
                evidence=[dict(source_id="S1",text="The report states 12 units.")])
    checked=fact_checks.audit(result)
    assert checked["status"]=="needs_attention"
    assert {r["type"] for r in checked["checks"]}=={"arithmetic","date","numeric evidence"}
    assert fact_checks.audit({"answer":"2 + 2 = 4"})["status"]=="checks_only"
    assert fact_checks.audit({"answer":"The moon is blue."})["status"]=="unchecked"


def test_multiquery_and_page_context():
    def item(key,page,text):
        return HybridSearchResult(key,1.,text,{"document_id":"doc","page_number":page})
    first=item("a",1,"Alpha sensor model")
    second=item("b",4,"Beta battery capacity")
    neighbor=item("c",2,"Alpha sensor calibration details")
    unrelated=item("d",2,"Unrelated passage")
    calls=[]
    def retrieve(query,final_top_k):
        calls.append(query);return [second] if "battery" in query else [first]
    h=SimpleNamespace(coverage_entries=[first,second,neighbor,unrelated],retrieve=retrieve)
    found,stats=advanced_retrieval.retrieve("Explain alpha sensor and beta battery capacity",h,[first])
    assert [r.chunk_id for r in found]==["a","b","c"]
    assert stats["queries"]==3 and stats["expanded_neighbors"]==1
    assert all(r.metadata["document_id"]=="doc" for r in found)


def test_adaptive_consensus_preserves_disagreement(monkeypatch):
    monkeypatch.setattr(auto,"resources",lambda:dict(low_ram=False,low_battery=False,thermal=False))
    ws=SimpleNamespace(health=lambda:{"models":[auto.INSTRUCT_MODEL,auto.LARGE]},chat_rates={})
    answers=iter(["First answer","Different answer","Reviewed answer"])
    monkeypatch.setattr(general,"generate",lambda workspace,model,*args:dict(answer=next(answers),model_name=model))
    question="Compare two algorithms"
    result=general.chat(ws,question,"atlas-auto",general.messages(question,[]),depth="adaptive")
    assert result["reasoning"]["consensus"].startswith("different")
    assert result["reasoning"]["alternative_answer"]=="Different answer"
    assert result["reliability"]["status"]=="needs_attention"


def test_evaluation_is_deterministic_and_persists(tmp_path,monkeypatch):
    ws=Workspace(tmp_path)
    replies=iter(expected for _,_,expected in evaluation.CASES[:6])
    monkeypatch.setattr(general,"generate",lambda *args:dict(answer=next(replies),tokens_per_second=35))
    report=ws.evaluation.run(ws,None,["test"])
    assert report["complete"] and report["models"][0]["passed"]==6
    assert report["models"][0]["median_tokens_per_second"]==35
    assert ws.evaluation.latest_model("test")["total"]==6
    assert evaluation.content_score("17[S1]","17 [S1]")
    assert not evaluation.content_score("17[S2]","17 [S1]")
    assert evaluation.content_score("Answer UNKNOWN","UNKNOWN")
    assert Workspace(tmp_path).evaluation.status()["reports"][0]["id"]==report["id"]


def test_contextual_chunk_preserves_page_boundaries():
    from src.ingestion.chunker import chunk_document
    import pymupdf, tempfile
    from pathlib import Path
    from src.ingestion.pdf_loader import PDFLoader
    with tempfile.TemporaryDirectory() as folder:
        path=Path(folder)/"context.pdf"
        doc=pymupdf.open()
        for label in ("alpha","beta"):
            page=doc.new_page()
            for i in range(20):page.insert_text((40,40+i*22),f"{label} sentence number {i}. Context details follow.")
        doc.save(path)
        chunks=chunk_document(PDFLoader().load(path),chunk_size=55,overlap=8,contextual=True)
        assert chunks and all(c.token_count<=55 and c.page_number in (1,2) for c in chunks)
        assert all(("beta" not in c.text if c.page_number==1 else "alpha" not in c.text) for c in chunks)
