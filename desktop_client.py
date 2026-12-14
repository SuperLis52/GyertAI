"""HTTP client for the native Windows UI. Provider keys stay on the server."""

import os
import time
import json
from pathlib import Path
from urllib.parse import urljoin, urlsplit

import requests


class DesktopClient:
    def __init__(self):
        self.base = os.environ.get("GYERT_SERVER_URL", "https://gyertai.onrender.com").rstrip("/") + "/"
        self.http = requests.Session()
        self.token = ""
        self.shared = False
        self.chat_id = ""

    def login(self, login, password):
        response = self.http.post(urljoin(self.base, "api/account/login"),
                                  json={"login": login, "password": password}, timeout=30)
        response.raise_for_status()
        data = response.json()
        if not data.get("ok"):
            raise RuntimeError(data.get("error", "Не удалось войти."))
        self.token = data["token"]

    def analyses(self, operation, **fields):
        return self._post(f"api/analyses/{operation}", {"token": self.token, **fields})

    def chats(self, action="list", **fields):
        return self._post("api/chats", {"token": self.token, "action": action, **fields})

    def shared_history(self):
        return self._post("api/shared/history", {"token": self.token, "chat": self.chat_id})["turns"]

    def shared_attachment(self, media_id):
        response = self.http.post(urljoin(self.base, "api/shared/attachment"),
                                  data={"token": self.token, "id": media_id, "chat": self.chat_id}, timeout=30)
        if not response.ok:
            raise RuntimeError("Вложение недоступно.")
        return response.content

    def _post(self, path, data, files=None):
        response = self.http.post(urljoin(self.base, path), data=data, files=files, timeout=(10, 140))
        try:
            result = response.json()
        except ValueError:
            raise RuntimeError("GyertAI не вернул ответ. Попробуйте ещё раз.") from None
        if not response.ok:
            raise RuntimeError(result.get("error") or result.get("detail") or "Сервер отклонил запрос.")
        return result

    def chat(self, text, session_id, style, voice, on_delta=None):
        data = {
            "text": text, "session_id": session_id, "style": style,
            "voice": "1" if voice else "0", "defer_audio": "1", "token": self.token,
            "shared": str(self.shared).lower(), "chat": self.chat_id,
        }
        if not on_delta:
            return self._post("api/chat_text", data)
        data["stream"] = "true"
        with self.http.post(urljoin(self.base, "api/chat_text"), data=data,
                            timeout=(10, 140), stream=True) as response:
            if "ndjson" not in response.headers.get("Content-Type", ""):
                result = response.json()
                if not response.ok:
                    raise RuntimeError(result.get("error") or result.get("detail"))
                return result
            for line in response.iter_lines(chunk_size=1):
                if not line:
                    continue
                event = json.loads(line)
                if "error" in event:
                    raise RuntimeError(event["error"])
                if "reply" in event:
                    return event
                on_delta(event["delta"])
        raise RuntimeError("Соединение прервано. Откройте чат ещё раз.")

    def voice(self, path, session_id, style, mode):
        file = Path(path)
        if file.stat().st_size > 20 * 1024 * 1024:
            raise RuntimeError("Выберите аудио до 20 МБ.")
        with file.open("rb") as stream:
            return self._post("api/voice", {
                "session_id": session_id, "style": style, "mode": mode, "defer_audio": "1", "token": self.token,
                "shared": str(self.shared).lower(), "chat": self.chat_id,
            }, {"file": (file.name, stream)})

    def audio(self, result, destination):
        audio_id = result.get("audio_id")
        audio_url = result.get("audio_url")
        if audio_id:
            deadline = time.monotonic() + 50
            while time.monotonic() < deadline:
                status = self.http.get(urljoin(self.base, f"api/voice/audio/{audio_id}"), timeout=12)
                if status.status_code == 202:
                    time.sleep(.65)
                    continue
                status.raise_for_status()
                audio_url = status.json()["audio_url"]
                break
            if not audio_url:
                raise RuntimeError("Озвучка не успела подготовиться.")
        if not audio_url:
            return False
        url = urljoin(self.base, audio_url)
        if urlsplit(url).netloc != urlsplit(self.base).netloc:
            raise RuntimeError("Не удалось проверить адрес аудио.")
        response = self.http.get(url, timeout=15)
        response.raise_for_status()
        Path(destination).write_bytes(response.content)
        return True
