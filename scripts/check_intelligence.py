"""Live model evaluation and synthetic PDF retrieval checks against an isolated server."""
import argparse,json,time,urllib.request
from playwright.sync_api import sync_playwright,expect


def check(port,all_models=False):
    origin=f"http://127.0.0.1:{port}"
    with sync_playwright() as pw:
        browser=pw.chromium.launch(channel="chrome",headless=True)
        page=browser.new_page(viewport={"width":1280,"height":850})
        errors=[];page.on("pageerror",lambda exc:errors.append(str(exc)))
        page.goto(origin)
        expect(page.locator("#model")).to_contain_text("ATLAS Auto",timeout=20000)
        page.select_option("#depth","adaptive")
        page.fill("#question","Fix it");page.click("#send")
        expect(page.locator(".message .answer")).to_contain_text("share",timeout=30000)
        expect(page.locator(".message")).to_contain_text("Adaptive reasoning")
        expect(page.locator("#queue")).to_be_hidden()
        page.evaluate("toolPage('evaluation')")
        expect(page.locator("#evaluation-models")).to_contain_text("Qwen 4b CV",timeout=15000)
        for option in page.locator("#evaluation-models input").all():
            option.set_checked(option.get_attribute("value") in ({"qwen3:4b-instruct-2507-q4_K_M","qwen3:4b","qwen3:8b"} if all_models else {"qwen3:4b-instruct-2507-q4_K_M"}))
        page.click("#evaluation-run")
        # Three local models can take several minutes on a cold 16 GB machine.
        expect(page.locator("#evaluation-status")).to_contain_text("Evaluation complete",timeout=600000)
        report=page.request.get(origin+"/api/evaluation").json()["reports"][0]
        assert report["complete"] and report["models"][0]["total"]==6
        for model in report["models"]:
            print("Live evaluation:",model["model"],model["passed"],"/6 exact;",model.get("content_passed",model["passed"]),"/6 content.")
        assert not errors,errors
        browser.close()


def pdf_check(port):
    import pymupdf
    origin=f"http://127.0.0.1:{port}"
    def submit(path,payload,content_type="application/json"):
        req=urllib.request.Request(origin+path,payload,{"Content-Type":content_type})
        with urllib.request.urlopen(req,timeout=20) as r:return json.load(r)
    def wait(key):
        for _ in range(360):
            with urllib.request.urlopen(origin+"/api/jobs/"+key,timeout=10) as r:item=json.load(r)
            if item["status"]=="done":return item["result"]
            if item["status"] in ("error","cancelled"):raise RuntimeError(item.get("error",item["status"]))
            time.sleep(.5)
        raise TimeoutError("PDF check timed out")
    doc=pymupdf.open()
    for text in ("The fictional rover Cedar has a blue exterior. Its mission is to explore a crater.",
                 "The Cedar rover is powered by a battery rated 80 watts. Its operating temperature is 20 degrees."):
        page=doc.new_page();page.insert_textbox((60,60,530,200),text,fontsize=14)
    info=wait(submit("/api/documents?name=ATLAS-Synthetic-3135.pdf",doc.tobytes(),"application/pdf")["job_id"])
    key=info["document"]["id"]
    try:
        result=wait(submit("/api/tasks",json.dumps(dict(task="qa",question="What is the exterior color of Cedar and what is its battery rating?",model="qwen3:4b-instruct-2507-q4_K_M",document_ids=[key],retrieval="advanced",verify=True)).encode())["job_id"])
        text=result["answer"].lower()
        assert "blue" in text and "80" in text,text
        assert {e["page"] for e in result["evidence"]}>={1,2}
        assert result["retrieval_performance"]["queries"]>=2
        print("Live advanced PDF retrieval: both sourced facts and page references returned.")
    finally:
        wait(submit("/api/delete",json.dumps({"document_id":key}).encode())["job_id"])


if __name__=="__main__":
    parser=argparse.ArgumentParser()
    parser.add_argument("--port",type=int,default=8779)
    parser.add_argument("--pdf",action="store_true",help="Use only with a disposable workspace; creates and deletes a synthetic PDF.")
    parser.add_argument("--all-models",action="store_true")
    args=parser.parse_args();check(args.port,args.all_models)
    if args.pdf:pdf_check(args.port)
