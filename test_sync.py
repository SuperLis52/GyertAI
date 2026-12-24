"""Two independent HTTPS clients and one unrelated account. No external API or bot traffic."""
import os
import secrets
import sys
import tempfile
import unittest
import uuid
from contextlib import chdir
from pathlib import Path
from unittest.mock import AsyncMock, patch

from fastapi.testclient import TestClient


class SyncTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        directory = cls.enterClassContext(tempfile.TemporaryDirectory())
        cls.enterClassContext(chdir(directory))
        url = ""
        if os.getenv("GITHUB_ACTIONS") == "true" and os.getenv("GYERT_CI_POSTGRES") == "1":
            url = "postgresql://postgres@127.0.0.1:5432/gyertai_ci"
        cls.enterClassContext(patch.dict(os.environ, {
            "GYERT_DATABASE_URL": url, "GYERT_DB_PATH": str(Path(directory) / "test.db"),
            "GROQ_API_KEY": "test-only", "PUBLIC_BASE_URL": "https://testserver",
        }))
        cls.enterClassContext(patch("dotenv.load_dotenv"))
        cls.enterClassContext(patch.dict(sys.modules))
        for module in ("web_app", "accounts", "storage", "ai_core", "audio_sources", "shared_chat",
                       "voice_library", "image_study", "documents", "hosted_auth", "max_school", "web_boundary"):
            sys.modules.pop(module, None)
        import web_app
        import ai_core
        cls.addClassCleanup(ai_core.conn.close)
        cls.addClassCleanup(web_app.accounts.conn.close)
        cls.app = web_app
        cls.a = web_app.accounts

    def device(self):
        return self.enterContext(TestClient(self.app.app, base_url="https://testserver",
                                            headers={"Origin": "https://testserver"}))

    def account(self):
        username = "test_" + secrets.token_hex(5)
        self.a.conn.execute("INSERT INTO users (username, login) VALUES (?, ?)", (username, username))
        self.a.conn.commit()
        return username

    def test_account_sync_and_private_scope(self):
        phone, laptop, unrelated = self.device(), self.device(), self.device()
        user, other = self.account(), self.account()
        a, b, outsider = (self.a.issue_token(owner) for owner in (user, user, other))
        chat = phone.post("/api/chats", data={"action": "create", "token": a}).json()["chat"]
        def read(device, token, endpoint="history"):
            return device.post("/api/shared/" + endpoint, data={"token": token, "chat": chat})
        self.assertEqual(read(laptop, b).json(), {"turns": [], "revision": "0"})
        with patch.object(self.app, "ask_gyert", AsyncMock(return_value="Test response")) as mock:
            response = phone.post("/api/chat_text", data={
                "token": a, "shared": "true", "chat": chat, "text": "Test request",
                "attachment_text": "private attachment", "attachment_name": "note.txt",
            })
            self.assertEqual(response.status_code, 200)
            mock.assert_awaited_once()
        revision = read(laptop, b, "revision").json()
        self.assertEqual(list(revision), ["revision"])
        self.assertNotEqual(revision["revision"], "0")
        saved = read(laptop, b).json()
        self.assertEqual(saved["revision"], revision["revision"])
        self.assertEqual(len(saved["turns"]), 1)
        turn = saved["turns"][0]
        self.assertEqual(turn["reply"], "Test response")
        self.assertEqual(turn["user_text"], "Test request")
        self.assertEqual(read(unrelated, outsider).status_code, 404)
        self.assertEqual(read(unrelated, outsider, "revision").status_code, 404)
        self.assertEqual(read(unrelated, "").status_code, 401)
        for token, status in ((b, 200), (outsider, 404)):
            data = {"token": token, "chat": chat, "id": turn["media_id"]}
            media = laptop.post("/api/shared/attachment", data=data)
            self.assertEqual(media.status_code, status)
            if status == 200:
                self.assertEqual(media.content, b"private attachment")
        self.a.drop_token(a)
        self.assertEqual(read(phone, a).status_code, 401)
        self.assertEqual(read(laptop, b).json(), saved)
        self.assertEqual(read(self.device(), self.a.issue_token(user)).json(), saved)

    def test_guest_cookie_isolates_history_and_clear(self):
        one, two = self.device(), self.device()
        response = one.get("/")
        cookie = response.headers["set-cookie"]
        for flag in ("Secure", "HttpOnly", "SameSite=lax", "Path=/"):
            self.assertIn(flag, cookie)
        data = {"text": "test", "session_id": "web_old"}
        with patch.object(self.app, "ask_gyert", AsyncMock(return_value="OK")) as ask:
            for client in (one, two, one):
                self.assertEqual(client.post("/api/chat_text", data=data).status_code, 200)
            x, y, z = (call.args[0] for call in ask.await_args_list)
            self.assertNotEqual(x, y)
            self.assertEqual(z, x)
            self.assertTrue(x.startswith("web.v2:"))
            self.assertNotIn("web_old", x)
            invalid = one.post("/api/chat_text", data={**data, "token": secrets.token_hex()})
            self.assertEqual(invalid.status_code, 401)
            self.assertEqual(ask.await_count, 3)
        with patch.object(self.app, "clear_history") as clear:
            self.assertEqual(two.post("/api/clear", data=data).status_code, 200)
            clear.assert_called_once_with(y)
        forbidden = one.post("/api/clear", data=data, headers={"Origin": "https://other.invalid"})
        self.assertEqual(forbidden.status_code, 403)

    def test_temporary_chat_cannot_write_account_history(self):
        device = self.device()
        token = self.a.issue_token(self.account())
        data = {"temporary": "true", "text": "local", "token": token}
        with patch.object(self.app, "ask_gyert", AsyncMock(return_value="OK")) as ask:
            self.assertEqual(device.post("/api/chat_text", data=data).status_code, 200)
            self.assertEqual(ask.await_args.kwargs["context"], [])
            self.assertEqual(device.post("/api/chat_text", data={**data, "shared": "true"}).status_code, 400)
        saved = device.post("/api/shared/history", data={"token": token})
        self.assertEqual(saved.json(), {"turns": [], "revision": "0"})

    def test_limits_and_private_media(self):
        device = self.device()
        identity = "guest:" + secrets.token_hex()
        for _ in range(self.a.FREE_DAILY_LIMIT):
            self.assertTrue(self.a.consume_request(identity)[0])
        self.assertEqual(self.a.consume_request(identity), (False, 0))
        denied = device.post("/api/account/login", json={"login": "x"*34000})
        self.assertEqual(denied.status_code, 413)
        for name in ("in_test.wav", "test.working", "test.pending", "bot.mp3"):
            Path("temp_audio", name).write_bytes(b"synthetic")
            self.assertEqual(device.get("/audio/" + name).status_code, 404)
        name = uuid.uuid4().hex + ".mp3"
        path = Path("temp_audio", name)
        path.write_bytes(b"synthetic")
        audio = device.get("/audio/" + name)
        self.assertEqual(audio.status_code, 200)
        self.assertIn("no-store", audio.headers["cache-control"])
        os.utime(path, (1, 1))
        self.assertEqual(device.get("/audio/" + name).status_code, 404)
        self.assertEqual(device.get("/api/voice/stream/" + name[:-4]).status_code, 404)
