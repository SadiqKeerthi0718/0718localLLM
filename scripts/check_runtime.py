"""Exercise adaptive routing, review, feedback and diagnostics with installed Ollama."""
import argparse
import json
from playwright.sync_api import sync_playwright, expect


def check(port):
    with sync_playwright() as pw:
        browser = pw.chromium.launch(channel="chrome", headless=True)
        page = browser.new_page(viewport={"width": 1280, "height": 850})
        errors = []
        page.on("pageerror", lambda exc: errors.append(str(exc)))
        origin = f"http://127.0.0.1:{port}"
        page.goto(origin)
        expect(page.locator("#model")).to_contain_text("ATLAS Auto", timeout=15000)
        page.select_option("#model", "atlas-auto")
        page.select_option("#priority", "high")
        page.fill("#question", "Reply with the single English word READY.")
        page.click("#send")
        answer = page.locator(".message .answer")
        expect(answer).to_contain_text("READY", timeout=120000, ignore_case=True)
        expect(page.locator("#queue")).to_be_hidden(timeout=120000)
        page.get_by_text("Response details", exact=True).click()
        expect(page.locator(".message details").filter(has=page.get_by_text("Response details", exact=True))).to_contain_text("No factual review")
        page.get_by_text("More", exact=True).click()
        page.get_by_role("button", name="Helpful", exact=True).click()
        page.evaluate("toolPage('monitor')")
        expect(page.locator("#metrics")).to_contain_text("1/1 helpful votes", timeout=15000)
        expect(page.locator("#metrics")).to_contain_text("Queue wait")
        report = page.request.get(origin + "/api/diagnostics").json()
        assert report["model_observations"]
        assert report["loaded_models"]
        assert any(s["performance"]["queue_seconds"] >= 0 for s in report["samples"])
        page.click("#close-tools")
        page.select_option("#depth", "thinking")
        page.fill("#question", "What is the capital of France? Answer in one sentence.")
        page.click("#send")
        expect(page.locator(".message .answer").last).to_contain_text("Paris", timeout=240000)
        expect(page.locator("#queue")).to_be_hidden(timeout=240000)
        page.get_by_text("Response details", exact=True).last.click()
        expect(page.locator(".message details").filter(has=page.get_by_text("Response details", exact=True)).last).to_contain_text("Reviewer:")
        details = page.locator(".message details").filter(has=page.get_by_text("Response details", exact=True)).last.inner_text()
        assert "review completed" in details.lower(), details
        assert not errors, errors
        print("Live adaptive routing, feedback, queue timing, diagnostics, and Thinking review passed.")
        print(json.dumps(report["model_observations"], indent=2))
        browser.close()


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("--port", type=int, default=8765)
    check(parser.parse_args().port)
