"""Live web and local workflow browser checks using disposable files and browser state."""
import argparse
from datetime import datetime, timedelta
from pathlib import Path
from tempfile import TemporaryDirectory
from playwright.sync_api import sync_playwright, expect


def check(port, mutate_learning):
    with TemporaryDirectory(prefix="atlas-computer-check-") as tmp, sync_playwright() as pw:
        root=Path(tmp)
        (root/"sample.txt").write_text("Synthetic test file")
        browser=pw.chromium.launch(channel="chrome",headless=True)
        page=browser.new_page(viewport={"width":1280,"height":850})
        errors=[]
        page.on("pageerror",lambda error:errors.append(str(error)))
        page.goto(f"http://127.0.0.1:{port}/")
        expect(page.locator("#model")).to_contain_text("ATLAS Auto",timeout=15000)
        page.select_option("#depth","web")
        page.fill("#question","Summarize https://www.python.org/about/ in one sentence using a citation.")
        page.click("#send")
        expect(page.locator(".web-source").first).to_be_visible(timeout=180000)
        expect(page.locator("#queue")).to_be_hidden(timeout=180000)
        expect(page.locator(".message .answer").last).to_contain_text("Python",ignore_case=True)
        expect(page.locator(".web-source").first).to_contain_text("python.org")
        page.click("#preferences")
        page.check("#offline-only")
        page.get_by_role("button",name="Done",exact=True).click()
        page.fill("#question","latest technology news")
        page.click("#send")
        expect(page.locator("#notice")).to_contain_text("Offline-only")
        expect(page.locator("#queue")).to_be_hidden()
        page.click("#preferences")
        page.uncheck("#offline-only")
        page.get_by_role("button",name="Done",exact=True).click()
        page.click("#open-computer")
        page.fill("#computer-root",str(root))
        page.fill("#computer-query","sample")
        page.click("#computer-search")
        expect(page.locator("#computer-files")).to_contain_text("sample.txt")
        page.get_by_role("button",name="Select",exact=True).click()
        page.fill("#computer-folder","Archive")
        page.click("#computer-preview")
        expect(page.locator("#computer-move")).to_contain_text("Archive")
        assert (root/"sample.txt").exists()
        page.get_by_role("button",name="Approve move",exact=True).click()
        expect(page.locator("#computer-status")).to_contain_text("Moved to")
        assert (root/"Archive"/"sample.txt").read_text()=="Synthetic test file"
        assert not (root/"sample.txt").exists()
        page.fill("#schedule-title","Synthetic ATLAS test reminder")
        page.fill("#schedule-due",(datetime.now()+timedelta(hours=1)).strftime("%Y-%m-%dT%H:%M"))
        page.click("#schedule-add")
        item=page.locator(".computer-scheduled").filter(has_text="Synthetic ATLAS test reminder")
        expect(item).to_be_visible()
        item.get_by_role("button",name="Cancel schedule").click()
        expect(item).to_have_count(0)
        page.click("#close-tools")
        page.evaluate("toolPage('learning')")
        expect(page.locator("#learn-profile")).to_contain_text("Qwen 4B CV")
        expect(page.locator("#learn-profile")).to_contain_text("Qwen 8B")
        page.select_option("#learn-profile","qwen4b")
        expect(page.locator("#learn-profile-status")).to_contain_text("base",ignore_case=True)
        if mutate_learning:
            import json
            sample=root/"dataset.json"
            sample.write_text(json.dumps([{"question":"Synthetic training example","answer":"Synthetic response","split":"train"}]))
            page.set_input_files("#learn-import-file",str(sample))
            expect(page.locator("#learn-import-preview")).to_be_visible()
            expect(page.locator("#learn-import-approve")).to_be_disabled()
            page.check("#learn-import-consent")
            page.click("#learn-import-approve")
            expect(page.locator("#learn-import-preview")).to_be_hidden()
            expect(page.locator("#learn-stats")).to_contain_text("Training 1")
        page.click("#close-tools")
        page.click("#clear")
        # Explicit launch preparation never clicks the resulting native launch button.
        page.evaluate("document.getElementById('task').value='general';sync()")
        page.fill("#question","Open Calendar")
        page.click("#send")
        expect(page.get_by_role("button",name="Open Calendar",exact=True)).to_be_visible(timeout=20000)
        assert not errors,errors
        print("Live webpage synthesis, offline guard, approved file move, durable scheduling, launch preparation and training dashboard passed.")
        browser.close()


if __name__=="__main__":
    parser=argparse.ArgumentParser()
    parser.add_argument("--port",type=int,default=8765)
    parser.add_argument("--mutate-learning",action="store_true",help="Only use against a disposable server workspace.")
    args=parser.parse_args()
    check(args.port,args.mutate_learning)
