"""Public pages must work without a session, credentials or external services."""

import os
import sys
import tempfile
import unittest
from contextlib import chdir
from datetime import datetime, timezone
from pathlib import Path
from unittest.mock import patch

from fastapi.testclient import TestClient

import public_pages


class PublicPagesTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        # The app normally initializes storage and creates temp_audio on import.
        # Keep both inside a temporary directory, including under test discovery.
        directory = cls.enterClassContext(tempfile.TemporaryDirectory())
        cls.enterClassContext(chdir(directory))
        cls.enterClassContext(patch.dict(os.environ, {
            "GYERT_DATABASE_URL": "",
            "GYERT_DB_PATH": str(Path(directory) / "test.db"),
            "GROQ_API_KEY": "test-only",
        }))
        cls.enterClassContext(patch("dotenv.load_dotenv"))
        cls.enterClassContext(patch.dict(sys.modules))
        for module in ("web_app", "accounts", "storage", "ai_core", "audio_sources", "shared_chat",
                       "voice_library", "web_boundary", "image_study", "documents", "hosted_auth", "max_school"):
            sys.modules.pop(module, None)

        import web_app
        import ai_core

        cls.addClassCleanup(ai_core.conn.close)
        cls.addClassCleanup(web_app.accounts.conn.close)
        cls.client = cls.enterClassContext(TestClient(web_app.app, base_url="https://testserver"))
        cls.app = web_app

    def page(self, path):
        response = self.client.get(path, follow_redirects=False)
        self.assertEqual(response.status_code, 200)
        self.assertTrue(response.headers["content-type"].startswith("text/html"))
        if path not in ("/", "/app"):
            self.assertNotIn("set-cookie", response.headers)
        return response.text

    def test_help_and_health(self):
        self.assertIn('href="/help"', self.page('/'))
        self.assertIn('Код Telegram', self.page('/help'))
        for path in ('/healthz', '/readyz'):
            self.assertEqual(self.client.get(path).json(), {"ok": True})
        with patch.object(self.app.accounts, "conn") as db:
            db.execute.side_effect = RuntimeError('private details')
            response = self.client.get('/readyz')
            self.assertEqual(response.status_code, 503)
            self.assertEqual(response.json(), {"ok": False})

    def test_chat_account_and_settings(self):
        for path in ("/", "/app"):
            with self.subTest(path=path):
                page = self.page(path)
                self.assertIn("GyertAI · Gyert Etc.", page)
                self.assertEqual(page.count(public_pages.footer(new_tab=True)), 3)
                for opening, closing in (
                    ('id="welcome"', "</section>"),
                    ('class="settings-menu"', "</details>"),
                    ('id="acc-modal"', "<script>"),
                ):
                    fragment = page.split(opening, 1)[1].split(closing, 1)[0]
                    self.assertIn(public_pages.footer(new_tab=True), fragment)
                self.assertEqual("telegram-web-app.js" in page, path == "/app")
                self.assertIn(f'settings-support" href="{self.app.SUPPORT_URL}"', page)
                self.assertNotIn("{{SUPPORT_URL}}", page)

    def test_footer_links_and_drafts(self):
        for path in ("/privacy", "/terms", "/about"):
            with self.subTest(path=path):
                page = self.page(path)
                self.assertIn(public_pages.footer(), page)
                self.assertEqual("Проект документа" in page, path != "/about")
                self.assertNotIn("<script", page)
                self.assertIn('<a href="/">', page)
                self.assertIn('href="/privacy">Privacy Policy</a> · ', page)
                self.assertIn('href="/terms">Terms of Service</a> · ', page)
                self.assertIn('href="/about">About Us</a>', page)
                year = datetime.now(timezone.utc).year
                self.assertIn(f"© {year} Gyert Etc. All rights reserved.", page)
                self.assertEqual("Елисей Замотаев" in page, path == "/privacy")
                self.assertIn("Brand owner · Ellis A. G. Zamotti", page)

    def test_alias_and_trailing_slash(self):
        for path, target in (("/legal", "/about"), ("/privacy/", "/privacy"),
                             ("/terms/", "/terms"), ("/about/", "/about")):
            with self.subTest(path=path):
                response = self.client.get(path, follow_redirects=True)
                self.assertEqual(response.status_code, 200)
                self.assertEqual(response.url.path, target)
                self.assertEqual(len(response.history), 1)
                self.assertEqual(response.history[0].status_code, 308 if path == "/legal" else 307)

    def test_actual_models_and_privacy(self):
        about = self.page("/about")
        for model in (self.app.CURRENT_MODEL, self.app.TRANSCRIPTION_MODEL):
            self.assertIn(model, about)
        with patch.object(self.app, "CURRENT_MODEL", "<img onerror=alert()>"):
            self.assertIn("&lt;img onerror=alert()&gt;", self.page("/about"))
        privacy = self.page("/privacy")
        for fact in ("Groq", "localStorage", "xRocket", str(self.app.shared_chat.MAX_TURNS)):
            self.assertIn(fact, privacy)

    def test_year_is_evaluated_when_rendered(self):
        with patch("public_pages.datetime") as clock:
            clock.now.return_value.year = 2032
            for path in ("/", "/app", "/privacy", "/terms", "/about"):
                self.assertIn("© 2032 Gyert Etc.", self.page(path))
