"""Optional browser smoke test with Playwright and Chrome against a running ATLAS."""
import argparse


def check(port):
    from playwright.sync_api import sync_playwright, expect

    with sync_playwright() as pw:
        browser = pw.chromium.launch(channel="chrome", headless=True)
        page = browser.new_page()
        errors = []
        page.on("pageerror", lambda exc: errors.append(str(exc)))
        page.goto(f"http://127.0.0.1:{port}/")
        page.click("#open-studio")

        def load(sources):
            page.set_input_files("#pick-files", [
                {"name": name, "mimeType": "text/plain", "buffer": text.encode()}
                for name, text in sources.items()
            ])
            expect(page.locator("#filename")).to_have_value(next(iter(sources)))

        for ext, main, helper in [
            ("py", "from helper import answer\nprint(answer)", "answer = 42"),
            ("js", 'console.log(require("./helper").answer)', "exports.answer = 42"),
        ]:
            load({"main." + ext: main, "helper." + ext: helper})
            page.get_by_label("Include helper." + ext).check()
            page.click("#run-project")
            expect(page.locator("#actual")).to_have_text("42", timeout=20000)
            page.click("#run-code")
            expect(page.locator("#actual")).to_contain_text("Error", timeout=20000)

        load({
            "index.html": '<link rel="stylesheet" href="style.css"><b id="x">old</b><script src="app.js"></script>',
            "style.css": "b { color: red }",
            "app.js": 'document.querySelector("#x").textContent = "ok"',
        })
        page.click("#preview-code")
        bold = page.frame_locator("#preview").locator("b")
        expect(bold).to_have_text("ok")
        expect(bold).to_have_css("color", "rgb(255, 0, 0)")
        for width in (360, 1280):
            page.set_viewport_size({"width": width, "height": 800})
            assert page.locator("#tools").evaluate("node => node.scrollWidth <= node.clientWidth")
        assert not errors, errors
        browser.close()


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("--port", type=int, default=8765)
    check(parser.parse_args().port)
    print("Code Studio browser checks passed.")
