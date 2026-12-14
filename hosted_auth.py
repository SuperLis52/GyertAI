"""Hosted email and OAuth sign-in, exchanging verified identities for GyertAI sessions."""
import base64
import hashlib
import json
import os
import secrets
from urllib import error, parse, request
from uuid import UUID

from fastapi import APIRouter, HTTPException, Request
from fastapi.responses import RedirectResponse
from pydantic import BaseModel

import accounts
import storage

router = APIRouter()
PROJECT = os.getenv("GYERT_AUTH_URL", "").rstrip("/")
KEY = os.getenv("GYERT_AUTH_KEY", "")
ORIGIN = os.getenv("PUBLIC_BASE_URL", "").rstrip("/")
PROVIDERS = {"google": "Google", "apple": "Apple"}
ENABLED = set(os.getenv("GYERT_AUTH_METHODS", "").lower().split(","))
COOKIE_OPTIONS = {"httponly": True, "secure": True, "samesite": "lax", "path": "/api/signin"}


def available(method):
    return bool(storage.POSTGRES and PROJECT.startswith("https://") and KEY and ORIGIN.startswith("https://")
                and method in ENABLED)


def auth_request(path, body=None, access_token=None):
    headers = {"apikey": KEY, "Content-Type": "application/json"}
    if access_token:
        headers["Authorization"] = "Bearer " + access_token
    req = request.Request(PROJECT + "/auth/v1/" + path,
                          data=json.dumps(body).encode() if body is not None else None,
                          headers=headers)
    try:
        with request.urlopen(req, timeout=12) as result:
            return json.load(result)
    except error.HTTPError as exc:
        status = 429 if exc.code == 429 else 400
        raise HTTPException(status, "Не удалось подтвердить вход. Проверьте код или повторите попытку.") from None
    except (OSError, ValueError):
        raise HTTPException(503, "Сервис входа временно недоступен.") from None


def account_token(session):
    user = auth_request("user", access_token=session["access_token"])
    try:
        if not user.get("email_confirmed_at"):
            raise ValueError
        subject = UUID(user["id"])
    except (ValueError, KeyError, TypeError):
        raise HTTPException(400, "Почта аккаунта не подтверждена.") from None
    identity = "external_" + subject.hex
    accounts.conn.execute(
        "INSERT INTO users (username, login, created_at) VALUES (?, ?, ?) ON CONFLICT(username) DO NOTHING",
        (identity, "gyert_" + subject.hex, accounts._now()),
    )
    accounts.conn.commit()
    return accounts.issue_token(identity)


class EmailRequest(BaseModel):
    email: str


class VerifyRequest(EmailRequest):
    code: str


@router.post("/api/signin/email")
def send_email(data: EmailRequest):
    if not available("email"):
        raise HTTPException(404)
    email = data.email.strip()
    if not (3 <= len(email) <= 254 and "@" in email):
        raise HTTPException(400, "Введите адрес электронной почты.")
    auth_request("otp", {"email": email, "create_user": True})
    return {"ok": True}


@router.post("/api/signin/email/verify")
def verify_email(data: VerifyRequest):
    if not available("email"):
        raise HTTPException(404)
    if not (6 <= len(data.code) <= 10 and data.code.isascii() and data.code.isdecimal()):
        raise HTTPException(400, "Введите код из письма.")
    session = auth_request("verify", {"type": "email", "email": data.email.strip(), "token": data.code})
    return {"token": account_token(session)}


@router.get("/api/signin/oauth/{provider}")
def start_oauth(provider: str):
    if provider not in PROVIDERS or not available(provider):
        raise HTTPException(404)
    verifier = secrets.token_urlsafe(48)
    challenge = base64.urlsafe_b64encode(hashlib.sha256(verifier.encode()).digest()).decode().rstrip("=")
    query = parse.urlencode({"provider": provider, "redirect_to": ORIGIN + "/api/signin/callback",
                            "code_challenge": challenge, "code_challenge_method": "s256"})
    response = RedirectResponse(PROJECT + "/auth/v1/authorize?" + query)
    response.set_cookie("gyert_oauth_verifier", verifier, max_age=600, **COOKIE_OPTIONS)
    return response


@router.get("/api/signin/callback")
def oauth_callback(request: Request, code: str = ""):
    response = RedirectResponse("/?signin=error")
    verifier = request.cookies.get("gyert_oauth_verifier")
    if any(available(provider) for provider in PROVIDERS) and verifier and code:
        try:
            session = auth_request("token?grant_type=pkce", {"auth_code": code, "code_verifier": verifier})
            response = RedirectResponse("/?signin=complete")
            response.set_cookie("gyert_oauth_result", account_token(session), max_age=90, **COOKIE_OPTIONS)
        except HTTPException:
            pass
    response.delete_cookie("gyert_oauth_verifier", **COOKIE_OPTIONS)
    response.headers["Cache-Control"] = "no-store"
    return response


@router.post("/api/signin/complete")
def complete_oauth(request: Request):
    from fastapi.responses import JSONResponse

    token = request.cookies.get("gyert_oauth_result", "")
    response = JSONResponse({"token": token}, headers={"Cache-Control": "no-store"})
    response.delete_cookie("gyert_oauth_result", **COOKIE_OPTIONS)
    return response


class DesktopPassword(BaseModel):
    token: str
    password: str


@router.post("/api/signin/desktop-password")
def desktop_password(data: DesktopPassword):
    identity = accounts.username_by_token(data.token)
    if not identity or not identity.startswith("external_"):
        raise HTTPException(403)
    if not 12 <= len(data.password) <= 128:
        raise HTTPException(400, "Пароль должен содержать от 12 до 128 символов.")
    salt = secrets.token_hex(16)
    accounts.conn.execute(
        "UPDATE users SET password_hash=?, salt=? WHERE username=?",
        (accounts._hash_password(data.password, salt), salt, identity),
    )
    accounts.conn.commit()
    return {"ok": True}

