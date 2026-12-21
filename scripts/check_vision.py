"""Run local Vision smoke checks against an isolated browser profile."""
import argparse


def check(port, live=False):
    from playwright.sync_api import sync_playwright, expect
    with sync_playwright() as pw:
        browser = pw.chromium.launch(channel="chrome", headless=True)
        page = browser.new_page()
        errors = []
        page.on("pageerror", lambda error: errors.append(str(error)))
        page.goto(f"http://127.0.0.1:{port}/")
        fixture = browser.new_page(viewport={"width": 720, "height": 380})
        images = []
        for value in (50, 90):
            fixture.set_content(f'<h1>ATLAS REPORT</h1><p style="font:36px Arial">April sales {value}</p>'
                                f'<div style="width:{value}%;background:blue;height:70px"></div>')
            images.append(dict(name=f"chart{value}.png", mimeType="image/png", buffer=fixture.screenshot()))
        page.set_input_files("#vision-files", images)
        expect(page.locator("#vision-images img")).to_have_count(2)
        page.get_by_label("Remove image 2").click()
        page.select_option("#vision-mode", "compare")
        page.click("#send")
        expect(page.locator("#notice")).to_contain_text("another image")
        page.select_option("#vision-mode", "ocr")
        page.click("#send")
        expect(page.locator(".image-evidence")).to_have_count(1, timeout=90000)
        expect(page.locator(".image-evidence")).to_contain_text("ATLAS")
        expect(page.locator("#queue")).to_be_hidden()
        assert page.evaluate("""async()=>{const db=await new Promise(resolve=>{
          const r=indexedDB.open('atlas-pending-images');r.onsuccess=()=>resolve(r.result);});
          return new Promise(resolve=>{const r=db.transaction('pending').objectStore('pending').count();
          r.onsuccess=()=>resolve(r.result===0);});}""")
        assert page.evaluate("!JSON.stringify(activeChat).includes('imageKey')")
        for width in (360, 1280):
            page.set_viewport_size({"width": width, "height": 800})
            page.wait_for_timeout(400)
            assert page.evaluate("document.documentElement.scrollWidth<=innerWidth")
        if live:
            page.set_input_files("#vision-files", images)
            expect(page.locator("#vision-images img")).to_have_count(2)
            page.select_option("#vision-mode", "compare")
            page.fill("#question", "Which image has higher April sales and by how much?")
            page.click("#send")
            expect(page.locator(".image-evidence")).to_have_count(3, timeout=180000)
            result = page.evaluate("activeChat.entries.at(-1).result")
            print(result["answer"][:350])
            assert not result["vision_warnings"], result["vision_warnings"]
            assert all(e["description"] for e in result["vision"])
        assert not errors, errors
        browser.close()


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("--port", type=int, default=8765)
    parser.add_argument("--live", action="store_true")
    args = parser.parse_args()
    check(args.port, args.live)
    print("Vision checks passed.")
