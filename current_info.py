"""Current information for GyertAI and GS. Never send chat history or profile data."""
import re
import ssl
import certifi
import threading
from functools import lru_cache
import time
from datetime import datetime, timedelta, timezone
from email.utils import parsedate_to_datetime
from urllib.parse import urlencode, urlsplit
from urllib.request import Request, urlopen
import json
from defusedxml import ElementTree

UA = "GyertAI/0.7 (+https://github.com/SuperLis52/GyertAI)"
CITIES = {
    "Саратов": ("саратов",51.53,46.03,4),
    "Энгельс": ("энгельс",51.48,46.11,4),
    "Москва": ("москв",55.75,37.62,3),
    "Санкт-Петербург": ("санкт-петербург|питер|петербург",59.94,30.31,3),
    "Самара": ("самар",53.20,50.15,4),
    "Казань": ("казан",55.79,49.12,3),
    "Сочи": ("сочи",43.59,39.72,3),
    "Екатеринбург": ("екатеринбург",56.84,60.61,5),
    "Новосибирск": ("новосибирск",55.03,82.92,7),
    "Владивосток": ("владивосток",43.12,131.89,10),
}
_cache = {}
@lru_cache(maxsize=32)
def _lock(url):
    return threading.Lock()


def fetch(url, ttl):
    with _lock(url):
        expiry, data = _cache.get(url,(0,None))
        if expiry > time.time():
            return data
        with urlopen(Request(url,headers={"User-Agent":UA}),timeout=6,context=ssl.create_default_context(cafile=certifi.where())) as response:
            data = response.read(2500001)
            if len(data)>2500000:
                raise ValueError("oversized feed")
            expiry = time.time()+ttl
            if response.headers.get("Expires"):
                try:
                    expiry = max(expiry, parsedate_to_datetime(response.headers["Expires"]).timestamp())
                except (TypeError, ValueError):
                    pass
        _cache[url] = expiry, data
        return data


def weather(city, tomorrow):
    _,lat,lon,hours = CITIES[city]
    zone = timezone(timedelta(hours=hours))
    now = datetime.now(zone)
    url = f"https://api.met.no/weatherapi/locationforecast/2.0/compact?lat={lat}&lon={lon}"
    props = json.loads(fetch(url,600))["properties"]
    stamp = datetime.fromisoformat(props["meta"]["updated_at"]).astimezone(zone)
    if abs(now-stamp)>timedelta(hours=12):
        raise ValueError("stale forecast")
    points = [(datetime.fromisoformat(r["time"]).astimezone(zone),r["data"]) for r in props["timeseries"]]
    if tomorrow:
        day = now.date()+timedelta(days=1)
        temps = [d["instant"]["details"]["air_temperature"] for t,d in points if t.date()==day]
        if len(temps)<12:
            raise ValueError("incomplete")
        answer = f"{city}. Завтра, {day:%d.%m}, от {min(temps):.0f} до {max(temps):.0f} °C."
    else:
        t,d = min(points,key=lambda x:abs(x[0]-now))
        if abs(t-now)>timedelta(hours=2):
            raise ValueError("stale")
        info = d["instant"]["details"]
        answer = f"{city}. Прогноз на {t:%H:%M} по местному времени: {info['air_temperature']:.0f} °C, ветер {info['wind_speed']:.0f} м/с."
        rain = d.get("next_1_hours",{}).get("details",{}).get("precipitation_amount")
        if rain is not None:
            answer += f" Осадки за ближайший час — {rain:g} мм."
    return answer+f" Обновлено {stamp:%d.%m в %H:%M}.\n\nИсточники\nMET Norway, округление GyertAI\nhttps://api.met.no/\nhttps://creativecommons.org/licenses/by/4.0/"


def headlines(topic):
    url = "https://news.google.com/rss/search?"+urlencode(dict(q=topic+" when:7d",hl="ru",gl="RU",ceid="RU:ru"))
    root = ElementTree.fromstring(fetch(url,300))
    hits = []
    publishers = set()
    now = datetime.now(timezone.utc)
    for item in root.findall("./channel/item"):
        title = " ".join(item.findtext("title","").split())
        link = item.findtext("link","")
        publisher = item.findtext("source","")
        try:
            date = parsedate_to_datetime(item.findtext("pubDate",""))
            if not timedelta() <= now-date <= timedelta(days=7):
                continue
        except (ValueError,TypeError):
            continue
        if not title or not publisher or urlsplit(link).netloc!="news.google.com" or not link.startswith("https://"):
            continue
        if topic.startswith("Трамп") and not all(re.search(p,title,re.I) for p in ("трамп","путин","встреч|переговор")):
            continue
        if topic.startswith("Трамп") and not re.search(
            r"(?:встреч\w*|переговор\w*)\s+(?:президентов\s+)?(?:трамп\w*|путин\w*)\s+(?:и|с)\s+(?:трамп\w*|путин\w*)|(?:трамп\w*|путин\w*)\s+(?:и|с)\s+(?:трамп\w*|путин\w*)\s+(?:провели|встретились)",title,re.I):
            continue
        hits.append((date,publisher,title,link))
    results = []
    for date,source,title,link in sorted(hits,reverse=True):
        if source in publishers:
            continue
        publishers.add(source)
        results.append((date,title,link))
        if len(results)==3:
            break
    return results


def route(text, default_city=None):
    if len(text)>350 or "\n" in text:
        return None
    q = text.lower().replace("ё","е")
    if re.search(r"\b(напиши|придумай|переведи|сочини|объясни|объясните|нарисуй|создай|исправь)\b",q):
        return None
    if re.search(r"\bпогод[ауыей]?\b|сколько градусов|нужен ли зонт",q):
        city = next((name for name,(pattern,*_) in CITIES.items() if re.search(r"\b(?:"+pattern+r")\w*\b",q)),None)
        if not city and not re.search(r"\b(?:в|во|для)\s+(?!городе\b)\w+",q):
            city = default_city
        if city not in CITIES:
            return "Уточни город. Сейчас доступны " + ", ".join(CITIES) + "."
        if re.search("послезавтра|вчера|недел|выходн|понедель|вторник|среду|четверг|пятниц|суббот|воскресен",q):
            return "Пока есть прогноз на ближайший час и на завтра."
        try:
            return weather(city, "завтра" in q)
        except (OSError,ValueError,KeyError,TypeError):
            return "Сейчас нет свежего прогноза. Попробуй позже."
    if "путин" in q and "трамп" in q and re.search("встреч|переговор|саммит",q):
        topic = "Трамп Путин встреча"
    elif re.search(r"\bновост[иейя]\w*",q):
        topic = next((t for k,t in (("спорт","спорт"),("технолог","технологии"),("саратов","Саратов"),("космос","космос")) if k in q),"главные новости")
    else:
        return None
    try:
        results = headlines(topic)
    except (OSError,ValueError,ElementTree.ParseError):
        return "Не удалось обновить ленту. Не могу подтвердить последние события."
    if "сегодня" in q:
        tz = timezone(timedelta(hours=4))
        results = [r for r in results if r[0].astimezone(tz).date()==datetime.now(tz).date()]
        if not results:
            return "В ленте пока нет подходящих публикаций за сегодня."
    if not results:
        return "За последние семь дней подходящих публикаций не нашёл. Уточни дату или тему."
    intro = "Это заголовки СМИ за неделю. Итоги встречи по ним не подтверждены." if topic.startswith("Трамп") else "Последние публикации по теме «"+topic+"»."
    return intro + "\n" + "\n".join(f"{d.astimezone(timezone(timedelta(hours=4))):%d.%m} — {title}" for d,title,_ in results)+"\n\nИсточники\n"+"\n".join(link for _,_,link in results)
