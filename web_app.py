import os
import re
import time
from pathlib import Path
import base64
import json
from fastapi.responses import RedirectResponse, StreamingResponse
import uuid
import asyncio
from fastapi import BackgroundTasks, FastAPI, UploadFile, File, Form, HTTPException, Request, Response
from fastapi.responses import HTMLResponse, FileResponse, JSONResponse
from web_boundary import WebBoundary, memory_key, web_identity
from groq import RateLimitError
from starlette.background import BackgroundTask
from ai_core import (
    ask_gyert, is_conference_command,
    image_url,
    provider_image,
    analyze_transcript,
    enhance_image_prompt,
    speech_to_text,
    text_to_speech,
    clear_history,
    logo_path,
)
import accounts
import voice_library
import shared_chat
import hosted_auth
from weakref import WeakValueDictionary
from audio_sources import analyze_audio_sources
from image_study import MAX_IMAGE_BYTES, analyze_image, prepare_image
from ai_core import AUDIO_ACTIONS, CURRENT_MODEL, TRANSCRIPTION_MODEL
import public_pages

from max_school import router as max_router
app = FastAPI(title="GyertAI · Gyert Etc.")
app.include_router(max_router)
app.include_router(hosted_auth.router)
from documents import router as document_router
app.include_router(document_router)
os.makedirs("temp_audio", exist_ok=True)
app.add_middleware(WebBoundary)


def fresh_audio(path):
    return path.is_file() and time.time() - path.stat().st_mtime < 3600


@app.get("/audio/{filename}", include_in_schema=False)
def completed_audio(filename: str):
    if not re.fullmatch(r"(?:[a-f0-9]{32}|[a-f0-9]{8}(?:-[a-f0-9]{4}){3}-[a-f0-9]{12})\.mp3", filename):
        raise HTTPException(404)
    path = Path("temp_audio") / filename
    if not fresh_audio(path):
        raise HTTPException(404)
    return FileResponse(path, media_type="audio/mpeg")


SUPPORT_URL = "/help"

# Рисование картинок доступно только по команде /draw — как и в Telegram-боте.
DRAW_COMMAND = "/draw"

def draw_prompt(text: str):
    """Возвращает описание картинки, если человек ввёл /draw, иначе None."""
    stripped = (text or "").strip()
    if stripped.lower().startswith(DRAW_COMMAND):
        return stripped[len(DRAW_COMMAND):].strip(" :,-—")
    return None

HTML_TEMPLATE = """
<!DOCTYPE html>
<html lang="ru">
<head>
<meta charset="UTF-8">
<meta name="viewport" content="width=device-width, initial-scale=1.0">
<script>document.documentElement.dataset.theme = localStorage.getItem('gyert_theme') || 'light';</script>
<title>GyertAI · Gyert Etc.</title>
<meta name="description" content="GyertAI — ИИ-помощник бренда Gyert Etc. для работы с текстами, документами, изображениями и аудио.">
<!--{{FAVICON}}-->
<!--{{TELEGRAM_SDK}}-->
<style>
    :root {
        --bg: #05070d;
        --panel: #0b101a;
        --panel-2: #121a28;
        --border: #1e293b;
        --accent: #22d3ee;
        --accent-2: #0ea5e9;
        --accent-3: #0369a1;
        --text: #e6edf7;
        --muted: #7b8aa3;
        --faint: #3f4b60;
        --user: #0ea5e9;
        --mono: "Consolas", "JetBrains Mono", "Courier New", ui-monospace, monospace;
    }
    * { box-sizing: border-box; margin: 0; padding: 0; }
    html, body { height: 100%; }
    body {
        background: var(--bg); color: var(--text);
        font-family: "Segoe UI", -apple-system, BlinkMacSystemFont, Roboto, sans-serif;
        display: flex; flex-direction: column; overflow: hidden;
    }
    /* Фон: свечения, техносетка и бегущая линия сканирования */
    .bg-glow {
        position: fixed; inset: 0; pointer-events: none; z-index: 0;
        background:
            radial-gradient(620px 320px at 15% -5%, rgba(34, 211, 238, 0.16), transparent 70%),
            radial-gradient(720px 360px at 92% 0%, rgba(14, 165, 233, 0.13), transparent 70%),
            radial-gradient(900px 520px at 50% 118%, rgba(168, 85, 247, 0.10), transparent 70%);
    }
    .bg-grid {
        position: fixed; inset: 0; pointer-events: none; z-index: 0; opacity: 0.55;
        background-image:
            linear-gradient(rgba(34, 211, 238, 0.06) 1px, transparent 1px),
            linear-gradient(90deg, rgba(34, 211, 238, 0.06) 1px, transparent 1px);
        background-size: 46px 46px;
        -webkit-mask-image: radial-gradient(circle at 50% 32%, #000 18%, transparent 78%);
        mask-image: radial-gradient(circle at 50% 32%, #000 18%, transparent 78%);
    }
    .bg-scan {
        position: fixed; left: 0; right: 0; height: 150px; z-index: 0; pointer-events: none;
        background: linear-gradient(180deg, transparent, rgba(34, 211, 238, 0.055), transparent);
        animation: scan 11s linear infinite;
    }

    /* Шапка */
    .topbar {
        position: relative; z-index: 2;
        display: flex; align-items: center; justify-content: space-between; gap: 16px;
        padding: 14px 26px; background: rgba(11, 16, 26, 0.86);
        border-bottom: 1px solid var(--border); backdrop-filter: blur(14px);
        box-shadow: 0 1px 0 rgba(34, 211, 238, 0.16), 0 18px 44px rgba(0, 0, 0, 0.42);
    }
    .brand { display: flex; align-items: center; gap: 14px; }
    .brand-logo {
        height: 44px; width: auto; max-width: 130px; object-fit: contain;
        filter: drop-shadow(0 0 14px rgba(34, 211, 238, 0.55));
    }
    .brand-orb {
        position: relative; width: 42px; height: 42px; border-radius: 50%;
        background: radial-gradient(circle at 32% 30%, #67e8f9, #22d3ee 40%, #0369a1 100%);
        box-shadow: 0 0 24px rgba(34, 211, 238, 0.6), inset 0 0 14px rgba(4, 18, 26, 0.5);
        animation: breathe 4s ease-in-out infinite;
    }
    .brand-orb::after {
        content: ""; position: absolute; inset: -7px; border-radius: 50%;
        border: 1px solid rgba(34, 211, 238, 0.35);
        animation: breathe 4s ease-in-out infinite;
    }
    .brand-name {
        font-family: var(--mono); font-size: 1.2rem; font-weight: 700;
        letter-spacing: 4px; color: var(--accent);
        text-shadow: 0 0 18px rgba(34, 211, 238, 0.55);
    }
    .brand-tag {
        font-family: var(--mono); font-size: 0.63rem; color: var(--muted);
        letter-spacing: 2.4px; text-transform: uppercase; margin-top: 3px;
    }
    .top-btns { display: flex; gap: 10px; align-items: center; }
    .btn {
        border: none; cursor: pointer; border-radius: 22px; padding: 10px 18px;
        font-size: 0.86rem; font-weight: 600; font-family: inherit; transition: 0.2s;
        text-decoration: none; display: inline-block; white-space: nowrap;
    }
    .btn-live {
        background: linear-gradient(135deg, #22d3ee, #0369a1); color: #04121a;
        box-shadow: 0 0 22px rgba(34, 211, 238, 0.35);
    }
    .btn-live:hover { filter: brightness(1.12); box-shadow: 0 0 30px rgba(34, 211, 238, 0.55); }
    .btn-clear {
        background: linear-gradient(180deg, rgba(18, 26, 40, 0.95), rgba(11, 16, 26, 0.95));
        color: var(--muted); border: 1px solid var(--border);
    }
    .btn-clear:hover { color: var(--accent); border-color: rgba(34, 211, 238, 0.45); }
    .btn-help {
        font-family: var(--mono); font-size: 0.72rem; letter-spacing: 1.4px;
        text-transform: uppercase; padding: 10px 16px;
    }

    /* Окно аккаунта */
    .modal-backdrop {
        display: none; position: fixed; inset: 0; z-index: 200; padding: 20px;
        background: rgba(2, 6, 12, 0.78); backdrop-filter: blur(6px);
        align-items: center; justify-content: center;
    }
    .modal-backdrop.active { display: flex; }
    .modal {
        width: 100%; max-width: 430px; max-height: 90vh; overflow-y: auto;
        background: var(--panel); border: 1px solid var(--border); border-radius: 18px;
        padding: 24px; box-shadow: 0 24px 60px rgba(0, 0, 0, 0.55);
    }
    .modal h3 { color: var(--accent); letter-spacing: 2px; font-size: 1rem; margin-bottom: 16px; }
    .tabs { display: flex; gap: 8px; margin-bottom: 14px; }
    .tab {
        flex: 1; padding: 9px; border-radius: 12px; cursor: pointer; font-family: inherit;
        font-size: 0.85rem; color: var(--muted); background: transparent; border: 1px solid var(--border);
    }
    .tab.active { color: #04121a; background: linear-gradient(135deg, #22d3ee, #0369a1); border-color: transparent; font-weight: 600; }
    .field {
        width: 100%; margin-bottom: 10px; padding: 12px 14px; border-radius: 12px;
        border: 1px solid var(--border); background: var(--panel-2); color: var(--text);
        font-family: inherit; font-size: 0.92rem; outline: none;
    }
    .field:focus { border-color: rgba(34, 211, 238, 0.5); }
    .modal .btn { width: 100%; margin-bottom: 8px; }
    .acc-line {
        display: flex; justify-content: space-between; gap: 12px; font-size: 0.88rem;
        padding: 8px 0; border-bottom: 1px solid var(--border);
    }
    .acc-line b { color: var(--accent); font-weight: 600; }
    .hint { font-size: 0.76rem; color: var(--muted); line-height: 1.5; margin-bottom: 8px; }
    .acc-msg { font-size: 0.82rem; color: #fca5a5; min-height: 18px; margin-bottom: 6px; }
    .acc-msg.good { color: #6ee7b7; }

    /* Лента диалога */
    .chat-area {
        position: relative; z-index: 1; flex: 1; overflow-y: auto;
        padding: 26px 20px 12px; display: flex; flex-direction: column; gap: 16px;
        scroll-behavior: smooth;
    }
    .chat-inner { width: 100%; max-width: 820px; margin: 0 auto; display: flex; flex-direction: column; gap: 16px; }
    .row { display: flex; gap: 12px; align-items: flex-end; animation: rise 0.28s ease; }
    .row.user { flex-direction: row-reverse; }
    .avatar {
        flex: 0 0 34px; width: 34px; height: 34px; border-radius: 50%;
        display: flex; align-items: center; justify-content: center;
        font-size: 0.68rem; font-weight: 700; letter-spacing: 0.5px;
    }
    .row.ai .avatar {
        background: radial-gradient(circle at 32% 30%, #67e8f9, #0ea5e9 70%); color: #04121a;
        box-shadow: 0 0 16px rgba(34, 211, 238, 0.45);
    }
    .row.user .avatar { background: var(--panel-2); border: 1px solid var(--border); color: var(--muted); }
    .bubble {
        max-width: 76%; padding: 13px 17px; border-radius: 16px; line-height: 1.55;
        font-size: 0.96rem; white-space: pre-wrap; word-break: break-word;
    }
    .row.ai .bubble {
        background: linear-gradient(180deg, rgba(17, 24, 39, 0.92), rgba(11, 16, 26, 0.94));
        border: 1px solid var(--border); border-left: 2px solid rgba(34, 211, 238, 0.55);
        border-bottom-left-radius: 5px; box-shadow: 0 12px 30px rgba(0, 0, 0, 0.38);
    }
    .row.user .bubble {
        background: linear-gradient(135deg, #0ea5e9, #0369a1); color: #f0f9ff;
        border-bottom-right-radius: 5px; box-shadow: 0 0 24px rgba(14, 165, 233, 0.3);
    }
    .bubble img { display: block; margin-top: 12px; max-width: 100%; border-radius: 12px; }
    /* Голосовой ответ — проигрывается по нажатию, как голосовое в Telegram */
    .voice {
        display: flex; align-items: center; gap: 10px; min-width: 220px; max-width: 330px;
    }
    .voice-play {
        flex: 0 0 34px; width: 34px; height: 34px; border-radius: 50%; border: none;
        cursor: pointer; background: linear-gradient(135deg, #22d3ee, #0369a1);
        color: #04121a; font-size: 0.8rem; line-height: 1; transition: 0.2s;
        box-shadow: 0 0 16px rgba(34, 211, 238, 0.35);
    }
    .voice-play:hover { filter: brightness(1.12); }
    .voice-wave { flex: 1; display: flex; align-items: center; gap: 2px; height: 26px; }
    .voice-wave i { flex: 1; min-width: 2px; border-radius: 2px; background: rgba(34, 211, 238, 0.28); }
    .voice-wave i.on { background: var(--accent); }
    .voice-time {
        font-family: var(--mono); font-size: 0.68rem; color: var(--muted);
        min-width: 32px; text-align: right;
    }
    .voice-text {
        margin-top: 11px; padding-top: 10px; font-size: 0.88rem; line-height: 1.5;
        color: var(--muted); border-top: 1px solid var(--border); white-space: pre-wrap;
    }
    .typing span {
        display: inline-block; width: 7px; height: 7px; margin-right: 5px; border-radius: 50%;
        background: var(--accent); opacity: 0.4; animation: blink 1.2s infinite;
    }
    .typing span:nth-child(2) { animation-delay: 0.2s; }
    .typing span:nth-child(3) { animation-delay: 0.4s; margin-right: 0; }

    /* Панель ввода */
    .composer {
        position: relative; z-index: 2;
        padding: 12px 20px 14px; background: rgba(11, 16, 26, 0.92);
        border-top: 1px solid var(--border); backdrop-filter: blur(14px);
        box-shadow: 0 -1px 0 rgba(34, 211, 238, 0.14);
    }
    .composer-hud {
        max-width: 820px; margin: 0 auto 9px; display: flex; gap: 16px;
        flex-wrap: wrap; justify-content: center;
        font-family: var(--mono); font-size: 0.62rem; letter-spacing: 1.6px;
        text-transform: uppercase; color: var(--faint);
    }
    .composer-hud b { color: var(--muted); font-weight: 600; }
    /* Ползунок голосовых ответов */
    .switch {
        display: inline-flex; align-items: center; gap: 8px; cursor: pointer;
        font-family: var(--mono); font-size: 0.62rem; letter-spacing: 1.6px;
        text-transform: uppercase; color: var(--faint);
    }
    .switch input { display: none; }
    .switch-track {
        position: relative; flex: 0 0 34px; width: 34px; height: 18px; border-radius: 10px;
        background: var(--panel-2); border: 1px solid var(--border); transition: 0.2s;
    }
    .switch-thumb {
        position: absolute; top: 2px; left: 2px; width: 12px; height: 12px;
        border-radius: 50%; background: var(--faint); transition: 0.2s;
    }
    .switch input:checked + .switch-track {
        background: linear-gradient(135deg, #22d3ee, #0369a1); border-color: transparent;
        box-shadow: 0 0 14px rgba(34, 211, 238, 0.35);
    }
    .switch input:checked + .switch-track .switch-thumb { left: 18px; background: #04121a; }
    .switch input:checked ~ .switch-label { color: var(--accent); }
    .composer-inner {
        max-width: 820px; margin: 0 auto; display: flex; gap: 10px; align-items: center;
        background: linear-gradient(180deg, rgba(18, 26, 40, 0.95), rgba(11, 16, 26, 0.95));
        border: 1px solid var(--border); border-radius: 26px; padding: 6px 6px 6px 20px;
        box-shadow: inset 0 0 22px rgba(34, 211, 238, 0.05);
    }
    .composer-inner:focus-within {
        border-color: rgba(34, 211, 238, 0.5);
        box-shadow: 0 0 0 3px rgba(34, 211, 238, 0.09), inset 0 0 24px rgba(34, 211, 238, 0.08);
    }
    #text-input {
        flex: 1; background: transparent; border: none; outline: none;
        color: var(--text); font-size: 0.98rem; font-family: inherit; padding: 10px 0;
    }
    #text-input::placeholder { color: #55627a; }
    .icon-btn {
        flex: 0 0 42px; width: 42px; height: 42px; border-radius: 50%; border: none; cursor: pointer;
        background: linear-gradient(135deg, #22d3ee, #0369a1); color: #04121a;
        font-size: 1rem; font-weight: 700; transition: 0.2s;
        box-shadow: 0 0 18px rgba(34, 211, 238, 0.35);
    }
    .icon-btn:hover { filter: brightness(1.12); box-shadow: 0 0 26px rgba(34, 211, 238, 0.55); }
    .authors {
        max-width: 820px; margin: 9px auto 0; text-align: center;
        font-family: var(--mono); font-size: 0.62rem; color: var(--faint);
        letter-spacing: 1.5px; text-transform: uppercase;
    }
    .authors a { color: var(--muted); text-decoration: none; border-bottom: 1px dotted var(--faint); }
    .authors a:hover { color: var(--accent); border-color: var(--accent); }

    /* Режим встроенного приложения Telegram */
    body.in-app .topbar { padding: 10px 16px; }
    body.in-app .btn-help { display: none; }

    @keyframes breathe { 0%, 100% { transform: scale(1); } 50% { transform: scale(1.06); } }
    @keyframes blink { 0%, 100% { opacity: 0.25; } 50% { opacity: 1; } }
    @keyframes rise { from { opacity: 0; transform: translateY(8px); } to { opacity: 1; transform: none; } }
    @keyframes scan { from { top: -160px; } to { top: 100%; } }

    @media (max-width: 620px) {
        .topbar { padding: 12px 14px; }
        .brand-tag { display: none; }
        .btn-help { display: none; }
        .bubble { max-width: 84%; }
        .chat-area { padding: 18px 12px 8px; }
    }
    :root {
        color-scheme: light;
        --bg: #f7f8fc; --panel: #fff; --panel-2: #eef0fa; --border: #dce0ef;
        --text: #192035; --muted: #505b77; --faint: #67728d;
        --accent: #473bc4; --accent-2: #5844e5; --accent-3: #3a2aa9;
    }
    body { font-family: "Segoe UI", system-ui, sans-serif; min-height: 100dvh; }
    .topbar {
        min-height: 68px; padding: 10px clamp(16px, 5vw, 72px);
        background: var(--panel); box-shadow: none; backdrop-filter: none;
    }
    .brand { gap: 9px; }
    .brand-logo { height: 36px; width: 36px; filter: none; }
    .brand-orb { width: 32px; height: 32px; background: var(--accent); animation: none; box-shadow: none; }
    .brand-orb::after { display: none; }
    .brand-name { font: 750 1.15rem "Segoe UI", sans-serif; color: var(--text); letter-spacing: -.035em; text-shadow: none; }
    .btn-clear { background: white; color: var(--muted); border-radius: 12px; }
    .btn-help { font: 600 .86rem "Segoe UI", sans-serif; letter-spacing: normal; text-transform: none; }
    .btn-live, .icon-btn, .voice-play { background: var(--accent); color: white; box-shadow: none; }
    .btn-live:hover, .icon-btn:hover, .voice-play:hover { box-shadow: none; }
    button:focus-visible, a:focus-visible, .switch:focus-within { outline: 2px solid var(--accent); outline-offset: 3px; }
    .chat-area { padding: clamp(20px, 5vh, 60px) 16px 16px; min-height: 0; }
    .chat-inner { max-width: 760px; gap: 20px; }
    .welcome { margin: auto; width: min(100%, 760px); padding: 24px 12px; }
    #session-manager [hidden] {display:none!important}
    #session-manager {margin-top:12px}
    #session-manager summary {cursor:pointer;padding:9px 0;font-weight:600}
    #session-manager .acc-line {gap:8px;align-items:center;flex-wrap:wrap}
    #session-manager .acc-line .btn {width:auto}
    .welcome[hidden] { display: none; }
    .welcome-logo { width: 88px; height: 88px; object-fit: contain; margin-bottom: 12px; }
    .welcome h1 { font-size: clamp(2.2rem, 5vw, 4rem); line-height: 1.04; letter-spacing: -.055em; }
    .welcome p { color: var(--muted); margin: 14px 0 24px; font-size: 1.08rem; }
    .suggestions { display: flex; flex-wrap: wrap; gap: 8px; }
    .suggestions .btn { color: var(--accent); border-color: #dfdcfc; background: #f0edff; }
    .row { align-items: flex-start; }
    .row.ai .avatar { background: #e9e5ff; color: var(--accent); box-shadow: none; }
    .row.user .avatar { display: none; }
    .row.ai .bubble, .row.user .bubble { box-shadow: none; border: 0; border-radius: 18px; }
    .row.ai .bubble { background: var(--panel); }
    .row.user .bubble { background: #e9e5ff; color: #24204a; }
    .bubble { font-size: 1rem; max-width: min(88%, 660px); }
    .composer { padding: 12px 16px max(16px, env(safe-area-inset-bottom)); background: transparent; border: 0; box-shadow: none; backdrop-filter: none; }
    .composer-inner { max-width: 760px; padding: 8px 8px 8px 18px; background: white; border-radius: 20px; box-shadow: 0 8px 32px #29214e10; }
    .composer-inner:focus-within { border-color: var(--accent); box-shadow: 0 0 0 2px #5844e526; }
    #text-input { min-width: 0; }
    .composer-hud { max-width: 760px; margin: 9px auto 0; justify-content: space-between; gap: 8px; }
    .composer-hud, .switch { font: 600 .8rem "Segoe UI", sans-serif; letter-spacing: normal; text-transform: none; }
    .switch input { display: block; position: absolute; width: 1px; height: 1px; opacity: 0; }
    .switch input:checked + .switch-track { background: var(--accent); box-shadow: none; }
    .switch input:checked + .switch-track .switch-thumb { background: white; }
    #mic-btn { background: #edeaff; color: var(--accent); }
    #mic-btn[aria-pressed="true"] { background: #fde4ea; color: #a0163b; }
    .icon-btn { border-radius: 13px; }
    .modal, .field { background: white; color: var(--text); box-shadow: none; }
    .voice { margin-top: 8px; }
    .voice-wave i { background: #d9d4fa; }
    .audio-note { display: block; margin-top: 7px; color: var(--muted); font-size: .85rem; }
    @media (max-width: 480px) {
        .topbar { gap: 6px; min-height: 56px; padding: 8px 12px; }
        .top-btns { gap: 5px; }
        .topbar .btn { padding: 8px; font-size: .78rem; }
        .brand-logo { width: 28px; height: 28px; }
        .voice { min-width: min(190px, 55vw); }
    }
    @media (prefers-reduced-motion: reduce) { *, *::before, *::after { animation: none !important; scroll-behavior: auto !important; } }
    :root[data-theme="dark"] {
        color-scheme: dark;
        --bg: #121426; --panel: #1b2036; --panel-2: #252b44; --border: #3a415e;
        --text: #f3f4ff; --muted: #bec7e0; --faint: #a7b0ce; --accent: #b6a8ff;
    }
    [data-theme="dark"] :is(.btn-clear, .composer-inner, .modal, .field, .suggestions .btn) {
        background: var(--panel); border-color: var(--border);
    }
    [data-theme="dark"] .row.user .bubble { background: #37306a; color: var(--text); }
    [data-theme="dark"] :is(.icon-btn, .btn-live, .voice-play) { color: #1d1539; }
    [data-theme="dark"] #text-input::placeholder { color: var(--muted); }
    .chat-settings { max-width: 760px; margin: 0 auto 8px; display: flex; flex-wrap: wrap; gap: 7px; }
    .chat-settings .btn, .chat-settings select { padding: 6px 9px; font-size: .79rem; }
    .chat-settings select { background: var(--panel); color: var(--text); border: 1px solid var(--border); border-radius: 9px; }
    .copy-answer { display: block; margin-top: 8px; font-size: .77rem; padding: 4px 8px; }
    .copy-answer[hidden] { display: none; }
    .source-task { white-space: normal; max-width: 100%; text-align: left; }
    .photo-actions, .task-editor { display: flex; flex-wrap: wrap; align-items: center; gap: 7px; margin-top: 9px; }
    .photo-actions button { padding: 6px 10px; white-space: normal; }
    .task-editor input[type="text"] { flex: 1 1 130px; min-width: 0; max-width: 100%; padding: 6px 8px; border: 1px solid var(--border); border-radius: 8px; background: var(--panel); color: var(--text); }
    .task-editor input[type="checkbox"]:checked + input { text-decoration: line-through; color: var(--muted); }
    .photo-attachment { max-width: 760px; margin: 0 auto 8px; color: var(--muted); font-size: .85rem; overflow-wrap: anywhere; }
    .quiz { margin-top: 14px; white-space: normal; }
    .quiz fieldset { border: 1px solid var(--border); border-radius: 12px; padding: 10px; margin: 12px 0; min-width: 0; }
    .quiz label { display: block; padding: 4px; cursor: pointer; }
    .quiz label input { margin-right: 6px; }
    .quiz p { margin-top: 8px; }
    :root {
        --bg: #fff; --panel: #fff; --panel-2: #f5f5f5; --border: #dedede;
        --text: #171717; --muted: #565656; --faint: #696969; --accent: #262626;
    }
    :root[data-theme="dark"] {
        --bg: #151515; --panel: #151515; --panel-2: #242424; --border: #404040;
        --text: #f4f4f4; --muted: #bfbfbf; --faint: #aaa; --accent: #ececec;
    }
    .brand-logo, .welcome-logo { filter: grayscale(1); }
    .welcome-logo { width: 52px; height: 52px; margin-bottom: 5px; }
    .suggestions .btn, :is(.row.ai .avatar, .row.user .bubble, #mic-btn),
    [data-theme="dark"] :is(.row.user .bubble, .suggestions .btn) {
        background: var(--panel-2); color: var(--text); border-color: var(--border);
    }
    [data-theme="dark"] :is(.icon-btn, .btn-live, .voice-play) { color: #171717; }
    [data-theme="dark"] #mic-btn { color: var(--text); }
    .composer-inner { background: var(--panel); box-shadow: none; padding-left: 8px; }
    .composer-inner:focus-within { border-color: var(--faint); box-shadow: none; }
    .btn-clear:hover { color: var(--text); border-color: var(--faint); background: var(--panel-2); }
    .switch-track { background: var(--panel-2); }
    .switch input:checked + .switch-track .switch-thumb { background: var(--panel); }
    .voice-wave i { background: var(--border); }
    .attachment-menu { position: relative; flex: 0 0 auto; }
    .attachment-menu > summary { cursor: pointer; list-style: none; color: var(--text); background: var(--panel-2); border-radius: 12px; font-size: 1.4rem; width: 40px; height: 40px; display: grid; place-items: center; }
    .attachment-menu > summary::-webkit-details-marker { display: none; }
    .attachment-options { position: absolute; bottom: calc(100% + 10px); left: 0; width: max-content; min-width: 175px; padding: 5px; border: 1px solid var(--border); border-radius: 12px; background: var(--panel); z-index: 4; }
    .attachment-options button { display: block; width: 100%; text-align: left; margin: 2px 0; }
    .photo-attachment:not([hidden]) { display: flex; align-items: center; flex-wrap: wrap; gap: 8px; }
    .attachment-thumb { width: 54px; height: 54px; object-fit: cover; border-radius: 10px; }
    .attachment-image { cursor: zoom-in; display: block; background: transparent; padding: 0; border: 0; max-width: 100%; }
    .attachment-image img { max-height: 260px; object-fit: contain; }
    .attachment-image[hidden] { display: none; }
    .media-dialog { margin: auto; max-width: min(94vw, 880px); max-height: 92dvh; padding: 15px; border: 1px solid var(--border); border-radius: 16px; background: var(--panel); color: var(--text); }
    .media-dialog::backdrop { background: #000a; }
    .media-dialog :is(img,video) { display: block; max-width: 100%; max-height: 72dvh; object-fit: contain; margin: auto; }
    .selection-stage { position: relative; width: fit-content; max-width: 100%; margin: auto; }
    .selection-stage.selecting { touch-action: none; cursor: crosshair; }
    .selection-stage img { user-select: none; }
    .selection-box { position: absolute; pointer-events: none; border: 2px solid #fff; outline: 1px solid #222; background: #ffffff38; }
    #crop-prompt { width: 100%; border: 1px solid var(--border); border-radius: 9px; padding: 8px; background: var(--panel); color: var(--text); }
    .dialog-actions { display: flex; flex-wrap: wrap; justify-content: flex-end; gap: 8px; margin-top: 10px; }
    .settings-menu { position: relative; }
    .settings-menu > summary { cursor: pointer; list-style: none; }
    .settings-menu > summary::-webkit-details-marker { display: none; }
    .settings-menu .attachment-options select { margin: 4px; width: calc(100% - 8px); }
    .recording-ui { flex: 1; min-width: 0; align-items: center; gap: 10px; }
    .recording-ui:not([hidden]) { display: flex; }
    .recording-wave { display: flex; align-items: center; justify-content: space-between; gap: 3px; flex: 1; height: 42px; overflow: hidden; }
    .recording-wave i { display: block; flex: 1; max-width: 4px; min-width: 2px; height: 3px; border-radius: 5px; background: var(--text); }
    .recording-time { font-variant-numeric: tabular-nums; color: var(--muted); font-size: .85rem; }
    .composer-inner.recording > :not(.recording-ui) { display: none; }
    dialog {color:var(--text);background:var(--panel);border:1px solid var(--border);border-radius:22px;padding:22px}
    dialog::backdrop {background:#0007;backdrop-filter:blur(4px)}
    #library {margin:0;width:min(410px,100vw);height:100dvh;max-height:100dvh;max-width:100vw;border-radius:0 20px 20px 0}
    .library-row {display:flex;align-items:center;gap:4px;padding:6px 0}
    .library-row button {font:inherit;color:inherit;background:transparent;border:0;padding:9px;cursor:pointer;border-radius:10px}
    .library-row button:hover {background:var(--panel-2)}
    .library-row button:first-child {text-align:left;flex:1;overflow:hidden;text-overflow:ellipsis;white-space:nowrap}
    #talk {width:100%;height:100%;max-width:none;max-height:none;border:0;border-radius:0;text-align:center}
    #talk[open] {display:grid;align-content:center;justify-items:center;gap:24px}
    #orb {width:min(42vw,240px);aspect-ratio:1;border-radius:50%;background:radial-gradient(circle at 32% 22%,#fff,#aaa 30%,#222 72%,#888);box-shadow:0 14px 70px #8884}
    #talk[data-active="true"] #orb {animation:breathe 1.8s ease-in-out infinite alternate}
    @keyframes breathe {to {transform:scale(1.09) rotate(25deg)}}
    @media(prefers-reduced-motion:reduce){#talk #orb{animation:none!important}}
    #talk-caption {max-height:25vh;overflow:auto;max-width:640px;white-space:pre-wrap}
    #library .field, #profile .field {width:100%;margin-block:5px}
    #profile textarea {min-height:84px;resize:vertical}
    #library h2 {margin:0}
    @media(max-width:600px){.topbar .brand-name{display:none}.top-btns{gap:4px}.top-btns .btn{padding:7px}}
#style-options button {display:block;width:100%;border:0;border-radius:14px;text-align:left;background:transparent;color:inherit;padding:12px 15px;cursor:pointer;font:inherit}
#style-options button:hover,#style-options button[aria-pressed=true]{background:color-mix(in srgb,currentColor 9%,transparent)}
#style-options button[aria-pressed=true]::after{content:"✓";float:right}
#style-options small{display:block;opacity:.7;margin-top:4px}
.settings-menu .attachment-options{max-height:65dvh;width:min(320px,calc(100vw - 42px));overflow:auto}
.settings-menu .attachment-options .btn{white-space:normal}
.settings-support{display:block;margin:2px 0}
@media(max-width:600px){
    .chat-area{padding:16px 16px 8px}
    .welcome{padding:8px 0}
    .welcome p{margin:12px 0 16px;font-size:1rem}
    .suggestions .btn{padding:10px 12px;white-space:normal}
    .welcome .gyert-footer{margin-top:20px;padding:12px 0}
}
/*GYERT_FOOTER_CSS*/
.settings-menu .gyert-footer{margin:8px 0 0;padding:12px 4px}
.modal .gyert-footer{margin:12px 0 0;padding-bottom:0}
</style>
</head>
<body>
<dialog id="personalities" style="width:min(360px,92vw);padding:20px">
    <div class="library-row"><h2 style="flex:1">Стиль общения</h2><button onclick="this.closest('dialog').close()">Закрыть</button></div>
    <div id="style-options"></div>
</dialog>
<dialog id="workspace" style="width:min(920px,95vw)">
    <div class="library-row"><h2 style="flex:1">Canvas</h2>
        <select id="versions" aria-label="Версии документа"><option value="">Версии</option></select><button id="undo-edit">Отменить правку</button>
        <button onclick="downloadDraft()">TXT</button>
        <button onclick="downloadWord()">DOCX</button>
        <button onclick="printDraft()">PDF</button>
        <button onclick="canvasDialog.close()">Закрыть</button></div>
    <textarea id="draft" class="field" placeholder="Напишите текст или вставьте код" style="width:100%;height:50vh;resize:vertical;font:16px/1.6 monospace"></textarea>
    <div class="library-row"><input id="revision" class="field" style="flex:1;min-width:0" placeholder="Что изменить в выделении или во всём тексте?">
    <button id="revise" onclick="reviseCanvas()">Изменить с ИИ</button></div>
    <small id="canvas-note" role="status"></small>
</dialog>
<dialog id="library">
    <div class="library-row"><h2 style="flex:1">Чаты</h2><button aria-label="Закрыть историю" onclick="this.closest('dialog').close()">✕</button></div>
    <input class="field" id="find-chat" placeholder="Поиск по проектам и сообщениям" type="search">
    <button class="btn btn-live" onclick="createConversation()">＋ Новый чат</button>
    <div id="chat-list" aria-live="polite"></div>
</dialog>
<dialog id="talk">
    <h2>GyertAI Live</h2>
    <div id="orb"></div>
    <strong id="talk-status" aria-live="polite">Нажмите «Говорить»</strong>
    <div id="talk-caption"></div>
    <div><button class="btn btn-live" id="talk-start" onclick="talkAction()">Говорить</button>
    <button class="btn btn-clear" onclick="document.getElementById('talk').close()">Закрыть</button></div>
</dialog>
<header class="topbar">
    <div class="brand">
        <!--{{BRAND_LOGO}}-->
        <div>
            <div class="brand-name">GyertAI</div>
        </div>
    </div>
    <div class="top-btns">
        <button class="btn btn-clear" onclick="showLibrary()">Чаты</button>
        <button class="btn btn-clear" onclick="clearChat()">Новый чат</button>
        <button class="btn btn-clear" onclick="openAccount()">Аккаунт</button>
        <a class="btn btn-clear btn-help" href="{{SUPPORT_URL}}" target="_blank" rel="noopener noreferrer">Справка</a>
    </div>
</header>

<main class="chat-area" id="chat-box">
    <section class="welcome" id="welcome">
        <img class="welcome-logo" src="/logo.png" alt="" onerror="this.hidden=true">
        <h1>Чем помочь?</h1>
        <p>Обсудите идею, разберите материал или превратите голосовую запись в план действий.</p>
        <div class="suggestions">
            <button class="btn btn-clear" onclick="preparePrompt('Какая погода в ')">Погода</button>
            <button class="btn btn-clear" onclick="preparePrompt('Главные новости сегодня')">Новости</button>
            <button class="btn btn-clear" onclick="preparePrompt('/search ')">Найти источники</button>
            <button class="btn btn-clear" onclick="preparePrompt('/draw ')">Создать картинку</button>
            <button class="btn btn-clear" onclick="preparePrompt('Помоги мне продумать идею. Сначала задай несколько уточняющих вопросов.')">Продумать идею</button>
            <button class="btn btn-clear" onclick="choosePhoto('photo')">Разобрать фото</button>
            <button class="btn btn-clear" onclick="document.getElementById('analysis-file').click()">Задачи из аудио</button>
            <button class="btn btn-clear" onclick="choosePhoto('study')">Проверить знания</button>
        </div>
        <!--{{PUBLIC_FOOTER}}-->
    </section>
    <div class="chat-inner" id="chat-inner" role="log" aria-label="Диалог"></div>
</main>

<div class="composer">
    <div class="chat-settings">
        <details class="settings-menu">
            <summary class="btn btn-clear">Настройки</summary>
            <div class="attachment-options">
                <button class="btn btn-clear" onclick="openCanvas('')">Canvas</button>
                <label>Темп речи <select id="voice-rate" onchange="localStorage.setItem('gyert_rate',this.value)"><option value="0.9">Спокойно</option><option value="1">Обычно</option><option value="1.15">Быстрее</option></select></label>
                <button class="btn btn-clear" onclick="beginTemporary()">Временный текстовый чат</button>
                <button class="btn btn-clear" onclick="startTalk()">GyertAI Live</button>
                <button class="btn btn-clear" id="theme-switch" type="button" onclick="toggleTheme()">Тема</button>
                <input type="hidden" id="chat-style">
                <button class="btn btn-clear" onclick="showStyles()" id="style-trigger">Стиль общения</button>
                <button class="btn btn-clear" type="button" onclick="showAnalysisHistory()">История разборов</button>
                <button class="btn btn-clear" type="button" onclick="openSharedChat()">Открыть общий диалог</button>
                <button class="btn btn-clear" type="button" onclick="exportConversation()">Скачать диалог</button>
                <a class="btn btn-clear settings-support" href="{{SUPPORT_URL}}" target="_blank" rel="noopener noreferrer">Справка</a>
                <!--{{PUBLIC_FOOTER}}-->
            </div>
        </details>
        <input type="file" id="photo-file" accept="image/jpeg,image/png,image/webp" hidden onchange="attachPhoto(this)">
        <input type="file" id="attachment-file" accept="image/jpeg,image/png,image/webp,audio/*,.ogg,.webm,.m4a,.mp4,.txt,.md,.pdf,.docx,.csv" hidden onchange="attachFile(this)">
        <input type="file" id="analysis-file" accept="audio/*,.ogg,.webm,.m4a" hidden onchange="analyzeFile(this)">
    </div>
    <div class="photo-attachment" id="photo-attachment" hidden>
        <button class="attachment-image" id="pending-photo-button" type="button" aria-label="Открыть прикреплённое фото"><img id="pending-photo" class="attachment-thumb" alt=""></button>
        <span id="photo-label"></span>
        <button class="btn btn-clear" type="button" onclick="clearPhoto()">Убрать</button>
    </div>
    <div class="composer-inner">
        <details class="attachment-menu" id="attachment-menu">
            <summary aria-label="Добавить вложение" title="Добавить вложение">+</summary>
            <div class="attachment-options">
                <button class="btn btn-clear" type="button" onclick="openCamera()">Сделать фото</button>
                <button class="btn btn-clear" type="button" onclick="choosePhoto('photo')">Из галереи</button>
                <button class="btn btn-clear" type="button" onclick="choosePhoto('hint')">Подсказка по фото</button>
                <button class="btn btn-clear" type="button" onclick="chooseFile()">Прикрепить файл</button>
                <button class="btn btn-clear" type="button" onclick="document.getElementById('attachment-menu').open = false; document.getElementById('analysis-file').click()">Разобрать аудио</button>
            </div>
        </details>
        <input type="text" id="text-input" aria-label="Сообщение" placeholder="Напишите сообщение…" onkeydown="if(event.key==='Enter' && !event.isComposing) sendText()">
        <button class="icon-btn" id="mic-btn" onclick="toggleVoice()" aria-label="Записать голосовое сообщение" aria-pressed="false" title="Записать голосовое сообщение">🎙</button>
        <button class="icon-btn" onclick="sendText()" aria-label="Отправить">↑</button>
        <div class="recording-ui" id="recording-ui" hidden>
            <span class="recording-time" id="recording-time">0:00</span>
            <div class="recording-wave" id="recording-wave" aria-hidden="true"></div>
            <button class="btn btn-clear" type="button" id="stop-recording" onclick="toggleVoice()">Стоп</button>
        </div>
    </div>
    <div class="composer-hud">
        <span id="shared-chat-label" hidden>Общий диалог · вложения сохраняются в аккаунте</span>
        <label class="switch" title="Если включено, ответ приходит голосовым сообщением">
            <input type="checkbox" id="voice-toggle">
            <span class="switch-track"><span class="switch-thumb"></span></span>
            <span class="switch-label">Голосовые ответы</span>
        </label>
        <button id="stop-stream" hidden onclick="void 0">Остановить</button>
        <span id="voice-status" role="status"></span>
    </div>
</div>

<dialog id="photo-viewer" class="media-dialog">
    <div class="selection-stage" id="selection-stage">
        <img id="viewer-photo" alt="Вложенное фото" draggable="false">
        <div class="selection-box" id="selection-box" hidden></div>
    </div>
    <p id="selection-help" hidden>Обведите формулу или абзац пальцем либо мышью.</p>
    <form id="crop-form" hidden>
        <input id="crop-prompt" aria-label="Вопрос о выделенном" placeholder="Например: почему здесь минус?">
        <div class="dialog-actions"><button class="btn btn-clear" id="ask-crop" disabled>Спросить по выделенному</button></div>
    </form>
    <div class="dialog-actions">
        <button class="btn btn-clear" id="select-region" type="button">Выделить область</button>
        <a class="btn btn-clear" id="download-photo" download>Скачать фото</a>
        <form method="dialog"><button class="btn btn-clear">Закрыть</button></form>
    </div>
</dialog>
<dialog id="camera-dialog" class="media-dialog" aria-label="Камера">
    <video id="camera-video" autoplay muted playsinline></video>
    <div class="dialog-actions">
        <form method="dialog"><button class="btn btn-clear">Отмена</button></form>
        <button class="btn btn-clear" type="button" onclick="takePhoto()">Снять</button>
    </div>
</dialog>

<div class="modal-backdrop" id="acc-modal">
    <div class="modal">
        <h3>Аккаунт GyertAI</h3>

        <div id="acc-guest">
            <!--{{HOSTED_SIGNIN}}-->
            <div class="tabs">
                <button class="tab active" id="tab-login" onclick="accTab('login')">Вход</button>
                <button class="tab" id="tab-reg" onclick="accTab('reg')">Регистрация</button>
            </div>

            <div id="pane-login">
                <input class="field" id="l-login" placeholder="Логин">
                <input class="field" id="l-pass" type="password" placeholder="Пароль">
                <button class="btn btn-live" onclick="accLogin()">Войти</button>
            </div>

            <div id="pane-reg" style="display: none;">
                <input class="field" id="r-user" placeholder="Юзернейм в Telegram (без @)">
                <button class="btn btn-clear" onclick="accSendCode()">Получить код в Telegram</button>
                <input class="field" id="r-code" placeholder="6-значный код из Telegram">
                <input class="field" id="r-login" placeholder="Придумайте логин">
                <input class="field" id="r-pass" type="password" minlength="12" maxlength="128" placeholder="Пароль · от 12 до 128 символов">
                <button class="btn btn-live" onclick="accRegister()">Создать аккаунт</button>
                <div class="hint">
                    Код приходит от бота подтверждений
                    <a href="https://t.me/gyert_verification_bot" target="_blank"
                       style="color: var(--accent);">@gyert_verification_bot</a>:
                    напишите ему любое сообщение, затем укажите свой юзернейм здесь.
                </div>
            </div>
        </div>

        <div id="acc-user" style="display: none;">
            <div class="acc-line"><span>Логин</span><b id="acc-login">—</b></div>
            <div class="acc-line"><span>Подписка</span><b id="acc-sub">—</b></div>
            <div class="acc-line"><span>Промокод</span><b id="acc-promo-used">—</b></div>
            <div class="acc-line"><span>Без подписки</span><b>20 запросов в день</b></div>
            <details id="profile">
                <summary>Профиль и память</summary>
                <input class="field" id="nickname" maxlength="48" placeholder="Как к вам обращаться">
                <input class="field" id="portrait" maxlength="4" placeholder="Аватар · эмодзи или инициалы">
                <textarea class="field" id="memory" maxlength="1500" placeholder="Что учитывать в ответах во всех ваших чатах?"></textarea>
                <button class="btn btn-clear" onclick="saveProfile()">Сохранить профиль, тему и стиль</button>
                <button class="btn btn-clear" onclick="eraseMemory()">Очистить память профиля</button>
            </details>
            <details id="session-manager" ontoggle="if(this.open) loadSessions()">
                <summary>Сеансы аккаунта</summary>
                <p class="hint">Время входа показано по часам этого устройства. Для завершения других сеансов нужен пароль GyertAI.</p>
                <input class="field" id="session-password" type="password" autocomplete="current-password"
                       aria-label="Пароль для подтверждения" placeholder="Текущий пароль">
                <div id="session-rows"></div>
                <button class="btn btn-clear" id="end-others" type="button" onclick="endSession('others')" hidden>Завершить другие сеансы</button>
                <p id="session-result" role="status" class="hint"></p>
            </details>
            <div id="desktop-password-pane" hidden>
                <input class="field" id="desktop-password" type="password" minlength="12" maxlength="128"
                       autocomplete="new-password" placeholder="Пароль для Windows (от 12 символов)">
                <button class="btn btn-clear" onclick="setDesktopPassword()">Задать пароль для Windows</button>
                <p class="hint">В Windows войдите с логином, указанным выше, и этим паролем.</p>
            </div>

            <div style="margin-top: 16px;">
                <input class="field" id="acc-promo" placeholder="Промокод">
                <button class="btn btn-clear" onclick="accPromo()">Активировать промокод</button>
            </div>
            <div style="margin-top: 10px;">
                <button class="btn btn-live" onclick="accBuy('week')">💳 Неделя — 1.5 GRAM</button>
                <button class="btn btn-live" onclick="accBuy('month')">💳 Месяц — 4 GRAM</button>
            </div>
            <button class="btn btn-clear" style="margin-top: 12px;" onclick="accLogout()">Выйти</button>
        </div>

        <div class="acc-msg" id="acc-msg"></div>
        <button class="btn btn-clear" onclick="closeAccount()">Закрыть</button>
        <!--{{PUBLIC_FOOTER}}-->
    </div>
</div>

<script>
    const APP_MODE = {{APP_MODE}};
    const chatInner = document.getElementById('chat-inner');
    const textInput = document.getElementById('text-input');
    const micBtn = document.getElementById('mic-btn');
    const voiceStatus = document.getElementById('voice-status');
    const voiceToggle = document.getElementById('voice-toggle');

    // Идентификатор хранится в браузере: иначе перезагрузка страницы сбрасывала бы
    // дневной лимит запросов для тех, у кого нет аккаунта.
    let sessionId = localStorage.getItem('gyert_sid');
    if (!sessionId) {
        sessionId = "web_" + crypto.randomUUID();
        localStorage.setItem('gyert_sid', sessionId);
    }
    let mediaRecorder, audioChunks = [], isRecording = false, typingRow = null;
    let mediaStream = null, isBusy = false;
    let activeVoiceAudio = null;

    // Ползунок голосовых ответов: включён — ответ приходит голосовым сообщением,
    // а не читается вслух сразу. Настройка помнится в браузере.
    voiceToggle.checked = localStorage.getItem('gyert_voice') === '1';
    voiceToggle.addEventListener('change', () => {
        localStorage.setItem('gyert_voice', voiceToggle.checked ? '1' : '0');
    });

    const HELP_TEXT = [
        "🧭 GyertAI — справка по командам",
        "",
        "/draw описание — нарисовать картинку, например /draw закат над городом",
        "🎙 кнопка у поля ввода — голосовое общение",
        "🔊 Голосовые ответы — ползунок над полем ввода: ответ приходит голосовым сообщением",
        "👤 Аккаунт — вход, подписка, промокод",
        "",
        "💬 Откройте «Справку» в настройках.",
        "Пишите туда, если не приходит код подтверждения или не активируется подписка.",
    ].join(String.fromCharCode(10));

    function scrollDown() {
        const area = document.getElementById('chat-box');
        area.scrollTop = area.scrollHeight;
    }

    function addMessage(text, sender, image) {
        document.getElementById('welcome').hidden = true;
        const row = document.createElement('div');
        row.className = 'row ' + sender;
        row.dataset.message = text;
        const avatar = document.createElement('div');
        avatar.className = 'avatar';
        avatar.innerText = sender === 'user' ? (document.getElementById('portrait').value || 'ВЫ') : 'AI';
        const bubble = document.createElement('div');
        bubble.className = 'bubble';
        bubble.innerText = text;
        if (sender === 'ai' && text.includes('Источники\\n')) {
            const split = text.lastIndexOf('Источники\\n');
            const links = text.slice(split + 'Источники\\n'.length).trim().split('\\n');
            if (links.every(link => link.startsWith('https://'))) {
                bubble.innerText = text.slice(0, split);
                for (const url of links) {
                    const source = document.createElement('a');
                    source.href = url;
                    source.target = '_blank';
                    source.rel = 'noopener noreferrer';
                    source.style.cssText = 'display:block;color:inherit;overflow-wrap:anywhere';
                    source.textContent = source.hostname || url;
                    bubble.appendChild(source);
                }
            }
        }
        if (image) {
            const picture = document.createElement('img');
            picture.src = image;
            picture.alt = 'Картинка от GyertAI';
            picture.loading = 'lazy';
            picture.onload = scrollDown;
            bubble.appendChild(picture);
        }
        if (sender === 'ai' && text) {
            const copy = document.createElement('button');
            copy.className = 'btn btn-clear copy-answer';
            copy.textContent = 'Скопировать ответ';
            copy.onclick = async () => {
                try {
                    await navigator.clipboard.writeText(text);
                    copy.textContent = 'Скопировано';
                } catch {
                    copy.textContent = 'Копирование недоступно';
                }
            };
            bubble.appendChild(copy);
            const edit = document.createElement('button');
            edit.className = copy.className;
            edit.textContent = 'Canvas';
            edit.onclick = () => openCanvas(text);
            bubble.appendChild(edit);
        }
        if (sender === 'user' && text) {
            const edit = document.createElement('button');
            edit.className = 'btn btn-clear copy-answer';
            edit.textContent = 'Изменить запрос';
            edit.onclick = () => preparePrompt(text);
            bubble.appendChild(edit);
        } else if (sender === 'ai' && chatInner.lastElementChild?.classList.contains('user')) {
            const question = chatInner.lastElementChild.dataset.message;
            const retry = document.createElement('button');
            retry.className = 'btn btn-clear copy-answer';
            retry.textContent = 'Другой вариант';
            retry.onclick = () => {
                if (!question || textInput.value || isBusy || isRecording || textInput.disabled) return;
                preparePrompt('Предложи другой вариант ответа на запрос: ' + question);
                sendText();
            };
            bubble.appendChild(retry);
        }
        row.appendChild(avatar);
        row.appendChild(bubble);
        chatInner.appendChild(row);
        scrollDown();
        return bubble;
    }

    function preparePrompt(text) {
        textInput.value = text;
        textInput.focus();
    }

    let photo = null;
    let temporaryChat = false;
    let currentChat = "";
    let chatRevision = "";
    let sharedChatOpen = false;
    let documentFile = null;
    let pickerMode = 'photo';
    const sentPhotoUrls = new Set();
    const photoViewer = document.getElementById('photo-viewer');
    const cameraDialog = document.getElementById('camera-dialog');
    const cameraVideo = document.getElementById('camera-video');
    let cameraStream = null;
    textInput.addEventListener('paste', event => {
        if (isBusy || isRecording || textInput.disabled) return;
        const image = [...event.clipboardData.files].find(file =>
            ['image/png', 'image/jpeg', 'image/webp'].includes(file.type));
        if (image) {
            event.preventDefault();
            selectPhoto(image, 'photo');
        }
    });

    function chooseFile() {
        if (isBusy || isRecording || textInput.disabled) return;
        document.getElementById('attachment-menu').open = false;
        document.getElementById('attachment-file').click();
    }

    function choosePhoto(mode) {
        if (isBusy || isRecording || textInput.disabled) return;
        pickerMode = mode;
        document.getElementById('attachment-menu').open = false;
        document.getElementById('photo-file').click();
    }

    function attachPhoto(input) {
        const file = input.files[0];
        input.value = '';
        if (file) selectPhoto(file, pickerMode);
    }

    async function attachFile(input) {
        const file = input.files[0];
        input.value = '';
        if (!file || isBusy || isRecording || textInput.disabled) return;
        if (/\\.(jpe?g|png|webp)$/i.test(file.name)) {
            selectPhoto(file, 'photo');
        } else if (/\\.(txt|md|pdf|docx|csv)$/i.test(file.name)) {
            const extract = /\\.(pdf|docx)$/i.test(file.name);
            if (extract && file.size > 5 * 1024 * 1024) return setVoiceStatus('Документ до 5 МБ.');
            if (!extract && file.size > 24 * 1024) return setVoiceStatus('Выберите текстовый файл до 24 КБ.');
            try {
                let text;
                if (extract) {
                    const fd = new FormData();
                    fd.append('file', file);
                    fd.append('token', accToken);
                    const response = await fetch('/api/document', {method:'POST', body:fd});
                    const data = await response.json();
                    if (!response.ok) return setVoiceStatus(data.detail);
                    text = data.text;
                    if (data.truncated) setVoiceStatus('В чат попадёт начало документа · 24 КБ текста.');
                } else text = await file.text();
                if (!text.trim()) return setVoiceStatus('Текстовый файл пуст.');
                clearPhoto();
                documentFile = {name: file.name + (extract ? '.txt' : ''), text};
                document.getElementById('photo-label').textContent = 'Текст · ' + file.name;
                document.getElementById('pending-photo-button').hidden = true;
                document.getElementById('photo-attachment').hidden = false;
                textInput.placeholder = 'Что сделать с текстом?';
                textInput.focus();
            } catch {
                setVoiceStatus('Не удалось прочитать файл.');
            }
        } else if (/\\.(wav|mp3|m4a|ogg|flac|webm|mp4|mpeg|mpga)$/i.test(file.name)) {
            analyzeFile({files: [file], value: ''});
        } else {
            setVoiceStatus('Поддерживаются фото, аудио и файлы TXT, Markdown, CSV, PDF и DOCX.');
        }
    }

    function viewPhoto(url, filename) {
        resetSelection();
        document.getElementById('viewer-photo').src = url;
        const download = document.getElementById('download-photo');
        download.href = url;
        download.download = filename;
        if (!photoViewer.open) photoViewer.showModal();
    }

    const selectionStage = document.getElementById('selection-stage');
    const selectionBox = document.getElementById('selection-box');
    const viewerImage = document.getElementById('viewer-photo');
    const cropForm = document.getElementById('crop-form');
    const cropPrompt = document.getElementById('crop-prompt');
    const askCrop = document.getElementById('ask-crop');
    let selectionStart = null;
    let selection = null;

    function resetSelection() {
        selectionStage.classList.remove('selecting');
        selectionStart = null;
        selection = null;
        selectionBox.hidden = true;
        document.getElementById('selection-help').hidden = true;
        cropForm.hidden = true;
        cropPrompt.value = '';
        askCrop.disabled = true;
    }

    photoViewer.addEventListener('close', () => {
        viewerImage.removeAttribute('src');
        resetSelection();
    });
    document.getElementById('select-region').onclick = () => {
        resetSelection();
        selectionStage.classList.add('selecting');
        document.getElementById('selection-help').hidden = false;
        cropForm.hidden = false;
    };

    function selectionPoint(event) {
        const bounds = viewerImage.getBoundingClientRect();
        return {
            x: Math.max(0, Math.min(1, (event.clientX - bounds.left) / bounds.width)),
            y: Math.max(0, Math.min(1, (event.clientY - bounds.top) / bounds.height)),
        };
    }

    function updateSelection(event) {
        if (selectionStart?.pointer !== event.pointerId) return;
        const point = selectionPoint(event);
        selection = {
            left: Math.min(selectionStart.x, point.x), top: Math.min(selectionStart.y, point.y),
            width: Math.abs(selectionStart.x - point.x), height: Math.abs(selectionStart.y - point.y),
        };
        for (const [property, value] of Object.entries(selection)) selectionBox.style[property] = value * 100 + '%';
        selectionBox.hidden = false;
    }

    selectionStage.addEventListener('pointerdown', event => {
        if (!selectionStage.classList.contains('selecting') || !viewerImage.naturalWidth || !event.isPrimary) return;
        event.preventDefault();
        selectionStart = {...selectionPoint(event), pointer: event.pointerId};
        selectionStage.setPointerCapture(event.pointerId);
        askCrop.disabled = true;
        updateSelection(event);
    });
    selectionStage.addEventListener('pointermove', updateSelection);
    selectionStage.addEventListener('pointerup', event => {
        if (selectionStart?.pointer !== event.pointerId) return;
        updateSelection(event);
        selectionStart = null;
        askCrop.disabled = selection.width * viewerImage.naturalWidth < 12 ||
                           selection.height * viewerImage.naturalHeight < 12;
        if (askCrop.disabled) selectionBox.hidden = true;
    });
    selectionStage.addEventListener('pointercancel', resetSelection);

    cropForm.onsubmit = event => {
        event.preventDefault();
        if (askCrop.disabled || !selection || isBusy || isRecording || textInput.disabled) return;
        const prompt = cropPrompt.value.trim() || 'Объясни выделенный фрагмент.';
        const width = viewerImage.naturalWidth;
        const height = viewerImage.naturalHeight;
        const cropWidth = Math.round(selection.width * width);
        const cropHeight = Math.round(selection.height * height);
        const scale = Math.min(1, 1800 / Math.max(cropWidth, cropHeight));
        const canvas = document.createElement('canvas');
        canvas.width = Math.round(cropWidth * scale);
        canvas.height = Math.round(cropHeight * scale);
        const context = canvas.getContext('2d');
        context.fillStyle = '#fff';
        context.fillRect(0, 0, canvas.width, canvas.height);
        context.drawImage(viewerImage, Math.round(selection.left * width), Math.round(selection.top * height),
                          cropWidth, cropHeight, 0, 0, canvas.width, canvas.height);
        askCrop.disabled = true;
        canvas.toBlob(blob => {
            if (!blob) {
                askCrop.disabled = false;
                return;
            }
            if (!photoViewer.open || isBusy || isRecording || textInput.disabled) return;
            photoViewer.close();
            selectPhoto(new File([blob], 'Фрагмент.jpg', {type: 'image/jpeg'}), 'photo');
            sendPhoto(prompt);
        }, 'image/jpeg', 0.94);
    };

    function selectPhoto(file, mode) {
        if (!file.size) return setVoiceStatus('Файл пуст.');
        if (file.size > 8 * 1024 * 1024) {
            setVoiceStatus('Выберите фото до 8 МБ.');
            return;
        }
        clearPhoto();
        photo = {file, mode, url: URL.createObjectURL(file)};
        const pending = document.getElementById('pending-photo-button');
        pending.hidden = false;
        pending.onclick = () => viewPhoto(photo.url, photo.file.name);
        document.getElementById('pending-photo').src = photo.url;
        const label = {study: 'Проверка знаний', hint: 'Подсказка', photo: 'Фото'};
        document.getElementById('photo-label').textContent = label[photo.mode] + ' · 1 файл · ' + file.name;
        document.getElementById('photo-attachment').hidden = false;
        textInput.placeholder = photo.mode === 'study' ? 'Тема теста, если нужно…' : 'Что нужно сделать с фото?';
        setVoiceStatus('');
        textInput.focus();
    }

    function clearPhoto() {
        if (photo) URL.revokeObjectURL(photo.url);
        photo = null;
        documentFile = null;
        document.getElementById('pending-photo').removeAttribute('src');
        document.getElementById('photo-attachment').hidden = true;
        textInput.placeholder = 'Напишите сообщение…';
    }

    async function openCamera() {
        if (isBusy || isRecording || textInput.disabled || cameraDialog.open) return;
        document.getElementById('attachment-menu').open = false;
        isBusy = true;
        try {
            cameraStream = await navigator.mediaDevices.getUserMedia({video: {facingMode: {ideal: 'environment'}}, audio: false});
            cameraVideo.srcObject = cameraStream;
            cameraDialog.showModal();
        } catch {
            closeCamera();
            setVoiceStatus('Камера недоступна. Проверьте разрешение или выберите фото из галереи.');
        } finally {
            isBusy = false;
        }
    }

    function closeCamera() {
        cameraStream?.getTracks().forEach(track => track.stop());
        cameraStream = null;
        cameraVideo.srcObject = null;
    }
    cameraDialog.addEventListener('close', closeCamera);

    function takePhoto() {
        if (!cameraVideo.videoWidth) return;
        const canvas = document.createElement('canvas');
        const scale = Math.min(1, 1800 / Math.max(cameraVideo.videoWidth, cameraVideo.videoHeight));
        canvas.width = Math.round(cameraVideo.videoWidth * scale);
        canvas.height = Math.round(cameraVideo.videoHeight * scale);
        canvas.getContext('2d').drawImage(cameraVideo, 0, 0, canvas.width, canvas.height);
        canvas.toBlob(blob => {
            if (blob) selectPhoto(new File([blob], 'Снимок.jpg', {type: 'image/jpeg'}), 'photo');
            cameraDialog.close();
        }, 'image/jpeg', 0.88);
    }

    function exportConversation() {
        const rows = [...chatInner.querySelectorAll('[data-message]')];
        if (!rows.length) return setVoiceStatus('В диалоге пока нет сообщений.');
        const content = rows.map(row => (row.classList.contains('user') ? 'Вы: ' : 'GyertAI: ') + row.dataset.message);
        const url = URL.createObjectURL(new Blob([content.join(String.fromCharCode(10, 10))], {type: 'text/plain;charset=utf-8'}));
        const link = document.createElement('a');
        link.href = url;
        link.download = 'GyertAI-диалог.txt';
        link.click();
        setTimeout(() => URL.revokeObjectURL(url), 1000);
    }

    function clearVisibleConversation() {
        activeVoiceAudio?.pause();
        activeSourceAudio?.pause();
        clearPhoto();
        sentPhotoUrls.forEach(url => URL.revokeObjectURL(url));
        sentPhotoUrls.clear();
        chatInner.replaceChildren();
        document.getElementById('welcome').hidden = false;
    }

    async function openSharedChat(chat = "", title = "Общий диалог") {
        if (isBusy || isRecording || textInput.disabled) return;
        if (!accToken) {
            openAccount();
            setVoiceStatus('Войди в аккаунт и снова открой общий диалог.');
            return;
        }
        const token = accToken;
        setInputEnabled(false);
        try {
            const response = await fetch('/api/shared/history', {
                method: 'POST', body: new URLSearchParams({token, chat}),
            });
            const data = await response.json();
            if (!response.ok) throw new Error(data.detail || 'Не удалось открыть общий диалог.');
            if (accToken !== token) return;
            clearVisibleConversation();
            temporaryChat = false;
            currentChat = chat;
            chatRevision = data.revision;
            sharedChatOpen = true;
            localStorage.setItem('gyert_current', chat);
            document.getElementById('shared-chat-label').textContent = title;
            document.getElementById('library').close();
            document.getElementById('shared-chat-label').hidden = false;
            for (const turn of data.turns) {
                const bubble = addMessage(turn.user_text, 'user');
                if (turn.media_id) addSharedAttachment(bubble, turn);
                else if (turn.media_name) {
                    const note = document.createElement('small');
                    note.textContent = turn.media_name + ' · срок хранения истёк по лимиту размера';
                    bubble.appendChild(note);
                }
                addMessage(turn.reply, 'ai');
            }
            document.querySelector('.settings-menu').open = false;
            setVoiceStatus('');
        } catch (error) {
            setVoiceStatus(error.message);
        } finally {
            setInputEnabled(true);
            textInput.focus();
        }
    }

    function addSharedAttachment(bubble, turn) {
        const button = document.createElement('button');
        button.className = 'btn btn-clear copy-answer source-task';
        button.textContent = 'Открыть ' + turn.media_name;
        button.onclick = async () => {
            const token = accToken;
            button.disabled = true;
            try {
                const response = await fetch('/api/shared/attachment', {
                    method: 'POST', body: new URLSearchParams({token, chat: currentChat, id: turn.media_id}),
                });
                if (!response.ok) throw new Error('Вложение недоступно.');
                const blob = await response.blob();
                if (!bubble.isConnected || accToken !== token) return;
                if (turn.media_type === 'text/plain') {
                    const content = document.createElement('p');
                    content.textContent = await blob.text();
                    bubble.appendChild(content);
                    button.remove();
                    return;
                }
                const url = URL.createObjectURL(blob);
                sentPhotoUrls.add(url);
                if (turn.media_type.startsWith('image/')) {
                    viewPhoto(url, turn.media_name);
                } else {
                    const audio = new Audio(url);
                    audio.controls = true;
                    audio.preload = 'metadata';
                    audio.style.maxWidth = '100%';
                    bubble.appendChild(audio);
                    button.remove();
                }
            } catch (error) {
                setVoiceStatus(error.message);
            } finally {
                button.disabled = false;
            }
        };
        bubble.appendChild(button);
    }

    function renderQuiz(bubble, questions, source) {
        const form = document.createElement('form');
        form.className = 'quiz';
        const feedback = [];
        for (const [index, item] of questions.entries()) {
            const field = document.createElement('fieldset');
            const title = document.createElement('legend');
            title.textContent = (index + 1) + '. ' + item.question;
            field.appendChild(title);
            for (const [option, choice] of item.choices.entries()) {
                const label = document.createElement('label');
                const radio = document.createElement('input');
                radio.type = 'radio';
                radio.name = 'question-' + index;
                radio.value = option;
                radio.required = true;
                label.append(radio, document.createTextNode(choice));
                field.appendChild(label);
            }
            const explanation = document.createElement('p');
            explanation.hidden = true;
            feedback.push(explanation);
            field.appendChild(explanation);
            form.appendChild(field);
        }
        const check = document.createElement('button');
        check.className = 'btn btn-clear';
        check.type = 'submit';
        check.textContent = 'Проверить ответы';
        const score = document.createElement('p');
        score.setAttribute('role', 'status');
        const retry = document.createElement('button');
        retry.type = 'button';
        retry.className = 'btn btn-clear copy-answer';
        retry.textContent = 'Повторить ошибки';
        retry.hidden = true;
        let missed = [];
        retry.onclick = async () => {
            if (!missed.length || isBusy || isRecording || textInput.disabled) return;
            retry.disabled = true;
            const prompt = 'Составь новые вопросы только по темам этих ошибок. Старые вопросы не повторяй. ' +
                missed.map(item => item.question + ' — ' + item.explanation).join(' ').slice(0, 1750);
            await runPhotoAction(source, prompt, 'study', '', questions);
            retry.disabled = false;
        };
        form.append(check, score, retry);
        form.onsubmit = event => {
            event.preventDefault();
            const answers = new FormData(form);
            let points = 0;
            missed = [];
            questions.forEach((item, index) => {
                const correct = Number(answers.get('question-' + index)) === item.correct;
                if (correct) points++;
                else missed.push(item);
                feedback[index].textContent = (correct ? 'Верно. ' : 'Ответ: ' + item.choices[item.correct] + '. ') + item.explanation;
                feedback[index].hidden = false;
            });
            score.textContent = 'Результат: ' + points + ' из ' + questions.length;
            retry.hidden = !missed.length;
        };
        bubble.appendChild(form);
    }

    async function requestPhoto(selected, prompt, mode, previousHint = '') {
        const fd = new FormData();
        fd.append('file', selected.file);
        fd.append('text', prompt);
        fd.append('mode', mode);
        if (previousHint) fd.append('previous_hint', previousHint);
        fd.append('session_id', sessionId);
        fd.append('token', accToken);
        if (sharedChatOpen) { fd.append('shared', 'true'); fd.append('chat', currentChat); }
        const response = await fetch('/api/photo', {method: 'POST', body: fd});
        const result = await response.json();
        if (!response.ok) throw new Error(result.error);
        return result;
    }

    function renderPhotoResult(selected, prompt, mode, result) {
        const bubble = addMessage(result.reply, 'ai');
        if (result.questions?.length) renderQuiz(bubble, result.questions, selected);
        if (mode === 'study') return;
        const actions = document.createElement('div');
        actions.className = 'photo-actions';
        const choices = mode === 'hint'
            ? [['hint', 'Следующая подсказка'], ['photo', 'Показать полный разбор']]
            : [['hint', 'Дай подсказку']];
        for (const [next, label] of choices) {
            const button = document.createElement('button');
            button.className = 'btn btn-clear';
            button.textContent = label;
            button.onclick = () => runPhotoAction(selected, prompt, next, next === 'hint' && mode === 'hint' ? result.reply : '');
            actions.appendChild(button);
        }
        bubble.appendChild(actions);
    }

    async function runPhotoAction(selected, prompt, mode, previousHint = '', previousQuestions = []) {
        if (isBusy || isRecording || textInput.disabled) return;
        setInputEnabled(false);
        setVoiceStatus('Готовлю ответ…');
        try {
            const result = await requestPhoto(selected, prompt, mode, previousHint.slice(0, 1800));
            if (previousQuestions.length) {
                const normalize = value => value.toLocaleLowerCase().replace(/\\s+/g, ' ').trim();
                const old = new Set(previousQuestions.map(item => normalize(item.question)));
                result.questions = (result.questions || []).filter(item => !old.has(normalize(item.question)));
                if (!result.questions.length) {
                    setVoiceStatus('Не получилось составить новые вопросы. Попробуй ещё раз.');
                    return;
                }
            }
            renderPhotoResult(selected, prompt, mode, result);
            setVoiceStatus('');
        } catch (error) {
            setVoiceStatus(error.message);
        } finally {
            setInputEnabled(true);
        }
    }

    async function sendPhoto(prompt) {
        if (temporaryChat) return setVoiceStatus('Во временном чате доступен только текст.');
        const selected = photo;
        setInputEnabled(false);
        setVoiceStatus('Разбираю фото…');
        try {
            const result = await requestPhoto(selected, prompt, selected.mode);
            const attachment = addMessage((selected.mode === 'study' ? 'Тест по конспекту' : 'Фото') +
                ' · ' + selected.file.name + (prompt ? ' — ' + prompt : ''), 'user');
            const url = URL.createObjectURL(selected.file);
            sentPhotoUrls.add(url);
            const preview = document.createElement('button');
            preview.className = 'attachment-image';
            preview.setAttribute('aria-label', 'Открыть фото ' + selected.file.name);
            const thumbnail = document.createElement('img');
            thumbnail.src = url;
            thumbnail.alt = selected.file.name;
            preview.appendChild(thumbnail);
            preview.onclick = () => viewPhoto(url, selected.file.name);
            attachment.prepend(preview);
            renderPhotoResult(selected, prompt, selected.mode, result);
            clearPhoto();
            textInput.value = '';
            setVoiceStatus('');
        } catch (error) {
            setVoiceStatus(error.message || 'Не удалось разобрать фото.');
        } finally {
            setInputEnabled(true);
            textInput.focus();
        }
    }

    const styleSelect = document.getElementById('chat-style');
    styleSelect.value = localStorage.getItem('gyert_style') || 'standard';
    const themeSwitch = document.getElementById('theme-switch');
    function updateThemeLabel() {
        themeSwitch.textContent = document.documentElement.dataset.theme === 'dark' ? 'Светлая тема' : 'Тёмная тема';
    }
    function toggleTheme() {
        const theme = document.documentElement.dataset.theme === 'dark' ? 'light' : 'dark';
        document.documentElement.dataset.theme = theme;
        localStorage.setItem('gyert_theme', theme);
        updateThemeLabel();
    }
    updateThemeLabel();

    function analyzeFile(input) {
        if (temporaryChat) return setVoiceStatus('Во временном чате доступен только текст.');
        const file = input.files[0];
        input.value = '';
        if (!file || isBusy || isRecording || textInput.disabled) return;
        if (file.size > 20 * 1024 * 1024) {
            setVoiceStatus('Выберите аудио до 20 МБ.');
            return;
        }
        isBusy = true;
        setVoiceStatus('Расшифровываю и разбираю аудио…');
        sendVoice(file, 'analyze');
    }

    function fmtTime(sec) {
        if (!isFinite(sec) || sec < 0) return '0:00';
        const m = Math.floor(sec / 60);
        const s = Math.floor(sec % 60);
        return m + ':' + (s < 10 ? '0' + s : s);
    }

    // Голосовой ответ: пузырь с кнопкой ▶, волной и расшифровкой текста.
    // Ничего не играет само — человек нажимает, как на голосовое в Telegram.
    function renderVoice(audioUrl, text, target = null) {
        const row = document.createElement('div');
        row.className = 'row ai';
        const avatar = document.createElement('div');
        avatar.className = 'avatar';
        avatar.innerText = 'AI';
        const bubble = target || document.createElement('div');
        bubble.className = 'bubble';

        const player = document.createElement('div');
        player.className = 'voice';

        const playBtn = document.createElement('button');
        playBtn.className = 'voice-play';
        playBtn.type = 'button';
        playBtn.innerText = '▶';

        const wave = document.createElement('div');
        wave.className = 'voice-wave';
        const bars = [];
        for (let i = 0; i < 26; i++) {
            const bar = document.createElement('i');
            bar.style.height = Math.round(25 + Math.random() * 70) + '%';
            wave.appendChild(bar);
            bars.push(bar);
        }

        const time = document.createElement('span');
        time.className = 'voice-time';
        time.innerText = '0:00';

        player.appendChild(playBtn);
        player.appendChild(wave);
        player.appendChild(time);
        bubble.appendChild(player);

        if (text) {
            const caption = document.createElement('div');
            caption.className = 'voice-text';
            caption.innerText = text;
            bubble.appendChild(caption);
        }

        const audio = new Audio(audioUrl);
        audio.playbackRate = speechRate();
        const paint = () => {
            const ratio = audio.duration ? audio.currentTime / audio.duration : 0;
            const lit = Math.round(ratio * bars.length);
            bars.forEach((b, i) => b.classList.toggle('on', i < lit));
        };
        playBtn.onclick = () => {
            // Одновременно звучит только одно голосовое — как в мессенджере.
            if (activeVoiceAudio && activeVoiceAudio !== audio) activeVoiceAudio.pause();
            if (audio.paused) { activeVoiceAudio = audio; audio.play().catch(() => {}); }
            else { audio.pause(); }
        };
        audio.onplaying = () => {
            playBtn.innerText = '⏸';
            setVoiceStatus('Воспроизведение');
        };
        audio.onpause = () => {
            playBtn.innerText = '▶';
            setVoiceStatus('🎙 Голосовой режим');
        };
        audio.ontimeupdate = () => { time.innerText = fmtTime(audio.currentTime); paint(); };
        audio.onloadedmetadata = () => { time.innerText = fmtTime(audio.duration); paint(); };
        audio.onended = () => {
            if (talk.open) updateTalk("");
            audio.currentTime = 0;
            time.innerText = fmtTime(audio.duration);
            paint();
        };

        if (!target) {
            document.getElementById('welcome').hidden = true;
            row.appendChild(avatar);
            row.appendChild(bubble);
            chatInner.appendChild(row);
        }
        scrollDown();
        return audio;
    }

    function showTyping() {
        if (typingRow) return;
        typingRow = document.createElement('div');
        typingRow.className = 'row ai';
        typingRow.innerHTML = '<div class="avatar">AI</div>'
            + '<div class="bubble typing"><span></span><span></span><span></span></div>';
        chatInner.appendChild(typingRow);
        scrollDown();
    }

    function hideTyping() {
        if (typingRow) { typingRow.remove(); typingRow = null; }
    }

    function setInputEnabled(enabled) {
        textInput.disabled = !enabled;
    }

    async function clearChat() {
        if (accToken && !isBusy && !isRecording && !textInput.disabled) return createConversation();
        return clearLocal();
    }

    async function clearLocal() {
        if (isBusy || isRecording || textInput.disabled) return;
        if (sharedChatOpen) {
            sharedChatOpen = false;
            document.getElementById('shared-chat-label').hidden = true;
            clearVisibleConversation();
            setVoiceStatus('');
            textInput.focus();
            return;
        }
        const fd = new FormData();
        fd.append('session_id', sessionId);
        fd.append('token', accToken);
        setInputEnabled(false);
        const response = await fetch('/api/clear', { method: 'POST', body: fd }).catch(() => null);
        setInputEnabled(true);
        if (!response?.ok) {
            setVoiceStatus('Не удалось начать новый чат. Попробуйте ещё раз.');
            return;
        }
        clearVisibleConversation();
        setVoiceStatus('');
        textInput.focus();
    }

    async function sendText() {
        if (isBusy || isRecording || textInput.disabled) return;
        const text = textInput.value.trim();
        if (photo) return sendPhoto(text);
        const attachment = documentFile;
        if (!text && !attachment) return;
        if (attachment) clearPhoto();
        textInput.value = '';
        const recent = temporaryChat ? Array.from(chatInner.querySelectorAll('.row[data-message]')).slice(-10)
            .map(row => ({role: row.classList.contains('ai') ? 'assistant' : 'user', content: row.dataset.message.slice(0,3500)})) : [];
        const requestBubble = addMessage(attachment ? attachment.name + (text ? ' — ' + text : '') : text, 'user');
        if (attachment) {
            const details = document.createElement('details');
            const label = document.createElement('summary');
            label.textContent = 'Посмотреть файл';
            const content = document.createElement('p');
            content.textContent = attachment.text;
            details.append(label, content);
            requestBubble.appendChild(details);
        }
        // /help — локальная справка, запрос к ядру и лимит не расходуются
        if (!attachment && text.toLowerCase() === '/help') {
            addMessage(HELP_TEXT, 'ai');
            return;
        }
        showTyping();
        setInputEnabled(false);

        const fd = new FormData();
        if (temporaryChat) {
            fd.append('temporary', 'true');
            fd.append('recent', JSON.stringify(recent));
        }
        fd.append('text', text || 'Кратко разбери приложенный текст.');
        if (attachment) {
            fd.append('attachment_text', attachment.text);
            fd.append('attachment_name', attachment.name);
        }
        if (sharedChatOpen) { fd.append('shared', 'true'); fd.append('chat', currentChat); }
        fd.append('session_id', sessionId);
        fd.append('token', accToken);
        fd.append('voice', voiceToggle.checked ? '1' : '0');
        fd.append('defer_audio', '1');
        fd.append('style', styleSelect.value);
        let partial;
        const request = new AbortController();
        const stop = document.getElementById('stop-stream');
        stop.hidden = false;
        stop.onclick = () => request.abort();
        try {
            const data = await receiveAnswer(fd, delta => {
                if (!partial) {
                    hideTyping();
                    partial = addMessage('', 'ai');
                }
                partial.textContent += delta;
                scrollDown();
            }, request.signal);
            partial?.parentElement.remove();
            hideTyping();
            if (data.detail && !data.error) data.error = data.detail;
            if (data.error) {
                addMessage("Ошибка: " + data.error, 'ai');
            } else if (data.audio_id) {
                showPendingVoice(addMessage(data.reply, 'ai'), data.audio_id);
            } else if (data.audio_url) {
                // Ползунок включён: ответ пришёл голосовым сообщением.
                renderVoice(data.audio_url, data.reply);
            } else {
                addMessage(data.reply || "Нет ответа", 'ai', data.image);
            }
        } catch (e) {
            hideTyping();
            if (request.signal.aborted) {
                if (partial) partial.parentElement.dataset.message = partial.textContent;
                return;
            }
            addMessage("Ошибка соединения: " + e, 'ai');
        } finally {
            stop.hidden = true;
            setInputEnabled(true);
            textInput.focus();
        }
    }

    // --- Голосовой режим без полноэкранных окон ---------------------------
    function setVoiceStatus(text) {
        if (talk.open) updateTalk(text);
        voiceStatus.innerText = text;
    }

    function stopStream() {
        if (mediaStream) {
            mediaStream.getTracks().forEach(t => t.stop());
            mediaStream = null;
        }
    }

    let meterContext = null;
    let meterFrame = 0;
    let meterClock = 0;
    const meter = document.getElementById('recording-wave');
    const meterTime = document.getElementById('recording-time');
    const meterBars = Array.from({length: 34}, () => meter.appendChild(document.createElement('i')));
    const recorderPanel = document.getElementById('recording-ui');

    function startRecordingMeter() {
        const start = performance.now();
        recorderPanel.hidden = false;
        recorderPanel.parentElement.classList.add('recording');
        meterTime.textContent = '0:00';
        meterBars.forEach(bar => { bar.style.height = '3px'; });
        meterClock = setInterval(() => {
            const elapsed = Math.floor((performance.now() - start) / 1000);
            meterTime.textContent = Math.floor(elapsed / 60) + ':' + String(elapsed % 60).padStart(2, '0');
        }, 200);
        document.getElementById('stop-recording').focus();
        const Context = window.AudioContext || window.webkitAudioContext;
        if (!Context) return;
        try {
            meterContext = new Context();
            meterContext.resume().catch(() => {});
            const analyser = meterContext.createAnalyser();
            analyser.fftSize = 512;
            meterContext.createMediaStreamSource(mediaStream).connect(analyser);
            const samples = new Float32Array(analyser.fftSize);
            const levels = meterBars.map(() => 3);
            let last = 0;
            const draw = now => {
                if (now - last >= 43) {
                    last = now;
                    analyser.getFloatTimeDomainData(samples);
                    const rms = Math.sqrt(samples.reduce((sum, point) => sum + point * point, 0) / samples.length);
                    levels.shift();
                    levels.push(Math.min(39, 3 + Math.max(0, rms - 0.012) * 295));
                    meterBars.forEach((bar, index) => { bar.style.height = levels[index] + 'px'; });
                }
                meterFrame = requestAnimationFrame(draw);
            };
            meterFrame = requestAnimationFrame(draw);
        } catch {
            // Recording remains available if the browser cannot visualize audio.
        }
    }

    function stopRecordingMeter() {
        cancelAnimationFrame(meterFrame);
        clearInterval(meterClock);
        if (meterContext) meterContext.close().catch(() => {});
        meterContext = null;
        recorderPanel.hidden = true;
        recorderPanel.parentElement.classList.remove('recording');
    }

    async function toggleVoice() {
        if (temporaryChat) return setVoiceStatus('Во временном чате доступен только текст.');
        if (isBusy || textInput.disabled) return;

        if (!isRecording) {
            isBusy = true;
            try {
                mediaStream = await navigator.mediaDevices.getUserMedia({ audio: true });
                const mime = MediaRecorder.isTypeSupported('audio/webm') ? 'audio/webm' : '';
                mediaRecorder = new MediaRecorder(mediaStream, mime ? { mimeType: mime } : undefined);
                audioChunks = [];
                mediaRecorder.ondataavailable = e => { if (e.data && e.data.size) audioChunks.push(e.data); };
                mediaRecorder.onstop = async () => {
                    stopStream();
                    stopRecordingMeter();
                    isRecording = false;
                    const mimeType = mediaRecorder.mimeType || 'audio/webm';
                    const extension = mimeType.includes('mp4') ? 'm4a' : 'webm';
                    const blob = new File(audioChunks, 'voice.' + extension, {type: mimeType});
                    audioChunks = [];
                    await sendVoice(blob);
                };
                mediaRecorder.onerror = () => {
                    isRecording = false;
                    isBusy = false;
                    stopRecordingMeter();
                    stopStream();
                    setVoiceStatus('Запись прервалась. Попробуйте ещё раз.');
                };
                mediaRecorder.start();
                isRecording = true;
                startRecordingMeter();
                setVoiceStatus('Слушаю…');
            } catch (e) {
                stopStream();
                setVoiceStatus(e.name === 'NotFoundError'
                    ? 'Микрофон не найден. Подключите микрофон и повторите.'
                    : 'Не удалось включить микрофон. Проверьте разрешение в браузере и настройки устройства.');
            } finally {
                isBusy = false;
            }
        } else {
            isRecording = false;
            isBusy = true;
            stopRecordingMeter();
            setVoiceStatus('Готовлю ответ…');
            try { mediaRecorder.stop(); } catch (e) {
                stopStream();
                isBusy = false;
                setVoiceStatus('Не удалось завершить запись. Попробуйте ещё раз.');
            }
        }
    }

    async function sendVoice(blob, mode = 'chat') {
        const fd = new FormData();
        fd.append('file', blob, blob.name || 'voice.webm');
        fd.append('session_id', sessionId);
        fd.append('token', accToken);
        fd.append('defer_audio', '1');
        fd.append('style', styleSelect.value);
        fd.append('mode', mode);
        if (sharedChatOpen) { fd.append('shared', 'true'); fd.append('chat', currentChat); }
        if (mode === 'analyze') fd.append('timestamps', '1');
        try {
            const res = await fetch('/api/voice', { method: 'POST', body: fd });
            const data = await res.json();
            if (data.detail && !data.error) data.error = data.detail;
            if (data.error) {
                setVoiceStatus('⚠️ ' + data.error);
                return;
            }
            if (data.user_text) addMessage(data.user_text, 'user');
            if (data.audio_id) {
                showPendingVoice(addMessage(data.reply, 'ai'), data.audio_id);
            } else if (data.audio_url) {
                renderVoice(data.audio_url, data.reply);
            } else if (mode === 'analyze') {
                showAnalysis(data.user_text, data.reply, data.analysis_id, false, data.tasks, blob);
            } else {
                addMessage(data.reply, 'ai');
            }
            setVoiceStatus('');
        } catch (e) {
            setVoiceStatus('⚠️ ' + e.message);
        } finally {
            isBusy = false;
        }
    }

    async function analysisRequest(path, fields) {
        const form = new URLSearchParams({token: accToken, session_id: sessionId, ...fields});
        const response = await fetch('/api/analyses/' + path, {method: 'POST', body: form});
        const data = await response.json();
        if (!response.ok) throw new Error(data.error);
        return data;
    }

    let activeSourceAudio = null;

    function showTaskSources(bubble, tasks, recording) {
        if (!tasks?.length || !recording) return;
        const url = URL.createObjectURL(recording);
        sentPhotoUrls.add(url);
        const player = new Audio(url);
        player.controls = true;
        player.preload = 'metadata';
        player.hidden = true;
        let frame = 0;
        player.addEventListener('pause', () => cancelAnimationFrame(frame));
        const caption = document.createElement('p');
        caption.textContent = 'Задачи с фрагментами записи';
        bubble.append(caption, player);
        for (const item of tasks) {
            const editor = document.createElement('div');
            editor.className = 'task-editor';
            const done = document.createElement('input');
            done.type = 'checkbox';
            done.setAttribute('aria-label', 'Отметить выполнение: ' + item.title);
            const title = document.createElement('input');
            title.type = 'text';
            title.maxLength = 500;
            title.value = item.title;
            title.setAttribute('aria-label', 'Задача и срок');
            editor.append(done, title);
            const button = document.createElement('button');
            button.className = 'btn btn-clear copy-answer source-task';
            button.textContent = '▶ ' + fmtTime(item.start) + ' · ' + item.title;
            button.onclick = async () => {
                try {
                    if (activeSourceAudio && activeSourceAudio !== player) activeSourceAudio.pause();
                    activeVoiceAudio?.pause();
                    activeSourceAudio = player;
                    player.pause();
                    cancelAnimationFrame(frame);
                    player.hidden = false;
                    player.currentTime = Math.max(0, item.start - 0.15);
                    await player.play();
                    const checkEnd = () => {
                        if (player.paused || player.ended) return;
                        if (player.currentTime >= item.end + 0.15) player.pause();
                        else frame = requestAnimationFrame(checkEnd);
                    };
                    frame = requestAnimationFrame(checkEnd);
                } catch {
                    setVoiceStatus('Не удалось воспроизвести фрагмент. Попробуйте открыть запись в другом браузере.');
                }
            };
            editor.appendChild(button);
            bubble.appendChild(editor);
        }
    }

    function showAnalysis(transcript, summary, id, showTranscript, tasks, recording) {
        const bubble = addMessage(summary, 'ai');
        showTaskSources(bubble, tasks, recording);
        if (showTranscript) {
            const details = document.createElement('details');
            const title = document.createElement('summary');
            title.textContent = 'Расшифровка';
            const copy = document.createElement('p');
            copy.textContent = transcript;
            details.append(title, copy);
            bubble.appendChild(details);
        }
        const options = [['plan', 'Сделать план'], ['message', 'Черновик сообщения'], ['tasks', 'Чек-лист']];
        if (id) options.push(['delete', 'Удалить из истории']);
        for (const [action, label] of options) {
            const button = document.createElement('button');
            button.className = 'btn btn-clear copy-answer';
            button.textContent = label;
            button.onclick = async () => {
                button.disabled = true;
                try {
                    if (action === 'delete') {
                        await analysisRequest('delete', {id});
                        bubble.parentElement.remove();
                    } else {
                        const result = await analysisRequest('continue', {action, id: id || '', transcript: id ? '' : transcript});
                        addMessage(result.reply, 'ai');
                    }
                } catch (error) {
                    setVoiceStatus(error.message);
                } finally {
                    button.disabled = false;
                }
            };
            bubble.appendChild(button);
        }
    }

    async function showAnalysisHistory() {
        try {
            const data = await analysisRequest('list', {});
            if (!data.items.length) setVoiceStatus('Сохранённых разборов пока нет.');
            for (const item of data.items.slice().reverse()) showAnalysis(item.transcript, item.summary, item.id, true);
        } catch (error) {
            setVoiceStatus(error.message);
        }
    }

    async function showPendingVoice(bubble, audioId) {
        const note = document.createElement('span');
        note.className = 'audio-note';
        note.setAttribute('role', 'status');
        note.textContent = 'Готовлю озвучку…';
        if (talk.open) document.getElementById('talk-caption').textContent = bubble.parentElement.dataset.message || '';
        bubble.appendChild(note);
        try {
            const audioUrl = await waitForVoice(audioId);
            note.remove();
            if (bubble.isConnected) renderVoice(audioUrl, '', bubble);
        } catch (e) {
            note.textContent = e.message;
            if (talk.open) updateTalk(e.message);
        }
    }

    async function waitForVoice(id, signal) {
        const deadline = Date.now() + 45000;
        while (Date.now() < deadline) {
            const response = await fetch('/api/voice/audio/' + id, { cache: 'no-store', signal });
            if (response.ok && response.status !== 202) return (await response.json()).audio_url;
            if (response.status !== 202) break;
            await new Promise(resolve => setTimeout(resolve, 400));
        }
        throw new Error('Не удалось подготовить звук. Текст ответа уже в чате.');
    }

    // --- Аккаунт, подписка и промокоды ------------------------------------
    let accToken = localStorage.getItem('gyert_token') || '';

    async function hostedPost(path, fields) {
        try {
            const res = await fetch('/api/signin/' + path, {
                method: 'POST', headers: {'Content-Type': 'application/json'},
                body: JSON.stringify(fields),
            });
            const data = await res.json();
            if (!res.ok) throw new Error(typeof data.detail === 'string' ? data.detail : 'Не удалось выполнить запрос.');
            return data;
        } catch (error) {
            accMsg(error.message, false);
            return {};
        }
    }

    async function emailCode(verify) {
        const email = document.getElementById('hosted-email').value.trim();
        const code = document.getElementById('hosted-code').value.trim();
        const data = await hostedPost(verify ? 'email/verify' : 'email', {email, code});
        if (data.ok) accMsg('Код отправлен. Проверьте почту.', true);
        if (data.token) await acceptHostedToken(data.token);
    }

    async function acceptHostedToken(token) {
        accForget();
        accToken = token;
        localStorage.setItem('gyert_token', token);
        await loadAccount();
        await openSharedChat();
        accMsg('Вы вошли в аккаунт.', true);
    }

    async function setDesktopPassword() {
        const field = document.getElementById('desktop-password');
        const result = await hostedPost('desktop-password', {token: accToken, password: field.value});
        if (result.ok) {
            field.value = '';
            accMsg('Пароль для Windows сохранён.', true);
        }
    }

    async function finishHostedSignIn() {
        const url = new URL(location.href);
        const status = url.searchParams.get('signin');
        if (!status) return;
        url.searchParams.delete('signin');
        history.replaceState(null, '', url.pathname + url.search + url.hash);
        openAccount();
        const data = status === 'complete' ? await hostedPost('complete', {}) : {};
        if (data.token) await acceptHostedToken(data.token);
        else accMsg('Войти не удалось. Попробуйте снова.', false);
    }

    function accMsg(text, good) {
        const box = document.getElementById('acc-msg');
        box.innerText = text || '';
        box.className = 'acc-msg' + (good ? ' good' : '');
    }

    function openAccount() {
        document.getElementById('acc-modal').classList.add('active');
        accMsg('');
        loadAccount();
    }

    function closeAccount() {
        document.getElementById('session-password').value = '';
        document.getElementById('session-manager').open = false;
        document.getElementById('acc-modal').classList.remove('active');
    }

    function accTab(name) {
        const isLogin = name === 'login';
        document.getElementById('tab-login').classList.toggle('active', isLogin);
        document.getElementById('tab-reg').classList.toggle('active', !isLogin);
        document.getElementById('pane-login').style.display = isLogin ? '' : 'none';
        document.getElementById('pane-reg').style.display = isLogin ? 'none' : '';
    }

    async function accPost(url, body) {
        const res = await fetch(url, {
            method: 'POST',
            headers: { 'Content-Type': 'application/json' },
            body: JSON.stringify(body || {}),
        });
        return res.json();
    }

    function accShowUser(state) {
        document.getElementById('acc-guest').style.display = 'none';
        document.getElementById('acc-user').style.display = '';
        document.getElementById('acc-login').innerText = state.login || '—';
        document.getElementById('desktop-password-pane').hidden = !state.username.startsWith('external_');
        document.getElementById('acc-sub').innerText = state.subscribed ? ('активна до ' + state.until) : 'не оформлена';
        document.getElementById('acc-promo-used').innerText = state.promo_used || 'не использован';
    }

    function accShowGuest() {
        document.getElementById('acc-user').style.display = 'none';
        document.getElementById('acc-guest').style.display = '';
    }

    async function loadAccount() {
        if (!accToken) { accShowGuest(); return; }
        try {
            const data = await accPost('/api/account/state', { token: accToken });
            if (data.username) { accShowUser(data); await restoreProfile(); } else { accForget(); }
        } catch (e) {
            accShowGuest();
        }
    }

    async function loadSessions() {
        const token = accToken;
        const rows = document.getElementById('session-rows');
        const result = document.getElementById('session-result');
        const all = document.getElementById('end-others');
        const input = document.getElementById('session-password');
        all.hidden = true;
        rows.replaceChildren();
        try {
            const data = await accPost('/api/account/sessions', {token});
            if (token !== accToken) return;
            if (!data.sessions) throw new Error();
            input.hidden = !data.can_revoke;
            if (!data.can_revoke) result.textContent = 'Для управления сеансами сначала задайте пароль в разделе входа для Windows.';
            for (const session of data.sessions) {
                const line = document.createElement('div');
                line.className = 'acc-line';
                const stamp = document.createElement('span');
                stamp.textContent = new Date(session.created_at * 1000).toLocaleString('ru-RU');
                line.append(stamp);
                if (session.current) line.append('Текущий');
                else if (data.can_revoke) {
                    const action = document.createElement('button');
                    action.className = 'btn btn-clear';
                    action.textContent = 'Завершить';
                    action.onclick = () => endSession(session.id);
                    line.append(action);
                    all.hidden = false;
                } else line.append('Другой');
                rows.append(line);
            }
        } catch { result.textContent = 'Не удалось получить сеансы.'; }
    }

    async function endSession(target) {
        const token = accToken;
        const input = document.getElementById('session-password');
        const status = document.getElementById('session-result');
        if (!input.value) {
            input.focus();
            status.textContent = 'Введите пароль аккаунта.';
            return;
        }
        const password = input.value;
        input.value = '';
        try {
            const data = await accPost('/api/account/sessions/revoke', {token, target, password});
            if (token !== accToken) return;
            status.textContent = data.ok ? 'Завершено сеансов — ' + data.revoked : (data.error || 'Войдите снова.');
            if (data.ok) await loadSessions();
        } catch { status.textContent = 'Не удалось завершить сеанс.'; }
    }

    function accForget() {
        document.getElementById('session-manager').open = false;
        document.getElementById('session-rows').replaceChildren();
        document.getElementById('session-result').textContent = '';
        sharedChatOpen = false;
        temporaryChat = false;
        currentChat = '';
        chatRevision = '';
        document.getElementById('shared-chat-label').hidden = true;
        clearVisibleConversation();
        textInput.value = '';
        documentFile = null;
        list.replaceChildren();
        editor.value = '';
        revisions.length = 0;
        versions.replaceChildren();
        document.getElementById('undo-edit').onclick = null;
        document.querySelectorAll('input[type="password"]').forEach(node => {node.value='';});
        document.getElementById('r-code').value = '';
        localStorage.removeItem('gyert_current');
        for (const field of document.querySelectorAll('#profile input,#profile textarea')) field.value = '';
        accToken = '';
        localStorage.removeItem('gyert_token');
        accShowGuest();
    }

    async function accSendCode() {
        accMsg('Отправляю код в Telegram...', true);
        const data = await accPost('/api/account/send_code', {
            username: document.getElementById('r-user').value.trim(),
        });
        accMsg(data.ok ? data.message : data.error, !!data.ok);
    }

    async function accRegister() {
        const data = await accPost('/api/account/register', {
            username: document.getElementById('r-user').value.trim(),
            code: document.getElementById('r-code').value.trim(),
            login: document.getElementById('r-login').value.trim(),
            password: document.getElementById('r-pass').value,
        });
        if (!data.ok) { accMsg(data.error, false); return; }
        accForget();
        accToken = data.token;
        localStorage.setItem('gyert_token', accToken);
        await openSharedChat();
        accMsg('Аккаунт создан — добро пожаловать!', true);
        loadAccount();
    }

    async function accLogin() {
        const data = await accPost('/api/account/login', {
            login: document.getElementById('l-login').value.trim(),
            password: document.getElementById('l-pass').value,
        });
        if (!data.ok) { accMsg(data.error, false); return; }
        accForget();
        accToken = data.token;
        localStorage.setItem('gyert_token', accToken);
        await openSharedChat();
        accMsg('Вы вошли в аккаунт.', true);
        loadAccount();
    }

    async function accPromo() {
        const data = await accPost('/api/account/promo', {
            token: accToken,
            promo: document.getElementById('acc-promo').value.trim(),
        });
        accMsg(data.ok ? data.message : data.error, !!data.ok);
        if (data.ok) loadAccount();
    }

    async function accBuy(plan) {
        accMsg('Создаю счёт в xRocket...', true);
        const data = await accPost('/api/account/subscribe', { token: accToken, plan });
        if (!data.ok) { accMsg(data.error, false); return; }
        accMsg('Оплатите счёт по открывшейся ссылке.', true);
        window.open(data.link, '_blank');
    }

    async function accLogout() {
        await accPost('/api/account/logout', { token: accToken });
        accForget();
        location.replace(location.pathname);
    }

    // --- Мини-приложение Telegram -----------------------------------------
    // Внутри бота страница получает подписанный initData: по нему сайт узнаёт
    // Telegram-пользователя и сразу выдаёт ему токен, без ввода логина и пароля.
    async function initMiniApp() {
        if (!APP_MODE) return;
        document.body.classList.add('in-app');
        const tg = window.Telegram && window.Telegram.WebApp;
        if (!tg) return;
        try {
            tg.ready();
            tg.expand();
            tg.setHeaderColor('#0b101a');
            tg.setBackgroundColor('#05070d');
        } catch (e) {}
        if (!tg.initData) return;
        try {
            const res = await fetch('/api/app/auth', {
                method: 'POST',
                headers: { 'Content-Type': 'application/json' },
                body: JSON.stringify({ init_data: tg.initData }),
            });
            const data = await res.json();
            if (!data.ok) return;
            if (data.registered) {
                accToken = data.token;
                localStorage.setItem('gyert_token', accToken);
                await loadAccount();
                await openSharedChat();
            } else {
                const field = document.getElementById('r-user');
                if (field && data.username) field.value = data.username;
            }
        } catch (e) {}
    }
    // Library and voice controls
    /*GYERT_CONTROLS*/
    initMiniApp();
    finishHostedSignIn();
</script>
</body>
</html>
"""

def _render_page(app_mode: bool = False) -> str:
    """Отдаёт страницу: обычный сайт или вариант для встроенного приложения Telegram.

    В режиме приложения подключается Telegram WebApp SDK, а страница получает метку
    APP_MODE — по ней она сама авторизуется через initData и прячет внешние ссылки.
    Логотип подставляется только если файл assets/logo.png на месте, иначе остаётся
    прежний светящийся круг.
    """
    page = HTML_TEMPLATE.replace("{{APP_MODE}}", "true" if app_mode else "false")
    page = page.replace("{{SUPPORT_URL}}", SUPPORT_URL)
    page = page.replace("/*GYERT_FOOTER_CSS*/", public_pages.FOOTER_CSS)
    page = page.replace("<!--{{PUBLIC_FOOTER}}-->", public_pages.footer(new_tab=True))
    from pathlib import Path
    page = page.replace("/*GYERT_CONTROLS*/", Path(__file__).with_name("controls.js").read_text(encoding="utf-8"))
    telegram_sdk = (
        '<script src="https://telegram.org/js/telegram-web-app.js"></script>'
        if app_mode else ""
    )
    page = page.replace("<!--{{TELEGRAM_SDK}}-->", telegram_sdk)
    if os.path.exists(logo_path()):
        favicon = '<link rel="icon" type="image/png" href="/logo.png">'
        brand_logo = '<img class="brand-logo" src="/logo.png" alt="GyertAI">'
    else:
        favicon = ""
        brand_logo = '<div class="brand-orb"></div>'
    page = page.replace("<!--{{FAVICON}}-->", favicon)
    hosted = ""
    if not app_mode:
        hosted = "".join(
            f'<a class="btn btn-clear" href="/api/signin/oauth/{key}">Войти через {label}</a>'
            for key, label in hosted_auth.PROVIDERS.items() if hosted_auth.available(key)
        )
        if hosted_auth.available("email"):
            hosted += """
                <input class="field" id="hosted-email" type="email" autocomplete="email" placeholder="Электронная почта">
                <button class="btn btn-clear" onclick="emailCode(false)">Получить код по почте</button>
                <input class="field" id="hosted-code" inputmode="numeric" autocomplete="one-time-code" placeholder="Код из письма">
                <button class="btn btn-live" onclick="emailCode(true)">Войти по коду</button>
            """
    return page.replace("<!--{{BRAND_LOGO}}-->", brand_logo).replace("<!--{{HOSTED_SIGNIN}}-->", hosted)

@app.get("/logo.png")
async def logo():
    """Логотип GyertAI: тот же файл, что используется в боте и в десктопе."""
    path = logo_path()
    if not os.path.exists(path):
        return JSONResponse(status_code=404, content={"error": "no_logo"})
    return FileResponse(path, media_type="image/png")

@app.get("/", response_class=HTMLResponse)
async def index(): return _render_page(False)

@app.get("/app", response_class=HTMLResponse)
async def mini_app(): return _render_page(True)


@app.get("/healthz", include_in_schema=False)
def health():
    return {"ok": True}


@app.get("/readyz", include_in_schema=False)
def readiness():
    try:
        accounts.conn.execute("SELECT 1").fetchone()
    except Exception:
        return JSONResponse(status_code=503, content={"ok": False})
    return {"ok": True}


@app.get("/help", response_class=HTMLResponse)
def help_page():
    return public_pages.help_page()


@app.get("/privacy", response_class=HTMLResponse)
async def privacy():
    return public_pages.privacy_page(shared_chat.MAX_TURNS)


@app.get("/terms", response_class=HTMLResponse)
async def terms():
    return public_pages.terms_page()


@app.get("/about", response_class=HTMLResponse)
async def about():
    return public_pages.about_page(CURRENT_MODEL, TRANSCRIPTION_MODEL)


@app.get("/legal", include_in_schema=False)
async def legal():
    return RedirectResponse("/about", status_code=308)


@app.get("/api/image-provider")
async def api_image_provider():
    configured = bool(os.environ.get("CLOUDFLARE_API_TOKEN") and os.environ.get("CLOUDFLARE_ACCOUNT_ID"))
    return {"provider": "cloudflare-flux" if configured else "pollinations", "flux_configured": configured}

@app.post("/api/clear")
async def api_clear(request: Request, session_id: str = Form("default"), token: str = Form("")):
    clear_history(memory_key(web_identity(request, token), session_id))
    return {"status": "ok"}

_shared_locks = WeakValueDictionary()
_AUDIO_TYPES = {
    ".wav": "audio/wav", ".webm": "audio/webm", ".ogg": "audio/ogg", ".mp3": "audio/mpeg",
    ".m4a": "audio/mp4", ".flac": "audio/flac", ".mp4": "audio/mp4",
    ".mpeg": "audio/mpeg", ".mpga": "audio/mpeg",
}


def shared_owner(token: str) -> str:
    owner = accounts.resolve_identity(accounts.username_by_token(token), "")
    if not owner.startswith("user:"):
        raise HTTPException(status_code=401, detail="Войдите в аккаунт для доступа к общему диалогу.")
    return owner


def chat_scope(token, chat):
    scope = shared_chat.resolve(shared_owner(token), chat)
    if scope is None:
        raise HTTPException(404, "Чат недоступен")
    return scope


@app.post("/api/chats")
def chats(token: str = Form(""), action: str = Form("list"), chat: str = Form(""),
          title: str = Form(""), query: str = Form("")):
    try:
        return shared_chat.manage(shared_owner(token), action, chat, title, query[:120])
    except ValueError as exc:
        raise HTTPException(400, str(exc)) from exc


@app.post("/api/preferences")
def preferences(token: str = Form(""), save: bool = Form(False), nickname: str = Form(""),
                avatar: str = Form(""), style: str = Form("standard"), theme: str = Form("light"),
                memory: str = Form("")):
    values = (nickname[:48], avatar[:4], style[:24], theme[:8], memory[:1500]) if save else None
    return shared_chat.preferences(shared_owner(token), values)


@app.post("/api/shared/history")
async def api_shared_history(token: str = Form(""), chat: str = Form("")):
    owner = shared_owner(token)
    if not chat:
        await asyncio.to_thread(shared_chat.ensure_default, owner)
    turns = await asyncio.to_thread(shared_chat.history, chat_scope(token, chat))
    return {"turns": turns, "revision": str(turns[-1]["seq"] if turns else 0)}


@app.post("/api/shared/revision")
def shared_revision(token: str = Form(""), chat: str = Form("")):
    # Validate both identifiers in one read. No message bodies or other metadata.
    owner = shared_owner(token)
    row = accounts.conn.execute(
        "SELECT c.scope, (SELECT max(seq) FROM shared_turns WHERE owner=c.scope) AS latest "
        "FROM conversations c WHERE c.owner=? AND c.chat=?", (owner, chat),
    ).fetchone()
    if not row:
        raise HTTPException(404, "Чат недоступен")
    return {"revision": str(row["latest"] or 0)}


@app.post("/api/shared/attachment")
async def api_shared_attachment(token: str = Form(""), chat: str = Form(""), id: str = Form("")):
    media = await asyncio.to_thread(shared_chat.attachment, chat_scope(token, chat), id)
    if media is None:
        raise HTTPException(status_code=404, detail="Вложение недоступно.")
    _, content_type, content = media
    return Response(content, media_type=content_type, headers={
        "Cache-Control": "private, no-store", "X-Content-Type-Options": "nosniff",
    })


async def shared_answer(owner, text, history_text, style, attachment=None, *, spoken=False, emit=None):
    lock = _shared_locks.setdefault(owner, asyncio.Lock())
    async with lock:
        context = await asyncio.to_thread(shared_chat.model_context, owner)
        profile = await asyncio.to_thread(shared_chat.preferences, owner.split("/")[0])
        if not attachment and text.casefold().startswith("запомни:"):
            fact = text.partition(":")[2].strip()
            prefs = profile or {}
            memory = "\n".join(filter(None,[prefs.get("memory"),fact]))
            if not fact or len(memory)>1500:
                reply = "Напиши факт после «Запомни:». В памяти профиля доступно до 1500 символов."
            else:
                values = (prefs.get("nickname",""),prefs.get("avatar",""),prefs.get("style",style),
                          prefs.get("theme","light"),memory)
                await asyncio.to_thread(shared_chat.preferences, owner.split("/")[0], values)
                reply = "Запомнил для чатов этого аккаунта. Изменить или удалить запись можно в профиле."
            await asyncio.to_thread(shared_chat.store,owner,history_text,reply)
            return reply
        if profile and not is_conference_command(text) and not text.startswith("/search "):
            text = f"Имя пользователя: {profile['nickname']}. Его предпочтения: {profile['memory']}\n{text}"
        reply = await ask_gyert("shared:" + owner, text, style, context=context, spoken=spoken, emit=emit)
        await asyncio.to_thread(shared_chat.store, owner, history_text, reply, attachment)
        return reply


async def stream_response(generate, left, voice, background_tasks):
    queue = asyncio.Queue(maxsize=64)

    async def emit(delta):
        await queue.put({"delta": delta})

    async def run():
        try:
            reply = await generate(emit)
            result = {"reply": reply, "left": left}
            if voice == "1":
                result["audio_id"] = schedule_voice_reply(background_tasks, reply)
            await queue.put(result)
        except RateLimitError:
            await queue.put({"error": "Модель занята. Повторите запрос чуть позже."})
        except Exception:
            await queue.put({"error": "Не удалось завершить ответ. Повторите запрос."})

    task = asyncio.create_task(run())
    try:
        while True:
            event = await queue.get()
            yield json.dumps(event, ensure_ascii=False) + "\n"
            if "delta" not in event:
                break
    finally:
        task.cancel()
        await asyncio.gather(task, return_exceptions=True)


@app.post("/api/chat_text")
async def api_chat_text(
    request: Request, background_tasks: BackgroundTasks,
    temporary: bool = Form(False), recent: str = Form("[]"), stream: bool = Form(False), text: str = Form(...), session_id: str = Form("default"), token: str = Form(""),
    voice: str = Form("0"), defer_audio: str = Form("0"), style: str = Form("standard"),
    chat: str = Form(""), shared: bool = Form(False), attachment_text: str = Form(""), attachment_name: str = Form(""),
):
    if temporary and shared:
        raise HTTPException(400, "Выберите один режим чата.")
    owner = chat_scope(token, chat) if shared else None
    if len(attachment_text.encode("utf-8")) > 24 * 1024:
        return JSONResponse(status_code=413, content={"error": "Выберите текстовый файл до 24 КБ."})
    identity = web_identity(request, token)
    session_id = memory_key(identity, session_id)
    allowed, left = accounts.consume_request(identity)
    if not allowed:
        return JSONResponse(status_code=429, content={"error": limit_message()})
    prompt = draw_prompt(text) if not attachment_text else None
    if prompt is not None:
        if not prompt:
            return {
                "reply": "Опишите картинку после команды, например: "
                         "/draw кот в космическом шлеме",
                "left": left,
            }
        try:
            hosted_image = await provider_image(prompt)
        except RuntimeError:
            return JSONResponse(status_code=503, content={"error": "Сервис изображений временно недоступен."})
        if hosted_image is None:
            image = image_url(await enhance_image_prompt(prompt))
        else:
            image = "data:image/jpeg;base64," + base64.b64encode(hosted_image).decode("ascii")
        result = {
            "reply": f"🎨 Рисую: {prompt}",
            "image": image,
            "left": left,
        }
        if owner:
            media = (("GyertAI.jpg", "image/jpeg", hosted_image) if hosted_image else None)
            await asyncio.to_thread(shared_chat.store, owner, text, result["reply"], media)
        return result
    try:
        request_text = text
        media = None
        if attachment_text:
            request_text += "\n\nТекст приложения:\n" + attachment_text
            media = (attachment_name[:180] or "Текст.txt", "text/plain", attachment_text.encode("utf-8"))
        async def generate(emit=None):
            if temporary:
                messages = json.loads(recent) if len(recent) <= 50000 else []
                context = [{"role": item["role"], "content": str(item["content"])[:4000]}
                           for item in messages[-12:] if item.get("role") in ("assistant", "user")]
                return await ask_gyert("temporary_" + uuid.uuid4().hex, request_text, style,
                                       context=context, emit=emit)
            if owner:
                return await shared_answer(owner, request_text, text, style, media, emit=emit)
            return await ask_gyert(session_id, request_text, style, emit=emit)

        if stream:
            return StreamingResponse(
                stream_response(generate, left, voice, background_tasks),
                media_type="application/x-ndjson",
                headers={"Cache-Control": "no-store, no-transform", "X-Accel-Buffering": "no"},
            )
        reply = await generate()
        result = {"reply": reply, "left": left}
        # Ползунок голосовых ответов включён: ответ отдаём голосовым, без автоплея.
        if voice == "1":
            if defer_audio == "1":
                result["audio_id"] = schedule_voice_reply(background_tasks, reply)
                return result
            audio_filename = f"{uuid.uuid4()}.mp3"
            await text_to_speech(reply, os.path.join("temp_audio", audio_filename))
            result["audio_url"] = f"/audio/{audio_filename}"
        return result
    except Exception:
        return JSONResponse(status_code=502, content={"error": "Ответ недоступен. Повторите попытку позже."})

@app.post("/api/photo")
async def api_photo(request: Request, file: UploadFile = File(...), text: str = Form(""), mode: str = Form("photo"),
                    token: str = Form(""), session_id: str = Form("default"), previous_hint: str = Form(""),
                    chat: str = Form(""), shared: bool = Form(False)):
    owner = chat_scope(token, chat) if shared else None
    if mode not in {"photo", "study", "hint"} or len(text) > 2000 or len(previous_hint) > 1800:
        return JSONResponse(status_code=400, content={"error": "Выберите режим и запрос до 2000 символов."})
    raw = await file.read(MAX_IMAGE_BYTES + 1)
    if len(raw) > MAX_IMAGE_BYTES:
        return JSONResponse(status_code=413, content={"error": "Выберите фото до 8 МБ."})
    try:
        photo_url = await asyncio.to_thread(prepare_image, raw)
    except ValueError as error:
        return JSONResponse(status_code=400, content={"error": str(error)})
    identity = web_identity(request, token)
    session_id = memory_key(identity, session_id)
    allowed, left = accounts.consume_request(identity)
    if not allowed:
        return JSONResponse(status_code=429, content={"error": limit_message()})
    prompt = text.strip() or ("Разбери этот конспект и подготовь тест." if mode == "study"
                              else "Объясни, что на фото, и разбери задачу, если она есть.")
    try:
        result = await asyncio.to_thread(analyze_image, photo_url, prompt, mode, previous_hint if mode == "hint" else "")
        if owner:
            name = os.path.splitext(file.filename or "Фото")[0][:170] + ".jpg"
            media = (name, "image/jpeg", base64.b64decode(photo_url.split(",", 1)[1]))
            await asyncio.to_thread(shared_chat.store, owner, prompt, result["reply"], media)
        return {**result, "left": left}
    except RateLimitError:
        return JSONResponse(status_code=429, content={"error": "Модель разбора фото сейчас перегружена. Попробуйте чуть позже."})
    except Exception as error:
        print(f"[PHOTO] {type(error).__name__}")
        return JSONResponse(status_code=502, content={"error": "Не удалось разобрать фото. Попробуйте ещё раз."})


@app.post("/api/voice")
async def api_voice(
    request: Request, background_tasks: BackgroundTasks,
    file: UploadFile = File(...), session_id: str = Form("default"), token: str = Form(""),
    defer_audio: str = Form("0"), style: str = Form("standard"), mode: str = Form("chat"),
    timestamps: str = Form("0"), chat: str = Form(""), shared: bool = Form(False),
):
    owner = chat_scope(token, chat) if shared else None
    identity = web_identity(request, token)
    session_id = memory_key(identity, session_id)
    allowed, left = accounts.consume_request(identity)
    if not allowed:
        return JSONResponse(status_code=429, content={"error": limit_message()})
    suffix = os.path.splitext(file.filename or "")[1].lower()
    if suffix not in _AUDIO_TYPES:
        return JSONResponse(status_code=400, content={"error": "Выберите поддерживаемый аудиофайл."})
    temp_in = os.path.join("temp_audio", f"in_{uuid.uuid4()}{suffix}")
    try:
        audio = await file.read(20 * 1024 * 1024 + 1)
        if len(audio) > 20 * 1024 * 1024:
            return JSONResponse(status_code=413, content={"error": "Максимальный размер аудио — 20 МБ."})
        with open(temp_in, "wb") as f:
            f.write(audio)
        if mode == "analyze" and timestamps == "1":
            user_text, summary, tasks = await analyze_audio_sources(temp_in)
        else:
            user_text = await speech_to_text(temp_in)
            summary, tasks = "", []
        if not user_text.strip():
            return JSONResponse(status_code=400, content={"error": "Речь не распознана. Попробуйте ещё раз."})
        media = (file.filename[:180], _AUDIO_TYPES[suffix], audio) if owner else None
        if mode == "analyze":
            summary = summary or await analyze_transcript(user_text)
            key = voice_library.save(identity, user_text, summary) if identity.startswith("user:") else None
            if owner:
                await asyncio.to_thread(shared_chat.store, owner, user_text, summary, media)
            return {"user_text": user_text, "reply": summary, "left": left, "analysis_id": key, "tasks": tasks}
        if owner:
            reply = await shared_answer(owner, user_text, user_text, style, media, spoken=True)
        else:
            reply = await ask_gyert(session_id, user_text, style, spoken=True)
        if defer_audio == "1":
            audio_id = schedule_voice_reply(background_tasks, reply)
            return {"user_text": user_text, "reply": reply, "audio_id": audio_id, "left": left}
        audio_filename = f"{uuid.uuid4()}.mp3"
        await text_to_speech(reply, os.path.join("temp_audio", audio_filename))
        return {
            "user_text": user_text,
            "reply": reply,
            "audio_url": f"/audio/{audio_filename}",
            "left": left,
        }
    except Exception:
        return JSONResponse(status_code=502, content={"error": "Ответ недоступен. Повторите попытку позже."})
    finally:
        if os.path.exists(temp_in): os.remove(temp_in)


@app.post("/api/analyses/{operation}")
async def api_analyses(request: Request, operation: str, token: str = Form(""), session_id: str = Form("default"),
                       id: str = Form(""), transcript: str = Form(""), action: str = Form("")):
    identity = web_identity(request, token)
    if operation in {"list", "delete"} or id:
        if not identity.startswith("user:"):
            return JSONResponse(status_code=401, content={"error": "Войдите в аккаунт для доступа к истории разборов."})
        if operation == "list":
            return {"items": voice_library.list_recent(identity)}
        if operation == "delete":
            if voice_library.delete(identity, id):
                return {"ok": True}
            return JSONResponse(status_code=404, content={"error": "Разбор не найден."})
        if id:
            transcript = next((row["transcript"] for row in voice_library.list_recent(identity) if row["id"] == id), "")
    if operation != "continue" or action not in AUDIO_ACTIONS or not transcript.strip():
        return JSONResponse(status_code=400, content={"error": "Введите запись и выберите действие."})
    allowed, left = accounts.consume_request(identity)
    if not allowed:
        return JSONResponse(status_code=429, content={"error": limit_message()})
    try:
        return {"reply": await analyze_transcript(transcript[:24000], action), "left": left}
    except Exception:
        return JSONResponse(status_code=502, content={"error": "Не удалось продолжить разбор. Попробуйте ещё раз."})


def schedule_voice_reply(background_tasks: BackgroundTasks, reply: str) -> str:
    audio_id = uuid.uuid4().hex
    with open(os.path.join("temp_audio", f"{audio_id}.pending"), "x"):
        pass
    background_tasks.add_task(synthesize_voice_reply, audio_id, reply.split("\n\nИсточники\n")[0])
    return audio_id


async def synthesize_voice_reply(audio_id: str, reply: str):
    base = os.path.join("temp_audio", audio_id)
    temporary_path = f"{base}.working"
    try:
        await text_to_speech(reply, temporary_path)
        os.replace(temporary_path, f"{base}.mp3")
    except Exception:
        if os.path.exists(temporary_path):
            os.remove(temporary_path)
    finally:
        os.remove(f"{base}.pending")


@app.get("/api/voice/stream/{audio_id}")
async def stream_audio(audio_id: uuid.UUID):
    from pathlib import Path
    base = Path("temp_audio") / audio_id.hex
    pending, working, final = [base.with_suffix(ext) for ext in (".pending", ".working", ".mp3")]
    if fresh_audio(final):
        return FileResponse(final, media_type="audio/mpeg")
    if not fresh_audio(pending):
        raise HTTPException(404)

    async def frames():
        offset = 0
        for _ in range(1200):
            done = not pending.exists()
            try:
                with (final if final.exists() else working).open("rb") as source:
                    source.seek(offset)
                    data = source.read(65536)
                if data:
                    offset += len(data)
                    yield data
                    continue
            except FileNotFoundError:
                pass
            if done:
                break
            await asyncio.sleep(.075)
    return StreamingResponse(frames(), media_type="audio/mpeg",
                             headers={"Cache-Control":"no-store", "X-Accel-Buffering":"no"})


@app.get("/api/voice/audio/{audio_id}")
async def voice_audio_status(audio_id: uuid.UUID):
    filename = audio_id.hex
    if fresh_audio(Path("temp_audio") / f"{filename}.mp3"):
        return {"audio_url": f"/audio/{filename}.mp3"}
    if fresh_audio(Path("temp_audio") / f"{filename}.pending"):
        return JSONResponse(status_code=202, content={"status": "pending"})
    return JSONResponse(status_code=404, content={"error": "audio_unavailable"})

@app.post("/api/esp32_audio")
async def api_esp32(request: Request, file: UploadFile = File(...)):
    audio = await file.read(20 * 1024 * 1024 + 1)
    if len(audio) > 20 * 1024 * 1024:
        raise HTTPException(413)
    if not accounts.consume_request(web_identity(request, ""))[0]:
        raise HTTPException(429)
    temp_in = os.path.join("temp_audio", f"esp_{uuid.uuid4()}.wav")
    audio_out = os.path.join("temp_audio", f"esp_out_{uuid.uuid4()}.mp3")
    try:
        with open(temp_in, "wb") as f:
            f.write(audio)
        text = await speech_to_text(temp_in)
        if not text.strip():
            return JSONResponse(status_code=400, content={"error": "Речь не распознана."})
        reply = await ask_gyert("temporary_" + uuid.uuid4().hex, text, context=[])
        await text_to_speech(reply, audio_out)
        return FileResponse(audio_out, media_type="audio/mpeg", background=BackgroundTask(os.remove, audio_out))
    except Exception:
        if os.path.exists(audio_out):
            os.remove(audio_out)
        return JSONResponse(status_code=502, content={"error": "Не удалось подготовить голосовой ответ."})
    finally:
        if os.path.exists(temp_in): os.remove(temp_in)

# --- Аккаунт, подписка и промокоды -------------------------------------------

@app.post("/api/app/auth")
async def api_app_auth(request: Request):
    """Вход в мини-приложении Telegram: проверяем подпись initData и выдаём токен."""
    data = await request.json()
    user = accounts.telegram_user_from_init_data(data.get("init_data", ""))
    if not user:
        return {"ok": False, "error": "no_init_data"}
    username = accounts.normalize_username(user.get("username") or "")
    if not username:
        return {"ok": False, "error": "no_username"}
    accounts.link_telegram(username, user.get("id") or "")
    registered = accounts.has_account(username) and accounts.chat_id_of(username) == str(user.get("id"))
    return {
        "ok": True,
        "username": username,
        "registered": registered,
        "token": accounts.issue_token(username) if registered else "",
    }

def limit_message() -> str:
    return (
        f"Бесплатный лимит — {accounts.FREE_DAILY_LIMIT} запросов в день — исчерпан. "
        "Оформите подписку в разделе «👤 Аккаунт»: неделя — 1.5 GRAM, месяц — 4 GRAM, "
        "или активируйте промокод."
    )

def _deny(reason: str):
    return {"ok": False, "error": reason}

@app.post("/api/account/send_code")
async def api_account_send_code(request: Request):
    data = await request.json()
    ok, message = await asyncio.to_thread(accounts.send_login_code, data.get("username", ""))
    return {"ok": ok, "message": message} if ok else _deny(message)

@app.post("/api/account/register")
async def api_account_register(request: Request):
    data = await request.json()
    ok, message = await asyncio.to_thread(
        accounts.register,
        data.get("username", ""), data.get("code", ""),
        data.get("login", ""), data.get("password", ""),
    )
    if not ok:
        return _deny(message)
    username = accounts.normalize_username(data.get("username", ""))
    return {"ok": True, "token": accounts.issue_token(username), "username": username}

@app.post("/api/account/login")
async def api_account_login(request: Request):
    data = await request.json()
    username = await asyncio.to_thread(accounts.authenticate, data.get("login", ""), data.get("password", ""))
    if not username:
        return _deny("Неверный логин или пароль.")
    return {"ok": True, "token": accounts.issue_token(username), "username": username}

@app.post("/api/account/sessions")
async def api_sessions(request: Request):
    data = await request.json()
    result = await asyncio.to_thread(accounts.account_sessions, data.get("token"))
    if result is None:
        raise HTTPException(401, "Войдите снова.")
    return result


@app.post("/api/account/sessions/revoke")
async def api_revoke_sessions(request: Request):
    data = await request.json()
    result = await asyncio.to_thread(accounts.revoke_sessions, data.get("token"), data.get("target"),
                                     data.get("password"))
    if result is None:
        raise HTTPException(401, "Войдите снова.")
    return result


@app.post("/api/account/logout")
async def api_account_logout(request: Request):
    data = await request.json()
    accounts.drop_token(data.get("token", ""))
    return {"ok": True}

@app.post("/api/account/state")
async def api_account_state(request: Request):
    data = await request.json()
    username = accounts.username_by_token(data.get("token", ""))
    state = accounts.account_state(username) if username else None
    return state or {"error": "not authorized"}

@app.post("/api/account/promo")
async def api_account_promo(request: Request):
    data = await request.json()
    username = accounts.username_by_token(data.get("token", ""))
    if not username:
        return _deny("Сначала войдите в аккаунт.")
    ok, message = accounts.redeem_promo(username, data.get("promo", ""))
    return {"ok": ok, "message": message} if ok else _deny(message)

@app.post("/api/account/subscribe")
async def api_account_subscribe(request: Request):
    data = await request.json()
    username = accounts.username_by_token(data.get("token", ""))
    if not username:
        return _deny("Сначала войдите в аккаунт.")
    ok, link = await asyncio.to_thread(accounts.create_invoice, username, data.get("plan", ""))
    return {"ok": True, "link": link} if ok else _deny(link)

@app.post("/api/xrocket/webhook")
async def api_xrocket_webhook(request: Request):
    raw = await request.body()
    headers = {key.lower(): value for key, value in request.headers.items()}
    code, reason = await asyncio.to_thread(accounts.apply_webhook, raw, headers)
    return JSONResponse(status_code=code, content={"status": reason})

if __name__ == "__main__":
    import uvicorn
    uvicorn.run(app, host="0.0.0.0", port=int(os.environ.get("PORT", 8000)))
