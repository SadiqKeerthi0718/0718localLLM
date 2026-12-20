"""Optional Chrome smoke test for queue recovery. Uses a temporary workspace and stub inference."""
from pathlib import Path
from tempfile import TemporaryDirectory
from threading import Thread
from unittest.mock import patch

from src.application.live import current
from src.application.server import AppServer
from src.application.service import AppError, Workspace


def check(page, workspace):
    errors = []
    attempts = []
    page.on("pageerror", lambda error: errors.append(str(error)))
    page.set_default_timeout(12000)

    def respond(workspace, question, model, turns, *args):
        attempts.append(question)
        if len(attempts) == 1:
            stream = current.get()
            stream.preview = "Interrupted"
            stream.cancelled.wait(6)
            stream.check()
        if question == "retry" and attempts.count(question) == 1:
            raise AppError("Local chat failed.")
        if question == "blocked" and attempts.count(question) == 1:
            raise AppError("Simulated permanent failure")
        if question == "two":
            assert turns[-2]["content"] == "Done one"
        return dict(answer="Done " + question, model_name=model, task_type="general")

    def start(port=0):
        instance = AppServer(("127.0.0.1", port), workspace)
        Thread(target=instance.serve_forever, daemon=True).start()
        return instance

    def send(text):
        page.fill("#question", text)
        page.press("#question", "Enter")
        page.locator("#question:placeholder-shown").wait_for()

    with patch("src.application.general.chat", respond):
        server = start()
        port = server.server_port
        url = f"http://127.0.0.1:{port}"
        try:
            page.goto(url, wait_until="networkidle")
            send("one")
            send("two")
            page.get_by_text("Interrupted", exact=True).wait_for()
            page.goto("about:blank")
        finally:
            server.shutdown()
            for job_id in list(server.jobs.streams):
                server.jobs.cancel(job_id)
            server.server_close()
        server = start(port)
        try:
            page.goto(url, wait_until="networkidle")
            page.locator(".message:nth-child(2) .message-tools").wait_for()
            assert attempts == ["one", "one", "two"]
            send("retry")
            page.locator("#queue").wait_for(state="hidden")
            assert attempts.count("retry") == 2
            send("blocked")
            send("after")
            page.get_by_text("Retry", exact=True).wait_for()
            assert "after" not in attempts
            page.get_by_text("Retry", exact=True).click()
            page.locator("#queue").wait_for(state="hidden")
            assert attempts[-2:] == ["blocked", "after"]
            assert not errors, errors
        finally:
            server.shutdown()
            server.server_close()


if __name__ == "__main__":
    from playwright.sync_api import sync_playwright

    with TemporaryDirectory() as folder, sync_playwright() as playwright:
        ws = Workspace(Path(folder))
        ws.health = lambda: dict(ollama=True, models=["test"])
        browser = playwright.chromium.launch(channel="chrome", headless=True)
        check(browser.new_page(), ws)
        browser.close()
        print("Queue recovery checks passed.")
