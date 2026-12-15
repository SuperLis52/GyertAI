"""Read-only school lookup, restricted to configured groups. No transcript storage."""
import asyncio
import hmac
import os
import re
import time
from datetime import datetime, timedelta, timezone

import aiohttp
from fastapi import APIRouter, HTTPException, Request

router = APIRouter()
API = "https://platform-api2.max.ru"
LOCAL = timezone(timedelta(hours=4))
last = {}
seen = {}
SUBJECTS = (
    r"математ|алгебр|геометр", "физик", "хими", "русск", "литератур",
    "биолог", "истори", "англи", "информат", "географ", "обществозн",
)
HOME = r"домаш|д[./ ]?з\b|зада[нл]|упр|решить|выучить|параграф|стр\.|§|№"
SCHEDULE = r"расписан|замен|урок|заняти|перенос|отмен|первой пар|^\s*1[.)]"
REMOTE = r"дистант|дистанц|удал[её]н|онлайн|\bочно\b"


def lookup(question, rows, now):
    q = question.lower()
    subject = next((p for p in SUBJECTS if re.search(p, q)), None)
    pattern = REMOTE if re.search(REMOTE, q) else SCHEDULE if re.search(SCHEDULE, q) else HOME
    if not subject and pattern == HOME and not re.search(HOME + "|задали", q):
        return "Спроси про домашнее задание, расписание или дистант. Например: что задали по математике?"
    if subject and "математ" not in q and subject == SUBJECTS[0]:
        subject = "алгебр" if "алгебр" in q else "геометр"
    tomorrow = "завтра" in q
    target = now.date() + timedelta(days=int(tomorrow))
    quotes = []
    for row in sorted(rows, key=lambda x: x.get("timestamp", 0), reverse=True):
        if (row.get("sender") or {}).get("is_bot"):
            continue
        text = ((row.get("body") or {}).get("text") or "").strip()
        if not text or "?" in text or text.startswith("@") or re.match(r"(?i)(что|кто|како\w*|подскажите)\b", text):
            continue
        stamp = datetime.fromtimestamp(row.get("timestamp", 0)/1000, LOCAL)
        if not timedelta(0) <= now - stamp <= timedelta(days=7):
            continue
        if subject and not re.search(subject, text, re.I):
            continue
        if not re.search(pattern, text, re.I | re.M) and not (
            subject and pattern == HOME and re.search(r"\d+",text) and not re.search(SCHEDULE,text,re.I)
        ):
            continue
        if tomorrow:
            days = "понедельник вторник сред четверг пятниц суббот воскресень".split()
            weekday = days[target.weekday()]
            explicit = re.search(rf"\b0?{target.day}[./]0?{target.month}\b|\b{weekday}\w*\b", text, re.I)
            if not explicit and not (stamp.date() == now.date() and re.search(r"\bзавтра\b", text, re.I)):
                continue
        quotes.append(f"{stamp:%d.%m %H:%M} · «{text[:550]}{'…' if len(text)>550 else ''}»")
        if len(quotes) == 3:
            break
    heading = f"На {target:%d.%m} " if tomorrow else ""
    if not quotes:
        return heading + "не нашёл подтверждения в последних 100 сообщениях за неделю. Уточните у учителя."
    return heading + "нашёл в чате (сначала свежие сообщения):\n\n" + "\n\n".join(quotes)


def addressed(message):
    sender = message.get("sender") or {}
    recipient = message.get("recipient") or {}
    group = str(recipient.get("chat_id"))
    if sender.get("is_bot") or recipient.get("chat_type") != "chat":
        return
    if group not in {x.strip() for x in os.getenv("MAX_CHAT_IDS","").split(",") if x.strip()}:
        return
    body = message.get("body") or {}
    alias = re.escape(os.getenv("MAX_BOT_USERNAME","").strip().lstrip("@") or "gyert_bot")
    match = re.match(rf"^\s*@(?:{alias}|герт|гербот|gyert|gertbot)(?!\w)[,:! ]*", body.get("text") or "", re.I)
    if match and body.get("mid"):
        return group, body["mid"], body["text"][match.end():]


@router.post("/api/max/webhook")
async def webhook(request: Request):
    token = os.getenv("MAX_BOT_TOKEN")
    secret = os.getenv("MAX_WEBHOOK_SECRET")
    if not token or not secret or not hmac.compare_digest(request.headers.get("X-Max-Bot-Api-Secret","").encode(),secret.encode()):
        raise HTTPException(403)
    update = await request.json()
    query = addressed(update.get("message") or {}) if update.get("update_type") == "message_created" else None
    if not query:
        return {"ok": True}
    group, mid, question = query
    now = time.monotonic()
    key = (group,mid)
    for old in [k for k,v in seen.items() if now-v > 7200]:
        seen.pop(old,None)
    if key in seen or now-last.get(group,-10) < 1:
        return {"ok":True}
    last[group] = seen[key] = now
    try:
        async with aiohttp.ClientSession(headers={"Authorization":token},timeout=aiohttp.ClientTimeout(total=9)) as client:
            async with client.get(API+"/messages",params={"chat_id":group,"count":100},allow_redirects=False) as res:
                if res.status != 200:
                    raise HTTPException(502)
                rows = (await res.json())["messages"]
            answer = lookup(question,rows,datetime.now(LOCAL))
            async with client.post(API+"/messages",params={"chat_id":group},json={"text":answer,"notify":False},allow_redirects=False) as res:
                if res.status != 200:
                    raise HTTPException(502)
    except (aiohttp.ClientError, asyncio.TimeoutError, HTTPException, ValueError, KeyError):
        seen.pop(key,None)
        raise HTTPException(502) from None
    return {"ok":True}

async def subscribe():
    """Run explicitly from the configured environment after MAX approval."""
    token = os.environ["MAX_BOT_TOKEN"]
    secret = os.environ["MAX_WEBHOOK_SECRET"]
    if not re.fullmatch(r"[a-zA-Z0-9_-]{32,128}", secret):
        raise SystemExit("Use 32–128 random letters, digits, _ or -")
    async with aiohttp.ClientSession(headers={"Authorization":token},timeout=aiohttp.ClientTimeout(total=15)) as client:
        async with client.post(API+"/subscriptions", json={
            "url":"https://gyertai.onrender.com/api/max/webhook",
            "update_types":["message_created"],"secret":secret
        },allow_redirects=False) as response:
            if response.status != 200 or not (await response.json()).get("success"):
                raise RuntimeError(f"MAX subscription failed ({response.status})")


if __name__ == "__main__":
    asyncio.run(subscribe())
