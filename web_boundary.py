"""HTTP boundaries shared by the browser and the existing desktop client."""
import hashlib
import re
import secrets

from fastapi import HTTPException, Request
from starlette.datastructures import MutableHeaders
from starlette.responses import JSONResponse, Response

import accounts

GUEST = "__Host-gyertai-guest"
# A conversation selector never authorizes access by itself.
_GUEST_TOKEN = re.compile(r"[A-Za-z0-9_-]{43}")
_REGISTRATION = frozenset({
    "/api/account/login", "/api/account/send_code", "/api/account/register", "/api/account/sessions/revoke",
    "/api/signin/email", "/api/signin/email/verify", "/api/app/auth",
})
_MEDIA = {"/api/voice", "/api/photo", "/api/document", "/api/esp32_audio"}


class WebBoundary:
    def __init__(self, app):
        self.app = app

    async def __call__(self, scope, receive, send):
        if scope["type"] != "http":
            return await self.app(scope, receive, send)
        request = Request(scope)
        path = request.url.path.rstrip("/") or "/"
        cookie = None
        if request.method not in {"GET", "HEAD", "OPTIONS"} and path.startswith("/api/"):
            origin = request.headers.get("origin")
            expected = accounts.PUBLIC_BASE_URL or "https://gyertai.onrender.com"
            if origin is not None and origin != expected:
                return await JSONResponse({"error": "Недопустимый источник."}, 403)(scope, receive, send)
            if path in _REGISTRATION:
                host = request.client.host if request.client else "unknown"
                if not accounts.allow_attempt(("auth", host), 45):
                    return await JSONResponse({"error": "Повторите через минуту."}, 429)(scope, receive, send)
            # Refuse unbounded bodies before multipart parsing. Render and requests
            # supply Content-Length for the FormData and JSON used by both clients.
            max_size = (21 if path in _MEDIA else 2) * 1024 * 1024
            if path in _REGISTRATION:
                max_size = 32768
            length = request.headers.get("content-length", "")
            if not re.fullmatch(r"[0-9]{1,10}", length) or int(length) > max_size:
                return await JSONResponse({"error": "Проверьте размер запроса."}, 413)(scope, receive, send)

        if path in {"/", "/app", "/api/chat_text", "/api/voice", "/api/photo", "/api/clear",
                    "/api/analyses/continue", "/api/esp32_audio"}:
            token = request.cookies.get(GUEST, "")
            if not _GUEST_TOKEN.fullmatch(token):
                token = secrets.token_urlsafe(32)
                result = Response()
                result.set_cookie(GUEST, token, secure=True, httponly=True, samesite="lax",
                                  path="/", max_age=30 * 86400)
                cookie = result.headers["set-cookie"]
            request.state.guest = hashlib.sha256(token.encode()).hexdigest()

        async def secured(message):
            if message["type"] == "http.response.start":
                headers = MutableHeaders(scope=message)
                headers["Referrer-Policy"] = "no-referrer"
                headers["X-Content-Type-Options"] = "nosniff"
                if path != "/app":
                    headers["X-Frame-Options"] = "DENY"
                if path.startswith(("/api/", "/audio/")) or path in ("/", "/app"):
                    headers["Cache-Control"] = "private, no-store"
                if cookie:
                    headers.append("set-cookie", cookie)
            await send(message)

        await self.app(scope, receive, secured)


def web_identity(request, token):
    if token:
        username = accounts.username_by_token(token)
        if not username or not accounts.has_account(username):
            raise HTTPException(401, "Войдите в аккаунт снова.")
        return "user:" + username
    return "guest:" + request.state.guest


def memory_key(identity, selector):
    if not selector or len(selector) > 160:
        raise HTTPException(400, "Недопустимый идентификатор сеанса.")
    key = hashlib.sha256((identity + "\0" + selector).encode()).hexdigest()
    return "web.v2:" + key
