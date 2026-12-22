"""Exercise encrypted history migration, lock/unlock, backup restore and workspace controls."""
import argparse
import json
from pathlib import Path
from tempfile import TemporaryDirectory
from playwright.sync_api import sync_playwright, expect

PASSWORD="Synthetic vault passphrase 208!"


def check(port, mutate_policy):
    with TemporaryDirectory(prefix="atlas-vault-check-") as tmp,sync_playwright() as pw:
        browser=pw.chromium.launch(channel="chrome",headless=True)
        ctx=browser.new_context(viewport={"width":1280,"height":850})
        page=ctx.new_page()
        errors=[]
        page.on("pageerror",lambda error:errors.append(str(error)))
        origin=f"http://127.0.0.1:{port}"
        page.goto(origin)
        expect(page.locator("#model")).to_contain_text("ATLAS Auto",timeout=15000)
        page.fill("#question","What is 9 * 9?")
        page.click("#send")
        expect(page.locator(".message .answer")).to_contain_text("81",timeout=20000)
        expect(page.locator("#queue")).to_be_hidden()
        page.click("#new-tab")
        page.fill("#question","What is 8 * 8?")
        page.click("#send")
        expect(page.locator(".message .answer")).to_contain_text("64",timeout=20000)
        expect(page.locator("#queue")).to_be_hidden()
        expect(page.locator("#chat-tabs [role=tab]")).to_have_count(2)
        page.click("#split-chat")
        page.locator("#split-picker").get_by_role("button",name="What is 9 * 9?",exact=True).click()
        expect(page.locator("#workbench-pane")).to_be_visible()
        expect(page.locator("#workbench-content")).to_contain_text("81")
        for width in (320,390,1280):
            page.set_viewport_size({"width":width,"height":850})
            page.wait_for_function("() => document.documentElement.scrollWidth<=innerWidth",timeout=3000)
        page.set_viewport_size({"width":1280,"height":850})
        page.click("#workbench-close")
        page.evaluate("""openArtifactPreview({answer:'```html\\n<h1>Safe preview</h1><script>window.bad=true</script><img src="https://example.com/pixel"><details><summary>Expand</summary>Body</details>\\n```'},'Synthetic')""")
        expect(page.locator("#workbench-frame")).to_be_visible()
        expect(page.frame_locator("#workbench-frame").locator("h1")).to_have_text("Safe preview")
        source=page.locator("#workbench-frame").get_attribute("srcdoc")
        assert "<script>" not in source and "example.com/pixel" not in source
        page.click("#workbench-close")
        page.evaluate("atlasStorage.setItem('atlas.notes','Synthetic private note');atlasStorage.setItem('atlas.draft.new','Synthetic private draft')")
        page.click("#open-privacy")
        page.fill("#vault-password",PASSWORD);page.fill("#vault-confirm",PASSWORD)
        page.click("#vault-enable")
        expect(page.locator("#vault-enabled")).to_be_visible(timeout=30000)
        page.wait_for_function("() => vaultKey !== null && vaultConfig !== null")
        raw=page.evaluate("historyRaw('getAll')")
        assert len(raw)==2 and all(set(row)=={"id","sealed"} for row in raw)
        assert "What is 9" not in json.dumps(raw)
        assert page.evaluate("localStorage.getItem('atlas.notes')") is None
        assert page.evaluate("atlasStorage.getItem('atlas.notes')")=="Synthetic private note"
        page.evaluate("visionStore('put','synthetic-image',['synthetic-image-bytes'])")
        raw_image=page.evaluate("""() => new Promise((resolve,reject)=>{
          const q=indexedDB.open('atlas-pending-images',1);
          q.onsuccess=()=>{const db=q.result,r=db.transaction('pending').objectStore('pending').get('synthetic-image');r.onsuccess=()=>{resolve(r.result);db.close();};};
          q.onerror=reject;
        })""")
        assert set(raw_image)=={"sealed"} and "synthetic-image-bytes" not in json.dumps(raw_image)
        assert page.evaluate("visionStore('get','synthetic-image')")==["synthetic-image-bytes"]
        page.evaluate("visionStore('delete','synthetic-image')")
        page.click("#close-tools")
        page.fill("#question","What is 7 * 7?")
        page.click("#send")
        expect(page.locator(".message .answer").last).to_contain_text("49",timeout=20000)
        expect(page.locator("#queue")).to_be_hidden()
        page.click("#open-privacy")
        page.click("#vault-backup-now")
        expect(page.locator("#vault-status")).to_contain_text("backup saved",timeout=30000)
        package=page.evaluate("vaultPackage()")
        path=Path(tmp)/"backup.json";path.write_text(json.dumps(package))
        assert "Synthetic private note" not in path.read_text()
        page.click("#vault-lock")
        expect(page.locator("#vault-unlock")).to_be_visible()
        page.fill("#vault-unlock-password","wrong-password")
        page.click("#vault-unlock-button")
        expect(page.locator("#vault-unlock-status")).to_contain_text("Incorrect",timeout=15000)
        page.fill("#vault-unlock-password",PASSWORD)
        page.click("#vault-unlock-button")
        expect(page.locator("#vault-unlock")).to_be_hidden(timeout=15000)
        assert page.evaluate("atlasStorage.getItem('atlas.notes')")=="Synthetic private note"
        page.reload()
        expect(page.locator("#vault-unlock")).to_be_visible(timeout=10000)
        page.fill("#vault-unlock-password",PASSWORD);page.click("#vault-unlock-button")
        expect(page.locator("#vault-unlock")).to_be_hidden(timeout=15000)
        second=ctx.new_page();second.goto(origin)
        expect(second.locator("#vault-unlock")).to_be_visible(timeout=10000)
        second.fill("#vault-unlock-password",PASSWORD);second.click("#vault-unlock-button")
        expect(second.locator("#vault-unlock-status")).to_contain_text("another ATLAS window",timeout=15000)
        second.close()
        if mutate_policy:
            page.click("#open-privacy")
            page.locator('[data-permission="web"]').uncheck()
            page.click("#save-permissions")
            expect(page.locator("#vault-status")).to_contain_text("permissions saved")
            try:
                response=page.request.post(origin+"/api/tasks",data={"task":"web","question":"test","model":""})
                assert response.status==403
            finally:
                page.locator('[data-permission="web"]').check();page.click("#save-permissions")
                expect(page.locator("#vault-status")).to_contain_text("permissions saved")
            page.click("#integrity-check")
            expect(page.locator("#maintenance-list")).to_contain_text("workspace.sqlite3 · ok")
            page.click("#workspace-backup")
            expect(page.locator("#maintenance-status")).to_contain_text("snapshot created",timeout=30000)
            page.get_by_role("button",name="Verify",exact=True).first.click()
            expect(page.locator("#maintenance-status")).to_contain_text("verified",timeout=30000)
            page.click("#close-tools")
        newctx=browser.new_context(viewport={"width":1280,"height":850})
        restored=newctx.new_page();restored.goto(origin)
        restored.click("#open-privacy")
        restored.fill("#vault-password",PASSWORD)
        restored.set_input_files("#vault-import",str(path))
        restored.click("#vault-restore")
        expect(restored.locator("#vault-status")).to_contain_text("restored",timeout=30000)
        assert len(restored.evaluate("historyStore('getAll')"))==2
        assert restored.evaluate("atlasStorage.getItem('atlas.notes')")=="Synthetic private note"
        newctx.close()
        assert not errors,errors
        print("Encrypted migration, lock/unlock, single-window protection, backup restore, chat tabs, split view and safe preview passed.")
        print("Synthetic vault backup ID:",package["config"]["id"])
        browser.close()


if __name__=="__main__":
    parser=argparse.ArgumentParser()
    parser.add_argument("--port",type=int,default=8765)
    parser.add_argument("--mutate-policy",action="store_true",help="Use only with a disposable server workspace.")
    args=parser.parse_args()
    check(args.port,args.mutate_policy)
