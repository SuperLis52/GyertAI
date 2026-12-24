"""Identity regression tests. No provider, production DB, messages or real credentials."""
import hashlib
import hmac
import json
import os
import secrets
import sys
import unittest
from unittest.mock import patch
from urllib.parse import urlencode


class IdentityBoundaryTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        synthetic_db = ""
        if os.getenv("GITHUB_ACTIONS") == "true" and os.getenv("GYERT_CI_POSTGRES") == "1":
            synthetic_db = "postgresql://postgres@127.0.0.1:5432/gyertai_ci"
        cls.enterClassContext(patch.dict(os.environ, {
            "GYERT_DATABASE_URL": synthetic_db, "GYERT_DB_PATH": ":memory:",
            "BOT_TOKEN": secrets.token_hex(), "VERIFY_BOT_TOKEN": secrets.token_hex(),
        }))
        cls.enterClassContext(patch("dotenv.load_dotenv"))
        cls.enterClassContext(patch.dict(sys.modules))
        for module in ("accounts", "storage", "hosted_auth"):
            sys.modules.pop(module, None)
        import accounts
        import hosted_auth
        cls.a = accounts
        cls.hosted = hosted_auth
        cls.addClassCleanup(accounts.conn.close)

    def setUp(self):
        self.sender = self.enterContext(patch.object(self.a, "send_telegram_message", return_value=True))
        self.now = self.enterContext(patch.object(self.a, "_now", return_value=2000000000))
        self.name = "user" + secrets.token_hex(5)
        self.password = secrets.token_urlsafe(24)
        self.chat = "12345"

    def issue_code(self):
        self.a.link_verify_chat(self.name, self.chat)
        with patch("secrets.randbelow", return_value=12345):
            self.assertTrue(self.a.send_login_code(self.name)[0])
        self.assertIn("012345", self.sender.call_args.args[1])
        self.assertEqual(self.sender.call_args.args[0], self.chat)

    def register(self, code="012345"):
        return self.a.register(self.name, code, self.name, self.password)[0]

    def test_group_rejected_even_for_old_record(self):
        self.a.link_verify_chat(self.name, "-101")
        self.assertIsNone(self.a.verify_chat_id_of(self.name))
        self.a.conn.execute("INSERT INTO users (username, verify_chat_id) VALUES (?,?)", (self.name, "-101"))
        self.a.conn.commit()
        self.assertFalse(self.a.send_login_code(self.name)[0])
        self.sender.assert_not_called()

    def test_registration_single_use_rate_and_recipient(self):
        self.issue_code()
        self.assertFalse(self.a.send_login_code(self.name)[0])
        self.sender.assert_called_once()
        row = self.a.conn.execute("SELECT code FROM login_codes WHERE username=?", (self.name,)).fetchone()
        self.assertNotEqual(row["code"], "012345")
        self.assertTrue(self.register())
        self.a.link_telegram(self.name, "99999")
        self.assertEqual(self.a.chat_id_of(self.name), self.chat)
        self.assertFalse(self.register())
        self.assertEqual(self.a.authenticate(self.name, self.password), self.name)
        self.assertIsNone(self.a.authenticate(self.name, "wrong"))

    def test_code_bound_to_private_chat(self):
        self.issue_code()
        self.a.link_verify_chat(self.name, "98765")
        self.assertFalse(self.register())

    def test_bad_attempt_limit_expiry_and_failed_delivery(self):
        self.issue_code()
        for _ in range(5):
            self.assertFalse(self.register("000000"))
        self.assertFalse(self.register())
        self.now.return_value += 60
        self.issue_code()
        self.now.return_value += self.a.CODE_TTL
        self.assertFalse(self.register())
        self.sender.return_value = False
        with patch("secrets.randbelow", return_value=12345):
            self.assertFalse(self.a.send_login_code(self.name)[0])
        self.assertFalse(self.register())

    def test_legacy_and_new_session_tokens(self):
        old = secrets.token_urlsafe(24)
        self.a.conn.execute("INSERT INTO auth_tokens VALUES (?,?,?)", (old, self.name, self.now()))
        self.a.conn.commit()
        new = self.a.issue_token(self.name)
        stored = [r["token"] for r in self.a.conn.execute(
            "SELECT token FROM auth_tokens WHERE username=?", (self.name,)).fetchall()]
        self.assertNotIn(new, stored)
        self.assertIsNone(self.a.username_by_token(next(v for v in stored if v != old)))
        for token in (new, old):
            self.assertEqual(self.a.username_by_token(token), self.name)
            self.a.drop_token(token)
            self.assertIsNone(self.a.username_by_token(token))

    def test_signed_mini_app_date_and_duplicate_fields(self):
        def signed(delta):
            params = {"auth_date": str(self.now() + delta), "user": json.dumps({"id": 12345, "username": self.name})}
            message = "\n".join(f"{key}={value}" for key, value in sorted(params.items()))
            secret = hmac.new(b"WebAppData", self.a.BOT_TOKEN.encode(), hashlib.sha256).digest()
            params["hash"] = hmac.new(secret, message.encode(), hashlib.sha256).hexdigest()
            return urlencode(params)
        valid = signed(0)
        self.assertEqual(self.a.telegram_user_from_init_data(valid)["username"], self.name)
        for data in [signed(-3601), signed(31), valid + "&user=", "auth_date=0&" + valid, [], valid[:-2]]:
            self.assertIsNone(self.a.telegram_user_from_init_data(data))

    def test_no_auto_link_for_matching_email(self):
        self.issue_code()
        self.assertTrue(self.register())
        subject = secrets.token_hex(16)
        payload = {"email": self.name + "@example.invalid", "id": subject}
        with patch.object(self.hosted, "auth_request", return_value=payload):
            with self.assertRaises(self.hosted.HTTPException):
                self.hosted.account_token({"access_token": secrets.token_urlsafe()})
            payload["email_confirmed_at"] = "2026-01-01"
            token = self.hosted.account_token({"access_token": secrets.token_urlsafe()})
        self.assertEqual(self.a.username_by_token(token), "external_" + subject)
        self.assertEqual(self.a.authenticate(self.name, self.password), self.name)

    def test_session_handles_scope_and_password_proof(self):
        self.issue_code()
        self.assertTrue(self.register())
        current, second, third = [self.a.issue_token(self.name) for _ in range(3)]
        other = self.a.issue_token(self.name + "_unrelated")
        data = self.a.account_sessions(current)
        self.assertTrue(data["can_revoke"])
        self.assertEqual(len(data["sessions"]), 3)
        self.assertNotIn(current, str(data))
        self.assertNotIn(self.a._token_digest(second), str(data))
        self.assertEqual(sum(s["current"] for s in data["sessions"]), 1)
        handle = next(s["id"] for s in self.a.account_sessions(second)["sessions"] if s["current"])
        self.assertIsNone(self.a.username_by_token(handle))
        self.assertIn("error", self.a.revoke_sessions(current, "others", "wrong"))
        self.assertIn("error", self.a.revoke_sessions(current, self.a._session_ref(self.a._token_digest(other)),
                                                      self.password))
        self.assertEqual(self.a.revoke_sessions(current, handle, self.password)["revoked"], 1)
        self.assertIsNone(self.a.username_by_token(second))
        self.assertIsNone(self.a.revoke_sessions(second, "others", self.password))
        self.assertEqual(self.a.revoke_sessions(current, "others", self.password)["revoked"], 1)
        self.assertIsNone(self.a.username_by_token(third))
        self.assertEqual(self.a.username_by_token(current), self.name)
        self.assertEqual(self.a.username_by_token(other), self.name + "_unrelated")

    def test_rate_limit(self):
        for _ in range(10):
            self.assertTrue(self.a.allow_attempt(self.name, 10))
        self.assertFalse(self.a.allow_attempt(self.name, 10))
