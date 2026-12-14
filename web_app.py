import os
import base64
import uuid
import asyncio
from fastapi import BackgroundTasks, FastAPI, UploadFile, File, Form, Request
from fastapi.responses import HTMLResponse, FileResponse, JSONResponse
from fastapi.staticfiles import StaticFiles
from starlette.background import BackgroundTask
from ai_core import (
    ask_gyert,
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
from image_study import MAX_IMAGE_BYTES, analyze_image, prepare_image
from ai_core import AUDIO_ACTIONS

app = FastAPI(title="GyertAI — Web & Station OS")
os.makedirs("temp_audio", exist_ok=True)
app.mount("/audio", StaticFiles(directory="temp_audio"), name="audio")

# Контакт поддержки: показывается в справке на сайте.
SUPPORT_URL = "https://t.me/skyp_t0n"
SUPPORT_HANDLE = "@skyp_t0n"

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
<title>GyertAI — независимый искусственный интеллект</title>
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
    .photo-attachment { max-width: 760px; margin: 0 auto 8px; color: var(--muted); font-size: .85rem; overflow-wrap: anywhere; }
    .quiz { margin-top: 14px; white-space: normal; }
    .quiz fieldset { border: 1px solid var(--border); border-radius: 12px; padding: 10px; margin: 12px 0; min-width: 0; }
    .quiz label { display: block; padding: 4px; cursor: pointer; }
    .quiz label input { margin-right: 6px; }
    .quiz p { margin-top: 8px; }
</style>
</head>
<body>
<header class="topbar">
    <div class="brand">
        <!--{{BRAND_LOGO}}-->
        <div>
            <div class="brand-name">GyertAI</div>
        </div>
    </div>
    <div class="top-btns">
        <button class="btn btn-clear" onclick="clearChat()">Новый чат</button>
        <button class="btn btn-clear" onclick="openAccount()">Аккаунт</button>
        <a class="btn btn-clear btn-help" href="https://t.me/skyp_t0n" target="_blank" rel="noopener">Поддержка</a>
    </div>
</header>

<main class="chat-area" id="chat-box">
    <section class="welcome" id="welcome">
        <img class="welcome-logo" src="/logo.png" alt="" onerror="this.hidden=true">
        <h1>Чем помочь?</h1>
        <p>Напишите вопрос, прикрепите фото или разберите голосовую запись.</p>
        <div class="suggestions">
            <button class="btn btn-clear" onclick="choosePhoto('photo')">Решить пример по фото</button>
            <button class="btn btn-clear" onclick="choosePhoto('study')">Тест по конспекту</button>
            <button class="btn btn-clear" onclick="document.getElementById('analysis-file').click()">Выделить задачи из аудио</button>
            <button class="btn btn-clear" onclick="preparePrompt('Объясни, как работает солнечная батарея')">Объяснить сложную тему</button>
        </div>
    </section>
    <div class="chat-inner" id="chat-inner" role="log" aria-label="Диалог"></div>
</main>

<div class="composer">
    <div class="chat-settings">
        <button class="btn btn-clear" id="theme-switch" type="button" onclick="toggleTheme()">Тема</button>
        <select id="chat-style" aria-label="Стиль общения" onchange="localStorage.setItem('gyert_style', this.value)">
            <option value="standard">Обычный</option><option value="casual">Неформальный</option><option value="brief">Коротко</option>
        </select>
        <button class="btn btn-clear" type="button" onclick="document.getElementById('analysis-file').click()">Разобрать аудио</button>
        <button class="btn btn-clear" type="button" onclick="showAnalysisHistory()">История разборов</button>
        <button class="btn btn-clear" type="button" onclick="choosePhoto('photo')">Прикрепить фото</button>
        <input type="file" id="photo-file" accept="image/jpeg,image/png,image/webp" hidden onchange="attachPhoto(this)">
        <input type="file" id="analysis-file" accept="audio/*,.ogg,.webm,.m4a" hidden onchange="analyzeFile(this)">
    </div>
    <div class="photo-attachment" id="photo-attachment" hidden>
        <span id="photo-label"></span>
        <button class="btn btn-clear" type="button" onclick="clearPhoto()">Убрать фото</button>
    </div>
    <div class="composer-inner">
        <input type="text" id="text-input" aria-label="Сообщение" placeholder="Напишите сообщение…" onkeydown="if(event.key==='Enter' && !event.isComposing) sendText()">
        <button class="icon-btn" id="mic-btn" onclick="toggleVoice()" aria-label="Записать голосовое сообщение" aria-pressed="false" title="Записать голосовое сообщение">🎙</button>
        <button class="icon-btn" onclick="sendText()" aria-label="Отправить">↑</button>
    </div>
    <div class="composer-hud">
        <label class="switch" title="Если включено, ответ приходит голосовым сообщением">
            <input type="checkbox" id="voice-toggle">
            <span class="switch-track"><span class="switch-thumb"></span></span>
            <span class="switch-label">Голосовые ответы</span>
        </label>
        <span id="voice-status" role="status"></span>
    </div>
</div>

<div class="modal-backdrop" id="acc-modal">
    <div class="modal">
        <h3>АККАУНТ GYERT AI</h3>

        <div id="acc-guest">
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
                <input class="field" id="r-pass" type="password" placeholder="Придумайте пароль">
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
        sessionId = "web_" + Math.random().toString(36).substring(7);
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
        "🧭 GyertAI — команды и поддержка",
        "",
        "/draw описание — нарисовать картинку, например /draw закат над городом",
        "🎙 кнопка у поля ввода — голосовое общение",
        "🔊 Голосовые ответы — ползунок над полем ввода: ответ приходит голосовым сообщением",
        "👤 Аккаунт — вход, подписка, промокод",
        "",
        "💬 Поддержка: @skyp_t0n — https://t.me/skyp_t0n",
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
        const avatar = document.createElement('div');
        avatar.className = 'avatar';
        avatar.innerText = sender === 'user' ? 'ВЫ' : 'AI';
        const bubble = document.createElement('div');
        bubble.className = 'bubble';
        bubble.innerText = text;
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
    let pickerMode = 'photo';
    function choosePhoto(mode) {
        if (isBusy || isRecording || textInput.disabled) return;
        pickerMode = mode;
        document.getElementById('photo-file').click();
    }

    function attachPhoto(input) {
        const file = input.files[0];
        input.value = '';
        if (!file) return;
        if (file.size > 8 * 1024 * 1024) {
            setVoiceStatus('Выберите фото до 8 МБ.');
            return;
        }
        photo = {file, mode: pickerMode};
        document.getElementById('photo-label').textContent =
            (photo.mode === 'study' ? 'Тест по конспекту · ' : 'Фото · ') + file.name;
        document.getElementById('photo-attachment').hidden = false;
        textInput.placeholder = photo.mode === 'study' ? 'Тема теста, если нужно…' : 'Что нужно сделать с фото?';
        setVoiceStatus('');
        textInput.focus();
    }

    function clearPhoto() {
        photo = null;
        document.getElementById('photo-attachment').hidden = true;
        textInput.placeholder = 'Напишите сообщение…';
    }

    function renderQuiz(bubble, questions) {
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
        form.append(check, score);
        form.onsubmit = event => {
            event.preventDefault();
            const answers = new FormData(form);
            let points = 0;
            questions.forEach((item, index) => {
                const correct = Number(answers.get('question-' + index)) === item.correct;
                if (correct) points++;
                feedback[index].textContent = (correct ? 'Верно. ' : 'Ответ: ' + item.choices[item.correct] + '. ') + item.explanation;
                feedback[index].hidden = false;
            });
            score.textContent = 'Результат: ' + points + ' из ' + questions.length;
        };
        bubble.appendChild(form);
    }

    async function sendPhoto(prompt) {
        const selected = photo;
        const fd = new FormData();
        fd.append('file', selected.file);
        fd.append('text', prompt);
        fd.append('mode', selected.mode);
        fd.append('session_id', sessionId);
        fd.append('token', accToken);
        setInputEnabled(false);
        setVoiceStatus('Разбираю фото…');
        try {
            const response = await fetch('/api/photo', {method: 'POST', body: fd});
            const result = await response.json();
            if (!response.ok) throw new Error(result.error);
            addMessage((selected.mode === 'study' ? 'Тест по конспекту' : 'Фото') +
                ' · ' + selected.file.name + (prompt ? ' — ' + prompt : ''), 'user');
            const bubble = addMessage(result.reply, 'ai');
            if (result.questions?.length) renderQuiz(bubble, result.questions);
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
        if (isBusy || isRecording || textInput.disabled) return;
        const fd = new FormData();
        fd.append('session_id', sessionId);
        const response = await fetch('/api/clear', { method: 'POST', body: fd }).catch(() => null);
        if (!response?.ok) {
            setVoiceStatus('Не удалось начать новый чат. Попробуйте ещё раз.');
            return;
        }
        activeVoiceAudio?.pause();
        clearPhoto();
        chatInner.replaceChildren();
        document.getElementById('welcome').hidden = false;
        setVoiceStatus('');
        textInput.focus();
    }

    async function sendText() {
        if (isBusy || isRecording || textInput.disabled) return;
        const text = textInput.value.trim();
        if (photo) return sendPhoto(text);
        if (!text) return;
        textInput.value = '';
        addMessage(text, 'user');
        // /help — локальная справка, запрос к ядру и лимит не расходуются
        if (text.toLowerCase() === '/help') {
            addMessage(HELP_TEXT, 'ai');
            return;
        }
        showTyping();
        setInputEnabled(false);

        const fd = new FormData();
        fd.append('text', text);
        fd.append('session_id', sessionId);
        fd.append('token', accToken);
        fd.append('voice', voiceToggle.checked ? '1' : '0');
        fd.append('defer_audio', '1');
        fd.append('style', styleSelect.value);
        try {
            const res = await fetch('/api/chat_text', { method: 'POST', body: fd });
            const data = await res.json();
            hideTyping();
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
            addMessage("Ошибка соединения: " + e, 'ai');
        } finally {
            setInputEnabled(true);
            textInput.focus();
        }
    }

    // --- Голосовой режим без полноэкранных окон ---------------------------
    function setVoiceStatus(text) {
        voiceStatus.innerText = text;
    }

    function stopStream() {
        if (mediaStream) {
            mediaStream.getTracks().forEach(t => t.stop());
            mediaStream = null;
        }
    }

    async function toggleVoice() {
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
                    const blob = new Blob(audioChunks, { type: mediaRecorder.mimeType || 'audio/webm' });
                    audioChunks = [];
                    await sendVoice(blob);
                };
                mediaRecorder.start();
                isRecording = true;
                micBtn.setAttribute('aria-pressed', 'true');
                micBtn.setAttribute('aria-label', 'Остановить запись и отправить');
                setVoiceStatus('Слушаю… Нажмите ещё раз, чтобы отправить.');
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
            micBtn.setAttribute('aria-pressed', 'false');
            micBtn.setAttribute('aria-label', 'Записать голосовое сообщение');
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
        try {
            const res = await fetch('/api/voice', { method: 'POST', body: fd });
            const data = await res.json();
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
                showAnalysis(data.user_text, data.reply, data.analysis_id, false);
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

    function showAnalysis(transcript, summary, id, showTranscript) {
        const bubble = addMessage(summary, 'ai');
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
        bubble.appendChild(note);
        try {
            const audioUrl = await waitForVoice(audioId);
            note.remove();
            if (bubble.isConnected) renderVoice(audioUrl, '', bubble);
        } catch (e) {
            note.textContent = e.message;
        }
    }

    async function waitForVoice(id) {
        const deadline = Date.now() + 45000;
        while (Date.now() < deadline) {
            const response = await fetch('/api/voice/audio/' + id, { cache: 'no-store' });
            if (response.ok && response.status !== 202) return (await response.json()).audio_url;
            if (response.status !== 202) break;
            await new Promise(resolve => setTimeout(resolve, 750));
        }
        throw new Error('Не удалось подготовить звук. Текст ответа уже в чате.');
    }

    // --- Аккаунт, подписка и промокоды ------------------------------------
    let accToken = localStorage.getItem('gyert_token') || '';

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
            if (data.username) { accShowUser(data); } else { accForget(); }
        } catch (e) {
            accShowGuest();
        }
    }

    function accForget() {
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
        accToken = data.token;
        localStorage.setItem('gyert_token', accToken);
        accMsg('Аккаунт создан — добро пожаловать!', true);
        loadAccount();
    }

    async function accLogin() {
        const data = await accPost('/api/account/login', {
            login: document.getElementById('l-login').value.trim(),
            password: document.getElementById('l-pass').value,
        });
        if (!data.ok) { accMsg(data.error, false); return; }
        accToken = data.token;
        localStorage.setItem('gyert_token', accToken);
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
        accMsg('Вы вышли из аккаунта.');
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
            } else {
                const field = document.getElementById('r-user');
                if (field && data.username) field.value = data.username;
            }
        } catch (e) {}
    }
    initMiniApp();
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
    return page.replace("<!--{{BRAND_LOGO}}-->", brand_logo)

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


@app.get("/api/image-provider")
async def api_image_provider():
    configured = bool(os.environ.get("CLOUDFLARE_API_TOKEN") and os.environ.get("CLOUDFLARE_ACCOUNT_ID"))
    return {"provider": "cloudflare-flux" if configured else "pollinations", "flux_configured": configured}

@app.post("/api/clear")
async def api_clear(session_id: str = Form("default")):
    clear_history(session_id)
    return {"status": "ok"}

@app.post("/api/chat_text")
async def api_chat_text(
    background_tasks: BackgroundTasks,
    text: str = Form(...), session_id: str = Form("default"), token: str = Form(""),
    voice: str = Form("0"), defer_audio: str = Form("0"), style: str = Form("standard"),
):
    identity = accounts.resolve_identity(accounts.username_by_token(token), session_id)
    allowed, left = accounts.consume_request(identity)
    if not allowed:
        return JSONResponse(status_code=429, content={"error": limit_message()})
    prompt = draw_prompt(text)
    if prompt is not None:
        if not prompt:
            return {
                "reply": "Опишите картинку после команды, например: "
                         "/draw кот в космическом шлеме",
                "left": left,
            }
        try:
            hosted_image = await provider_image(prompt)
        except RuntimeError as error:
            return JSONResponse(status_code=503, content={"error": str(error)})
        if hosted_image is None:
            image = image_url(await enhance_image_prompt(prompt))
        else:
            image = "data:image/jpeg;base64," + base64.b64encode(hosted_image).decode("ascii")
        return {
            "reply": f"🎨 Рисую: {prompt}",
            "image": image,
            "left": left,
        }
    try:
        reply = await ask_gyert(session_id, text, style)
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
    except Exception as e: return JSONResponse(status_code=500, content={"error": str(e)})

@app.post("/api/photo")
async def api_photo(file: UploadFile = File(...), text: str = Form(""), mode: str = Form("photo"),
                    token: str = Form(""), session_id: str = Form("default")):
    if mode not in {"photo", "study"} or len(text) > 2000:
        return JSONResponse(status_code=400, content={"error": "Выберите режим и запрос до 2000 символов."})
    raw = await file.read(MAX_IMAGE_BYTES + 1)
    if len(raw) > MAX_IMAGE_BYTES:
        return JSONResponse(status_code=413, content={"error": "Выберите фото до 8 МБ."})
    try:
        photo_url = await asyncio.to_thread(prepare_image, raw)
    except ValueError as error:
        return JSONResponse(status_code=400, content={"error": str(error)})
    identity = accounts.resolve_identity(accounts.username_by_token(token), session_id)
    allowed, left = accounts.consume_request(identity)
    if not allowed:
        return JSONResponse(status_code=429, content={"error": limit_message()})
    prompt = text.strip() or ("Разбери этот конспект и подготовь тест." if mode == "study"
                              else "Объясни, что на фото, и разбери задачу, если она есть.")
    try:
        result = await asyncio.to_thread(analyze_image, photo_url, prompt, mode)
        return {**result, "left": left}
    except Exception as error:
        print(f"[PHOTO] {type(error).__name__}")
        return JSONResponse(status_code=502, content={"error": "Не удалось разобрать фото. Попробуйте ещё раз."})


@app.post("/api/voice")
async def api_voice(
    background_tasks: BackgroundTasks,
    file: UploadFile = File(...), session_id: str = Form("default"), token: str = Form(""),
    defer_audio: str = Form("0"), style: str = Form("standard"), mode: str = Form("chat"),
):
    identity = accounts.resolve_identity(accounts.username_by_token(token), session_id)
    allowed, left = accounts.consume_request(identity)
    if not allowed:
        return JSONResponse(status_code=429, content={"error": limit_message()})
    suffix = os.path.splitext(file.filename or "")[1].lower()
    if suffix not in {".wav", ".webm", ".ogg", ".mp3", ".m4a", ".flac", ".mp4", ".mpeg", ".mpga"}:
        return JSONResponse(status_code=400, content={"error": "Выберите поддерживаемый аудиофайл."})
    temp_in = os.path.join("temp_audio", f"in_{uuid.uuid4()}{suffix}")
    try:
        audio = await file.read(20 * 1024 * 1024 + 1)
        if len(audio) > 20 * 1024 * 1024:
            return JSONResponse(status_code=413, content={"error": "Максимальный размер аудио — 20 МБ."})
        with open(temp_in, "wb") as f:
            f.write(audio)
        user_text = await speech_to_text(temp_in)
        if not user_text.strip():
            return JSONResponse(status_code=400, content={"error": "Речь не распознана. Попробуйте ещё раз."})
        if mode == "analyze":
            summary = await analyze_transcript(user_text)
            key = voice_library.save(identity, user_text, summary) if identity.startswith("user:") else None
            return {"user_text": user_text, "reply": summary, "left": left, "analysis_id": key}
        reply = await ask_gyert(session_id, user_text, style)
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
    except Exception as e: return JSONResponse(status_code=500, content={"error": str(e)})
    finally:
        if os.path.exists(temp_in): os.remove(temp_in)


@app.post("/api/analyses/{operation}")
async def api_analyses(operation: str, token: str = Form(""), session_id: str = Form("default"),
                       id: str = Form(""), transcript: str = Form(""), action: str = Form("")):
    identity = accounts.resolve_identity(accounts.username_by_token(token), session_id)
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
    background_tasks.add_task(synthesize_voice_reply, audio_id, reply)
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


@app.get("/api/voice/audio/{audio_id}")
async def voice_audio_status(audio_id: uuid.UUID):
    filename = audio_id.hex
    if os.path.exists(os.path.join("temp_audio", f"{filename}.mp3")):
        return {"audio_url": f"/audio/{filename}.mp3"}
    if os.path.exists(os.path.join("temp_audio", f"{filename}.pending")):
        return JSONResponse(status_code=202, content={"status": "pending"})
    return JSONResponse(status_code=404, content={"error": "audio_unavailable"})

@app.post("/api/esp32_audio")
async def api_esp32(file: UploadFile = File(...)):
    temp_in = os.path.join("temp_audio", f"esp_{uuid.uuid4()}.wav")
    audio_out = os.path.join("temp_audio", f"esp_out_{uuid.uuid4()}.mp3")
    try:
        with open(temp_in, "wb") as f:
            f.write(await file.read())
        text = await speech_to_text(temp_in)
        if not text.strip():
            return JSONResponse(status_code=400, content={"error": "Речь не распознана."})
        reply = await ask_gyert("esp32_hardware_station", text)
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
    username = accounts.authenticate(data.get("login", ""), data.get("password", ""))
    if not username:
        return _deny("Неверный логин или пароль.")
    return {"ok": True, "token": accounts.issue_token(username), "username": username}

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
