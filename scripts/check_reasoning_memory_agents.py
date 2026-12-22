"""Browser smoke test for symbolic math, scoped memory, search and local agents."""
import argparse
from playwright.sync_api import sync_playwright, expect


def check(port):
    with sync_playwright() as pw:
        browser = pw.chromium.launch(channel="chrome", headless=True)
        page = browser.new_page(viewport={"width": 1280, "height": 850})
        errors = []
        page.on("pageerror", lambda error: errors.append(str(error)))
        page.goto(f"http://127.0.0.1:{port}/")
        expect(page.locator("#model")).to_contain_text("ATLAS Auto", timeout=15000)
        page.click("#projects")
        page.get_by_role("button", name="New project", exact=True).click()
        page.fill("#project-name", "Reasoning test")
        page.click("#save-project")
        page.evaluate("openMemory()")
        page.check("#project-memory")
        page.check("#remember-me")
        page.check("#cross-memory")
        page.select_option("#scope", "project:Reasoning test")
        # Changing scopes loads the selected scope's saved controls.
        page.check("#project-memory")
        page.check("#remember-me")
        page.check("#cross-memory")
        page.fill("#notes", "Prefer concise equations")
        page.select_option("#note-expiry", "7")
        page.click("#save-notes")
        expect(page.locator("#note-list")).to_contain_text("Prefer concise equations")
        assert page.evaluate("activeNoteText('project:Reasoning test')") == "Prefer concise equations"
        assert page.evaluate("activeNoteText('project:Other project')") == ""
        page.click("#close-tools")
        page.reload()
        page.evaluate("chooseProject('Reasoning test')")
        page.select_option("#depth", "agents")
        page.select_option("#agent-role", "auto")
        page.fill("#question", "solve x^2 = 4")
        page.click("#send")
        expect(page.locator(".message .answer")).to_contain_text("x = -2", timeout=30000)
        expect(page.locator(".agent-workflow")).to_contain_text("Mathematics Agent")
        expect(page.locator("#queue")).to_be_hidden()
        assert page.evaluate("activeChat.entries[0].request.scope") == "project:Reasoning test"
        page.evaluate("openMemory()")
        expect(page.locator("#memory-summary")).to_contain_text("solve x^2 = 4")
        page.fill("#memory-query", "solve")
        page.click("#memory-search")
        expect(page.locator("#memory-results")).to_contain_text("solve x^2 = 4", timeout=90000)
        expect(page.locator("#memory-search-status")).to_contain_text("matches")
        assert "solve x^2" in page.evaluate("crossContext('new-chat','solve equation','project:Reasoning test')")
        assert page.evaluate("crossContext('new-chat','solve equation','project:Other project')") == ""
        # Simulate the configured expiration time passing, then re-open Memory.
        page.evaluate("""() => {
            localStorage.setItem(expiryKey('project:Reasoning test'),
                JSON.stringify([['Prefer concise equations', Date.now()-1000]]));
            openMemory();
        }""")
        expect(page.locator("#notes")).to_have_value("")
        assert page.evaluate("activeNoteText('project:Reasoning test')") == ""
        page.click("#close-tools")
        page.evaluate("document.getElementById('extras').open=true; document.getElementById('research').open=true")
        page.select_option("#task", "math")
        page.fill("#question", "integrate sin(x)")
        page.click("#send")
        expect(page.locator(".message .answer").last).to_contain_text("-cos(x) + C", timeout=30000)
        expect(page.locator("#queue")).to_be_hidden()
        page.select_option("#task", "general")
        page.select_option("#depth", "agents")
        page.select_option("#agent-role", "planning")
        page.fill("#question", "Make a two-step plan to organize a study desk.")
        page.click("#send")
        expect(page.locator(".agent-workflow").last).to_contain_text("Planning Agent", timeout=240000)
        expect(page.locator(".agent-workflow").last).to_contain_text("Verification Agent")
        expect(page.locator("#queue")).to_be_hidden(timeout=240000)
        assert not errors, errors
        print("Symbolic math, project memory, expiry, summary, search, scoped recall and live agent workflow passed.")
        browser.close()


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("--port", type=int, default=8765)
    check(parser.parse_args().port)
