"""Chromium integration with TestClient. No listener, production accounts or external calls."""
import os
import secrets
import tempfile
from contextlib import chdir
from pathlib import Path
from unittest.mock import patch
from urllib.parse import urlsplit

from fastapi.testclient import TestClient
from playwright.sync_api import expect, sync_playwright


def run():
    from web_app import app
    import accounts
    import ai_core

    base = "https://testserver"
    name = "test_" + secrets.token_hex(4)
    salt = secrets.token_hex(16)
    password = secrets.token_urlsafe(24)
    accounts.conn.execute(
        "INSERT INTO users (username,login,password_hash,salt) VALUES (?,?,?,?)",
        (name, name, accounts._hash_password(password, salt), salt),
    )
    accounts.conn.commit()
    with TestClient(app, base_url=base) as a, TestClient(app, base_url=base) as b, sync_playwright() as pw:
        browser = pw.chromium.launch()
        errors = []

        def device(api, width):
            context = browser.new_context(viewport={"width": width, "height": 780}, service_workers="block")

            def send(route):
                req = route.request
                parsed = urlsplit(req.url)
                if parsed.netloc != "testserver":
                    errors.append("Unexpected third party")
                    route.abort()
                    return
                result = api.request(req.method, parsed.path, content=req.post_data_buffer,
                                     headers={k: v for k, v in req.headers.items()
                                              if k in {"origin", "content-type", "accept"}})
                if result.status_code >= 400:
                    errors.append((parsed.path, result.status_code))
                route.fulfill(status=result.status_code, body=result.content,
                              headers={k: v for k, v in result.headers.items() if k != "content-length"})

            context.route("**/*", send)
            page = context.new_page()
            page.on("pageerror", lambda exc: errors.append(exc.name))
            page.goto(base)
            page.locator("button[onclick='openAccount()']").click()
            page.locator("#l-login").fill(name)
            page.locator("#l-pass").fill(password)
            page.locator("#pane-login button").click()
            expect(page.locator("#acc-login")).to_have_text(name)
            page.locator("button[onclick='closeAccount()']").click()
            expect(page.locator("#shared-chat-label")).to_be_visible()
            return page

        with patch.object(ai_core, "_chat", side_effect=AssertionError("unexpected provider")), \
                patch.object(ai_core, "stream_model", side_effect=AssertionError("unexpected provider")):
            phone = device(a, 390)
            desktop = device(b, 1280)
            field = desktop.locator("#text-input")
            field.fill("Не стирать черновик")
            phone.locator("#text-input").fill("Кто создал GyertAI?")
            phone.locator("#text-input").press("Enter")
            expect(phone.locator("#chat-inner .row.ai")).to_contain_text("Ellis A. G. Zamotti")
            desktop.bring_to_front()
            desktop.dispatch_event("body", "focus")
            expect(field).to_have_value("Не стирать черновик")
            field.fill("")
            desktop.evaluate("window.dispatchEvent(new Event('online'))")
            expect(desktop.locator("#chat-inner .row.ai")).to_contain_text("Ellis A. G. Zamotti")
            desktop.reload()
            expect(desktop.locator("#chat-inner .row.ai")).to_have_count(1)
            phone.locator("button[onclick='openAccount()']").click()
            phone.locator("#session-manager summary").click()
            expect(phone.locator("#session-rows .acc-line")).to_have_count(2)
            phone.locator("#session-password").fill(password)
            phone.locator("#end-others").click()
            expect(phone.locator("#session-rows .acc-line")).to_have_count(1)
            desktop.evaluate("window.dispatchEvent(new Event('online'))")
            expect(desktop.locator("#chat-inner .row.ai")).to_have_count(0)
            assert errors == [("/api/shared/revision", 401)], errors
            browser.close()


if __name__ == "__main__":
    with tempfile.TemporaryDirectory() as work, chdir(work), patch("dotenv.load_dotenv"), \
            patch.dict(os.environ, {"GYERT_DATABASE_URL": "", "GYERT_DB_PATH": str(Path(work) / "qa.db"),
                                   "GROQ_API_KEY": "test-only", "PUBLIC_BASE_URL": "https://testserver"}):
        run()
    print("Two-device browser sync passed")
