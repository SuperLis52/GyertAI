import os
import sys
import json
import base64
import io
from pathlib import Path
from tkinter import filedialog, simpledialog

DATA_DIR = Path(os.environ.get("GYERT_DESKTOP_DATA_DIR") or Path(os.environ.get("LOCALAPPDATA") or Path.home()) / "GyertAI")
SETTINGS_FILE = DATA_DIR / "settings.json"

# Установленное приложение живёт в Program Files, куда писать нельзя, поэтому
# база памяти и временные аудиофайлы хранятся в профиле пользователя.
if getattr(sys, "frozen", False):
    DATA_DIR.mkdir(parents=True, exist_ok=True)
    os.chdir(DATA_DIR)

import uuid
import threading
import time
import queue
import webbrowser
import tkinter as tk
import customtkinter as ctk
import sounddevice as sd
import soundfile as sf
import numpy as np
import pygame
from PIL import Image
from desktop_client import DesktopClient
from public_pages import BRAND, FOUNDER, PUBLIC_LINKS, copyright_line

ctk.set_appearance_mode("light")
ctk.set_default_color_theme("blue")

# --- Палитра GyertAI: та же, что на сайте gyertai.onrender.com ---
C_BG = ("#f7f8fc", "#121426")
C_PANEL = ("#ffffff", "#1b2036")
C_PANEL_2 = ("#ffffff", "#252b44")
C_PANEL_3 = ("#edeaff", "#37306a")
C_BORDER = ("#dce0ef", "#3a415e")
C_LINE = C_BORDER
C_ACCENT = ("#473bc4", "#b6a8ff")
C_TEXT = ("#192035", "#f3f4ff")
C_MUTED = ("#505b77", "#bec7e0")
C_FAINT = ("#67728d", "#a7b0ce")
C_USER = ("#e9e5ff", "#37306a")
C_USER_TEXT = C_TEXT
C_AI = C_TEXT
C_DANGER = "#f43f5e"

MONO = "Consolas"
UI = "Segoe UI"

# Логотип: PNG с прозрачным фоном, тот же файл, что на сайте и в боте.
LOGO_FILE = str(Path(getattr(sys, "_MEIPASS", Path(__file__).parent)) / "assets" / "logo.png")
STYLES = {"Обычный": "standard", "Неформальный": "casual", "Коротко": "brief", "Подробно": "detailed", "Наставник": "mentor"}

SUPPORT_URL = "https://gyertai.onrender.com/help"

HELP_TEXT = "\n".join([
    "GyertAI — справка по командам",
    "",
    "/draw описание — нарисовать картинку, например /draw закат над городом",
    "🎙 у поля ввода — голосовое общение",
    "🔊 Голосовые ответы — ползунок в строке ниже: ответ приходит голосовым сообщением",
    "🧹 Очистить — сбросить память диалога",
    "",
    "Справка о входе и истории доступна под полем ввода.",
])

# Цвет статуса в нижней HUD-строке — по состоянию ядра.
STATUS_COLORS = {
    "idle": C_ACCENT,
    "listening": "#fb7185",
    "thinking": "#c084fc",
    "speaking": "#34d399",
}


class GyertDesktopApp(ctk.CTk):
    def __init__(self):
        super().__init__()
        self.title(f"GyertAI · {BRAND}")
        self.geometry("680x900")
        self.minsize(600, 760)
        self.configure(fg_color=C_BG)

        self.client = DesktopClient()
        try:
            self.settings = json.loads(SETTINGS_FILE.read_text(encoding="utf-8"))
            if not isinstance(self.settings, dict):
                self.settings = {}
        except (OSError, ValueError):
            self.settings = {}
        self.session_id = self.settings.get("session_id") or uuid.uuid4().hex
        self.style = self.settings.get("style", "Обычный")
        if self.style not in STYLES:
            self.style = "Обычный"
        self.theme = "dark" if self.settings.get("theme") == "dark" else "light"
        ctk.set_appearance_mode(self.theme)
        self._save_settings()
        self.is_recording = False
        self.is_busy = False
        self.audio_frames = []
        self.sample_rate = 16000
        # Ползунок «голосовые ответы»: включён — ответ приходит голосовым сообщением.
        self.voice_replies = False

        # Очередь сообщений из рабочих потоков: tkinter нельзя трогать не из главного.
        self._ui_queue = queue.Queue()
        self._row_index = 0

        self.grid_columnconfigure(0, weight=1)
        self.grid_rowconfigure(1, weight=1)

        self._build_topbar()
        self._build_chat()
        self._build_composer()

        self.after(60, self._drain_ui_queue)

    # ---------- Интерфейс ----------

    def _build_topbar(self):
        bar = ctk.CTkFrame(self, fg_color=C_PANEL, corner_radius=0)
        bar.grid(row=0, column=0, sticky="ew")
        bar.grid_columnconfigure(0, weight=1)

        inner = ctk.CTkFrame(bar, fg_color="transparent")
        inner.grid(row=0, column=0, sticky="ew", padx=18, pady=12)
        inner.grid_columnconfigure(0, weight=1)

        brand = ctk.CTkFrame(inner, fg_color="transparent")
        brand.grid(row=0, column=0, sticky="w")

        logo = self._load_logo()
        if logo is not None:
            self._logo_image = logo
            ctk.CTkLabel(brand, image=logo, text="").pack(side="left", padx=(0, 12))

        names = ctk.CTkFrame(brand, fg_color="transparent")
        names.pack(side="left")
        ctk.CTkLabel(
            names, text="GyertAI", font=ctk.CTkFont(family=UI, size=22, weight="bold"),
            text_color=C_ACCENT
        ).pack(anchor="w")
        buttons = ctk.CTkFrame(inner, fg_color="transparent")
        buttons.grid(row=0, column=1, sticky="e")

        ctk.CTkButton(
            buttons, text="Новый чат", height=32, corner_radius=12, width=90,
            fg_color=C_PANEL_2, hover_color=C_PANEL_3, text_color=C_MUTED,
            border_width=1, border_color=C_BORDER,
            font=ctk.CTkFont(family=MONO, size=11, weight="bold"),
            command=self.on_clear
        ).pack(side="left", padx=(0, 8))

        ctk.CTkButton(
            buttons, text="Тема", height=32, corner_radius=12, width=55,
            fg_color=C_PANEL_2, hover_color=C_PANEL_3, text_color=C_MUTED,
            border_width=1, border_color=C_BORDER,
            font=ctk.CTkFont(family=MONO, size=11, weight="bold"),
            command=self._toggle_theme
        ).pack(side="left")
        self.style_button = ctk.CTkButton(buttons, text=self.style + "  ⌄", width=120,
            corner_radius=14, command=self._styles, fg_color=C_PANEL_3, hover_color=C_PANEL_2, text_color=C_TEXT)
        self.style_button.pack(side="left", padx=(8, 0))
        ctk.CTkButton(buttons, text="История", width=67, command=self.open_analysis_history,
                      fg_color=C_PANEL_3, text_color=C_TEXT).pack(side="left", padx=(8, 0))

        # Тонкая светящаяся линия под шапкой — как на сайте
        ctk.CTkFrame(bar, height=1, fg_color=C_LINE).grid(row=1, column=0, sticky="ew")

    def _build_chat(self):
        self.chat_area = ctk.CTkScrollableFrame(self, fg_color="transparent", corner_radius=0)
        self.chat_area.grid(row=1, column=0, sticky="nsew", padx=12, pady=(14, 6))
        self.chat_area.grid_columnconfigure(0, weight=1)

        self._add_bubble(
            "Чем помочь? Напишите вопрос или задайте его голосом.",
            "ai"
        )

        shortcuts = ctk.CTkFrame(self.chat_area,fg_color="transparent")
        shortcuts.grid(row=self._row_index,column=0,sticky="w",padx=50,pady=(0,12))
        self._row_index += 1
        for label,prompt in (("Погода","Какая погода в "),("Новости","Главные новости сегодня"),("Технологии","Новости технологий")):
            ctk.CTkButton(shortcuts,text=label,command=lambda value=prompt:self._suggest(value),
                          width=104,height=32,corner_radius=16,fg_color=C_PANEL_3,
                          hover_color=C_PANEL_2,text_color=C_TEXT).pack(side="left",padx=3)

    def _suggest(self, value):
        if self.is_busy or self.is_recording or self.entry.get().strip():
            return
        self.entry.insert(0,value)
        self.entry.focus_set()

    def _build_composer(self):
        composer = ctk.CTkFrame(self, fg_color=C_PANEL, corner_radius=0)
        composer.grid(row=2, column=0, sticky="ew")
        composer.grid_columnconfigure(0, weight=1)

        ctk.CTkFrame(composer, height=1, fg_color=C_LINE).grid(row=0, column=0, sticky="ew")

        hud = ctk.CTkFrame(composer, fg_color="transparent")
        hud.grid(row=1, column=0, sticky="ew", padx=20, pady=(10, 6))
        hud.grid_columnconfigure(0, weight=1)

        ctk.CTkButton(
            hud, text="Разобрать аудио", height=28, width=116,
            fg_color=C_PANEL_3, text_color=C_TEXT, command=self.choose_audio,
        ).grid(row=0, column=0, sticky="w")

        self.status_label = ctk.CTkLabel(
            hud, text="",
            font=ctk.CTkFont(family=UI, size=11), text_color=C_ACCENT, wraplength=235,
        )
        self.status_label.grid(row=0, column=2, sticky="e")

        # Ползунок голосовых ответов — как на сайте: ответ приходит голосовым, без автоплея.
        self.voice_switch = ctk.CTkSwitch(
            hud, text="Голосовые ответы",
            font=ctk.CTkFont(family=UI, size=11),
            text_color=C_MUTED, progress_color=C_ACCENT,
            button_color=C_FAINT, button_hover_color=C_ACCENT,
            fg_color=C_PANEL_3, width=42, command=self._on_voice_toggle
        )
        self.voice_switch.grid(row=0, column=1, sticky="e", padx=(0, 16))
        self.voice_switch.deselect()

        pill = ctk.CTkFrame(
            composer, fg_color=C_PANEL_2, corner_radius=24,
            border_width=1, border_color=C_BORDER
        )
        pill.grid(row=2, column=0, sticky="ew", padx=20)
        pill.grid_columnconfigure(0, weight=1)

        self.entry = ctk.CTkEntry(
            pill, placeholder_text="Напишите сообщение…", height=44,
            corner_radius=0, border_width=0, fg_color="transparent",
            text_color=C_TEXT, font=ctk.CTkFont(family=UI, size=14)
        )
        self.entry.grid(row=0, column=0, sticky="ew", padx=(18, 8), pady=4)
        self.entry.bind("<Return>", lambda e: self.on_send_text())

        self.mic_btn = ctk.CTkButton(
            pill, text="🎙", width=40, height=40, corner_radius=20,
            fg_color=C_PANEL_3, hover_color=C_ACCENT, text_color=C_TEXT,
            font=ctk.CTkFont(family=UI, size=15),
            command=self.toggle_recording
        )
        self.mic_btn.grid(row=0, column=1, padx=(0, 6))

        self.send_btn = ctk.CTkButton(
            pill, text="↑", width=40, height=40, corner_radius=12,
            fg_color=C_ACCENT, hover_color=C_ACCENT, text_color=("#ffffff", "#192035"),
            font=ctk.CTkFont(family=UI, size=16, weight="bold"),
            command=self.on_send_text
        )
        self.send_btn.grid(row=0, column=2, padx=(0, 6))

        authors = ctk.CTkFrame(composer, fg_color="transparent")
        authors.grid(row=3, column=0, pady=(8, 4))

        ctk.CTkButton(
            authors, text="Справка", width=78, height=20, corner_radius=6,
            fg_color="transparent", hover_color=C_PANEL_2, text_color=C_MUTED,
            font=ctk.CTkFont(family=MONO, size=9),
            command=lambda: webbrowser.open(SUPPORT_URL)
        ).pack(side="left")
        self.shared_button = ctk.CTkButton(
            authors, text="Общий диалог", width=110, height=24, fg_color=C_PANEL_3,
            text_color=C_TEXT, command=self.open_shared_chat,
        )
        self.shared_button.pack(side="left", padx=(8, 0))
        self.live = False
        self.live_button = ctk.CTkButton(authors, text="GyertAI Live", width=104, height=24,
                                         command=self.toggle_live)
        self.live_button.pack(side="left", padx=6)
        ctk.CTkButton(authors, text="Canvas", width=76, height=24,
                      command=lambda: self.open_canvas("")).pack(side="left")

        footer = ctk.CTkFrame(composer, fg_color="transparent")
        footer.grid(row=4, column=0, pady=(0, 8))
        font = ctk.CTkFont(family=UI, size=12)
        ctk.CTkLabel(footer, text=BRAND, text_color=C_TEXT, font=font, height=17).pack()
        links = ctk.CTkFrame(footer, fg_color="transparent")
        links.pack()
        for index, (path, title) in enumerate(PUBLIC_LINKS):
            if index:
                ctk.CTkLabel(links, text="·", text_color=C_MUTED, height=22).pack(side="left")
            ctk.CTkButton(
                links, text=title, width=0, height=22, fg_color="transparent",
                hover_color=C_PANEL_2, text_color=C_TEXT, font=font,
                command=lambda route=path: webbrowser.open(self.client.base.rstrip("/") + route),
            ).pack(side="left")
        ctk.CTkLabel(footer, text=copyright_line() + "\n" + FOUNDER,
                     text_color=C_MUTED, font=font, height=32).pack()

    def open_canvas(self, content):
        window = ctk.CTkToplevel(self)
        window.title("GyertAI Canvas")
        window.geometry("640x580")
        window.transient(self)
        editor = ctk.CTkTextbox(window, wrap="word", undo=True)
        editor.pack(fill="both", expand=True, padx=14, pady=14)
        editor.insert("1.0", content)
        tools = ctk.CTkFrame(window)
        tools.pack(fill="x", padx=14, pady=(0, 12))

        def save():
            name = filedialog.asksaveasfilename(parent=window, defaultextension=".txt",
                                                filetypes=[("Текст", "*.txt"), ("Markdown", "*.md")])
            if name:
                Path(name).write_text(editor.get("1.0", "end-1c"), encoding="utf-8")

        def revise():
            if self.is_busy or self.is_recording:
                return
            prompt = simpledialog.askstring("Canvas", "Что изменить в тексте?", parent=window)
            if prompt:
                self.entry.delete(0, "end")
                self.entry.insert(0, prompt + " Верни обновлённый документ целиком. " + editor.get("1.0", "end-1c"))
                self.on_send_text()
                window.destroy()

        ctk.CTkButton(tools, text="Изменить с ИИ", command=revise).pack(side="left")
        ctk.CTkButton(tools, text="Сохранить как…", command=save).pack(side="right")

    def toggle_live(self):
        if not self.live and (self.is_busy or self.is_recording):
            return
        self.live = not self.live
        self.live_button.configure(text="Завершить Live" if self.live else "GyertAI Live")
        self._stop_voice()
        if self.live:
            self.toggle_recording()
        elif self.is_recording:
            self.audio_frames.clear()
            self.is_recording = False


    def _load_logo(self):
        """Готовит логотип для окна и шапки. Файла нет — возвращает None."""
        if not os.path.exists(LOGO_FILE):
            return None
        try:
            # Значок окна и панели задач: держим ссылку, иначе Tk потеряет картинку.
            self._win_icon = tk.PhotoImage(file=LOGO_FILE)
            self.iconphoto(True, self._win_icon)
            # Высота фиксированная, ширина по пропорции логотипа — так он не сплющится.
            image = Image.open(LOGO_FILE)
            width = max(1, round(image.width * 40 / image.height))
            return ctk.CTkImage(image, size=(width, 40))
        except Exception as e:
            print("Логотип не загрузился:", e)
            return None

    # ---------- Сообщения в ленте ----------

    def _add_bubble(self, text: str, kind: str, image=None):
        """Добавляет строку диалога: пузырь AI слева, пузырь пользователя справа."""
        row = ctk.CTkFrame(self.chat_area, fg_color="transparent")
        row.grid(row=self._row_index, column=0, sticky="ew", pady=(0, 12))
        self._row_index += 1

        is_user = kind == "user"
        avatar = ctk.CTkLabel(
            row, text="ВЫ" if is_user else "AI", width=34, height=34, corner_radius=17,
            fg_color=C_USER if not is_user else C_PANEL_2,
            text_color="#04121a" if not is_user else C_MUTED,
            font=ctk.CTkFont(family=MONO, size=10, weight="bold")
        )

        bubble = ctk.CTkLabel(
            row, text=text, wraplength=440, justify="left", anchor="w",
            corner_radius=14, padx=15, pady=11,
            fg_color=C_USER if is_user else C_PANEL_2,
            text_color=C_USER_TEXT if is_user else C_AI,
            border_width=1, border_color=C_USER if is_user else C_BORDER,
            font=ctk.CTkFont(family=UI, size=14)
        )

        side = "right" if is_user else "left"
        avatar.pack(side=side)
        bubble.pack(side=side, padx=(8, 0) if is_user else (0, 8))
        if not is_user:
            ctk.CTkButton(row, text="Скопировать", width=90, height=28,
                          fg_color=C_PANEL_3, text_color=C_TEXT,
                          command=lambda: self._copy_answer(bubble.cget("text"))).pack(side="left", padx=4)
            ctk.CTkButton(row, text="Canvas", width=60, height=28,
                          command=lambda: self.open_canvas(bubble.cget("text"))).pack(side="left")
        if image is not None:
            shot = ctk.CTkImage(light_image=image, dark_image=image, size=image.size)
            picture = ctk.CTkLabel(self.chat_area, image=shot, text="")
            picture.image = shot
            picture.grid(row=self._row_index, column=0, sticky="w")
            self._row_index += 1

        self._scroll_bottom()
        return bubble

    def _add_voice_bubble(self, audio_path: str, text: str):
        """Голосовой ответ: пузырь с кнопкой ▶ и расшифровкой — как голосовое в Telegram.

        Ничего не проигрывается само: файл ждёт нажатия, поэтому удаляем его после
        воспроизведения, а не сразу.
        """
        row = ctk.CTkFrame(self.chat_area, fg_color="transparent")
        row.grid(row=self._row_index, column=0, sticky="ew", pady=(0, 12))
        self._row_index += 1

        avatar = ctk.CTkLabel(
            row, text="AI", width=34, height=34, corner_radius=17,
            fg_color=C_PANEL_2, text_color=C_MUTED,
            font=ctk.CTkFont(family=MONO, size=10, weight="bold")
        )

        bubble = ctk.CTkFrame(
            row, fg_color=C_PANEL_2, corner_radius=14,
            border_width=1, border_color=C_BORDER
        )

        top = ctk.CTkFrame(bubble, fg_color="transparent")
        top.pack(fill="x", padx=12, pady=(10, 6))

        play_btn = ctk.CTkButton(
            top, text="▶", width=34, height=34, corner_radius=17,
            fg_color=C_ACCENT, hover_color="#0e9bb5", text_color="#04121a",
            font=ctk.CTkFont(family=UI, size=12, weight="bold")
        )
        play_btn.configure(command=lambda: self._play_voice(audio_path, play_btn))
        play_btn.pack(side="left")

        ctk.CTkLabel(
            top, text="▁▃▅▇▅▃▁▃▅▇▅▃▁▃▅▇▅▃▁▃▅",
            font=ctk.CTkFont(family=MONO, size=13), text_color=C_ACCENT
        ).pack(side="left", padx=10)

        ctk.CTkLabel(
            bubble, text=text, wraplength=420, justify="left", anchor="w",
            text_color=C_AI, font=ctk.CTkFont(family=UI, size=13)
        ).pack(fill="x", padx=14, pady=(0, 11))

        avatar.pack(side="left")
        bubble.pack(side="left", padx=(0, 8))

        self._scroll_bottom()

        if self.live:
            self._play_voice(audio_path, play_btn)

    def _play_voice(self, audio_path: str, button):
        """Only one reply plays at a time; saved audio remains replayable."""
        if not os.path.exists(audio_path):
            return
        try:
            if not pygame.mixer.get_init():
                pygame.mixer.init()
            music = pygame.mixer.music
            previous = getattr(self, "_playing_button", None)
            if previous is button:
                self._stop_voice()
                return
            self._stop_voice()
            music.load(audio_path)
            music.play()
            self._playing_button = button
            button.configure(text="■")
            self.set_status("speaking")
            self.after(125, lambda: self._check_voice(button))
            if self.live:
                threading.Thread(target=self._listen_over_reply, args=(button,), daemon=True).start()
        except pygame.error:
            self.set_status("idle", "Устройство воспроизведения недоступно.")

    def _listen_over_reply(self, button):
        # Keep a short pre-roll so a spoken interruption includes the first word.
        from collections import deque
        frames = deque(maxlen=10)
        loud = 0
        try:
            with sd.InputStream(samplerate=self.sample_rate, channels=1, dtype="float32") as mic:
                while self.live and self._playing_button is button:
                    data, _ = mic.read(self.sample_rate // 25)
                    frames.append(data.copy())
                    loud = loud + 1 if np.sqrt(np.mean(data ** 2)) > .085 else 0
                    if loud >= 5:
                        break
                else:
                    return
            self._ui(self._interrupt, button, list(frames))
        except sd.PortAudioError:
            return

    def _interrupt(self, button, frames):
        if self.live and self._playing_button is button and not self.is_recording and not self.is_busy:
            self.toggle_recording(frames)

    def _stop_voice(self):
        previous = getattr(self, "_playing_button", None)
        if previous is not None:
            pygame.mixer.music.stop()
            pygame.mixer.music.unload()
            if previous.winfo_exists():
                previous.configure(text="▶")
            self._playing_button = None
            self.set_status("idle")

    def _check_voice(self, button):
        if getattr(self, "_playing_button", None) is not button:
            return
        if getattr(self, "_playing_button", None) is button:
            if pygame.mixer.music.get_busy():
                self.after(125, lambda: self._check_voice(button))
            else:
                self._stop_voice()
                if self.live and not self.is_recording:
                    self.after(200, self._resume_live)

    def _resume_live(self):
        if self.live and not self.is_recording and not self.is_busy:
            self.toggle_recording()

    def _on_voice_toggle(self):
        self.voice_replies = bool(self.voice_switch.get())

    def _scroll_bottom(self):
        self.chat_area.update_idletasks()
        self.chat_area._parent_canvas.yview_moveto(1.0)

    # ---------- Логика чата ----------

    def set_status(self, state: str, text: str = None):
        """Обновляет HUD-строку под лентой: состояние ядра и подпись к нему."""
        defaults = {
            "idle": "🎙 ГОЛОСОВОЙ РЕЖИМ",
            "listening": "🎙 СЛУШАЮ ВАС",
            "thinking": "⏳ GYERTAI ДУМАЕТ...",
            "speaking": "🔊 GYERTAI ГОВОРИТ...",
        }
        self.status_label.configure(
            text=text or defaults.get(state, defaults["idle"]),
            text_color=STATUS_COLORS.get(state, C_ACCENT),
        )

    def on_clear(self):
        if self.is_busy or self.is_recording:
            return
        self.client.shared = False
        self.shared_button.configure(text="Общий диалог")
        self.session_id = uuid.uuid4().hex
        self._save_settings()
        self._stop_voice()
        for child in self.chat_area.winfo_children():
            child.destroy()
        self._row_index = 0
        self._add_bubble("Память диалога очищена. Готов к новой теме!", "ai")
        self.set_status("idle")

    def _save_settings(self):
        try:
            DATA_DIR.mkdir(parents=True, exist_ok=True)
            SETTINGS_FILE.write_text(json.dumps({
                "session_id": self.session_id, "theme": self.theme, "style": self.style,
            }, ensure_ascii=False), encoding="utf-8")
        except OSError:
            pass

    def _toggle_theme(self):
        self.theme = "light" if self.theme == "dark" else "dark"
        ctk.set_appearance_mode(self.theme)
        self._save_settings()

    def _styles(self):
        menu = ctk.CTkToplevel(self)
        menu.title("Стиль общения")
        menu.geometry("280x290")
        menu.transient(self)
        menu.grab_set()
        for style in STYLES:
            def select(name=style):
                self._change_style(name)
                menu.destroy()
            ctk.CTkButton(menu, text=("✓  " if self.style == style else "     ") + style,
                anchor="w", height=40, corner_radius=12, command=select, text_color=C_TEXT,
                fg_color=C_PANEL_3 if self.style == style else "transparent", hover_color=C_PANEL_2
            ).pack(fill="x", padx=14, pady=7)

    def _change_style(self, value):
        self.style_button.configure(text=value + "  ⌄")
        self.style = value
        self._save_settings()

    def _copy_answer(self, text):
        self.clipboard_clear()
        self.clipboard_append(text)
        self.set_status("idle", "Ответ скопирован")

    def choose_audio(self):
        if self.is_busy or self.is_recording:
            return
        filename = filedialog.askopenfilename(filetypes=[
            ("Аудио", "*.wav *.mp3 *.m4a *.ogg *.flac *.webm *.mp4"), ("Все файлы", "*.*"),
        ])
        if filename:
            self.is_busy = True
            self.set_status("thinking", "Расшифровываю и разбираю аудио…")
            threading.Thread(target=self.process_voice_pipeline, args=(filename, "analyze"), daemon=True).start()

    def open_analysis_history(self):
        self._open_account_view(self._load_analyses)

    def open_shared_chat(self):
        self._open_account_view(self._load_chats)

    def _open_account_view(self, operation):
        if self.is_busy or self.is_recording:
            return
        login = password = None
        if not self.client.token:
            login = simpledialog.askstring("GyertAI", "Логин аккаунта GyertAI", parent=self)
            if not login:
                return
            password = simpledialog.askstring("GyertAI", "Пароль", show="*", parent=self)
            if not password:
                return
        self._analysis_worker(operation, login, password)

    def _load_chats(self, login, password):
        if login:
            self.client.login(login, password)
        self._ui(self._show_chats, self.client.chats()["items"])

    def _show_chats(self, items):
        window = ctk.CTkToplevel(self)
        window.title("Чаты · GyertAI")
        window.geometry("400x490")
        window.transient(self)
        window.grab_set()
        listing = ctk.CTkScrollableFrame(window)
        listing.pack(fill="both", expand=True, padx=14, pady=14)

        def select(chat):
            window.destroy()
            self._analysis_worker(self._load_shared_chat, chat)

        ctk.CTkButton(listing, text="＋ Новый чат", command=lambda: select(None)).pack(fill="x", pady=5)
        for item in items:
            title = ("★ " if item["pinned"] else "") + item["title"]
            ctk.CTkButton(listing, text=title[:40], anchor="w",
                          command=lambda key=item["chat"]: select(key)).pack(fill="x", pady=4)

    def _load_shared_chat(self, chat):
        previous = self.client.chat_id
        self.client.chat_id = self.client.chats("create")["chat"] if chat is None else chat
        try:
            turns = self.client.shared_history()
        except Exception:
            self.client.chat_id = previous
            raise
        self._ui(self._show_shared_chat, turns)

    def _show_shared_chat(self, turns):
        self.client.shared = True
        self.shared_button.configure(text="Общий диалог ✓")
        self._stop_voice()
        for child in self.chat_area.winfo_children():
            child.destroy()
        self._row_index = 0
        if not turns:
            self._add_bubble("Общий диалог пока пуст. Напиши или запиши сообщение, чтобы продолжить его на другом устройстве.", "ai")
        for turn in turns:
            self._add_bubble(turn["user_text"], "user")
            if turn.get("media_id"):
                ctk.CTkButton(
                    self.chat_area, text="Открыть " + turn["media_name"][:40],
                    command=lambda item=turn: self._analysis_worker(self._open_shared_attachment, item),
                ).grid(row=self._row_index, column=0, sticky="e", pady=(0, 7))
                self._row_index += 1
            self._add_bubble(turn["reply"], "ai")

    def _open_shared_attachment(self, turn):
        raw = self.client.shared_attachment(turn["media_id"])
        kind = turn["media_type"]
        if kind == "text/plain":
            self._ui(self._add_bubble, raw.decode("utf-8", errors="replace"), "user")
        elif kind == "image/jpeg":
            with Image.open(io.BytesIO(raw)) as opened:
                opened.thumbnail((420, 400))
                picture = opened.copy()
            self._ui(self._add_bubble, turn["media_name"], "user", picture)
        else:
            extension = Path(turn["media_name"]).suffix.lower()
            if extension not in {".wav", ".webm", ".ogg", ".mp3", ".m4a", ".flac", ".mp4", ".mpeg", ".mpga"}:
                raise RuntimeError("Формат аудио недоступен.")
            directory = DATA_DIR / "temp_audio"
            directory.mkdir(parents=True, exist_ok=True)
            output = directory / (uuid.uuid4().hex + extension)
            output.write_bytes(raw)
            os.startfile(output)

    def _analysis_worker(self, operation, *args):
        if self.is_busy or self.is_recording:
            return
        self.is_busy = True
        self.set_status("thinking")

        def run():
            try:
                operation(*args)
            except Exception as error:
                self._ui(self._add_bubble, str(error), "ai")
            finally:
                self._ui(self.set_status, "idle")
                self._ui(self._finish_voice)
        threading.Thread(target=run, daemon=True).start()

    def _load_analyses(self, login, password):
        if login:
            self.client.login(login, password)
        items = self.client.analyses("list")["items"]
        if not items:
            self._ui(self._add_bubble, "Сохранённых разборов пока нет.", "ai")
        for item in reversed(items):
            self._ui(self._add_analysis, item["transcript"], item["summary"], item["id"])

    def _add_analysis(self, transcript, summary, key=None):
        self._add_bubble(summary, "ai")
        toolbar = ctk.CTkFrame(self.chat_area, fg_color="transparent")
        toolbar.grid(row=self._row_index, column=0, sticky="w", pady=(0, 10))
        self._row_index += 1
        for action, title in (("plan", "План"), ("message", "Черновик"), ("tasks", "Чек-лист")):
            ctk.CTkButton(toolbar, text=title, width=76, command=lambda selected=action:
                          self._analysis_worker(self._continue_analysis, selected, transcript, key)).pack(side="left", padx=3)
        ctk.CTkButton(toolbar, text="Расшифровка", width=100,
                      command=lambda: self._add_bubble(transcript, "user")).pack(side="left", padx=3)

    def _continue_analysis(self, action, transcript, key):
        result = self.client.analyses("continue", action=action, id=key or "",
                                      transcript="" if key else transcript, session_id=self.session_id)
        self._ui(self._add_bubble, result["reply"], "ai")

    def on_send_text(self):
        if self.is_busy or self.is_recording:
            return
        text = self.entry.get().strip()
        if not text:
            return
        self.entry.delete(0, "end")
        self._add_bubble(text, "user")

        # Локальные команды: /help и /draw (как в Telegram-боте и на сайте)
        lowered = text.lower()
        if lowered in ("/help", "help", "помощь"):
            self._add_bubble(HELP_TEXT, "ai")
            return
        self.is_busy = True
        threading.Thread(target=self.process_ai_pipeline, args=(text,), daemon=True).start()

    # ---------- Голосовой ввод ----------

    def toggle_recording(self, initial=None):
        if self.is_busy:
            return
        if not self.is_recording:
            self._stop_voice()
            self.is_recording = True
            self.audio_frames = initial or []
            self.mic_btn.configure(fg_color=C_PANEL_2, text_color=C_TEXT)
            self.set_status("listening", "🎙 СЛУШАЮ… НАЖМИТЕ 🎙 ЕЩЁ РАЗ")
            threading.Thread(target=self.record_audio_loop, daemon=True).start()
        else:
            self.is_recording = False
            self.is_busy = True
            self.mic_btn.configure(fg_color=C_PANEL_3, text_color=C_TEXT)
            self.set_status("thinking", "⏳ ОБРАБАТЫВАЮ РЕЧЬ…")

    def record_audio_loop(self):
        started = time.monotonic()
        last_voice = started if self.audio_frames else None
        def callback(indata, frames, timing, status):
            nonlocal last_voice
            if self.live and np.sqrt(np.mean(indata ** 2)) > 0.02:
                last_voice = time.monotonic()
            if self.is_recording:
                self.audio_frames.append(indata.copy())

        try:
            with sd.InputStream(samplerate=self.sample_rate, channels=1, callback=callback):
                while self.is_recording:
                    sd.sleep(50)
                    now = time.monotonic()
                    if self.live and self.is_recording:
                        if last_voice and (now - last_voice > 1.15 or now - started > 60):
                            self._ui(self.toggle_recording)
                            while self.is_recording:
                                sd.sleep(20)
                            break
                        if not last_voice and now - started > 20:
                            self.audio_frames.clear()
                            self._ui(self.toggle_live)
                            while self.is_recording:
                                sd.sleep(20)
                            break
        except sd.PortAudioError:
            self._ui(self.set_status, "idle", "Микрофон недоступен. Проверьте устройство и разрешения.")
            self._ui(self._finish_voice)
            return

        if self.audio_frames:
            audio_data = np.concatenate(self.audio_frames, axis=0)
            os.makedirs("temp_audio", exist_ok=True)
            temp_wav = os.path.join("temp_audio", f"mic_{uuid.uuid4()}.wav")
            sf.write(temp_wav, audio_data, self.sample_rate)
            self.process_voice_pipeline(temp_wav, remove_recording=True)
        else:
            self._ui(self.set_status, "idle")
            self._ui(self._finish_voice)

    def process_voice_pipeline(self, wav_path: str, mode="chat", remove_recording=False):
        try:
            result = self.client.voice(wav_path, self.session_id, STYLES[self.style], mode)
            if result.get("user_text"):
                self._ui(self._add_bubble, result["user_text"], "user")
            if mode == "analyze":
                self._ui(self._add_analysis, result["user_text"], result["reply"], result.get("analysis_id"))
            else:
                self._show_result(result)
        except Exception as e:
            self._ui(self._add_bubble, f"Не удалось обработать аудио: {e}", "ai")
        finally:
            if remove_recording and os.path.exists(wav_path):
                os.remove(wav_path)
            self._ui(self.set_status, "idle")
            self._ui(self._finish_voice)

    # ---------- Основной конвейер ----------

    def process_ai_pipeline(self, user_text: str):
        self._ui(self.set_status, "thinking")
        try:
            view = []
            def append(piece):
                if not view:
                    view.append(self._add_bubble("", "ai"))
                label = view[0]
                label.configure(text=label.cget("text") + piece)
                self._scroll_bottom()

            result = self.client.chat(user_text, self.session_id, STYLES[self.style], self.voice_replies,
                                      on_delta=lambda piece: self._ui(append, piece))
            self._ui(self._finish_stream, view, result)
            self._show_result(result, streamed=True)
        except Exception as e:
            self._ui(self._add_bubble, f"Ошибка ядра: {e}", "ai")
        finally:
            self._ui(self.set_status, "idle")
            self._ui(self._finish_voice)

    def _finish_stream(self, view, result):
        if view:
            view[0].configure(text=result["reply"])
        elif not result.get("image"):
            self._add_bubble(result["reply"], "ai")

    def _show_result(self, result, streamed=False):
        picture = None
        source = result.get("image", "")
        if source:
            try:
                if source.startswith("data:image/"):
                    raw = base64.b64decode(source.split(",", 1)[1], validate=True)
                else:
                    response = self.client.http.get(source, timeout=30)
                    response.raise_for_status()
                    raw = response.content
                with Image.open(io.BytesIO(raw)) as opened:
                    opened.thumbnail((420, 400))
                    picture = opened.copy()
            except Exception:
                self._ui(self.set_status, "idle", "Картинку загрузить не удалось.")
        if not streamed or source:
            self._ui(self._add_bubble, result.get("reply", ""), "ai", picture)
        if result.get("audio_id") or result.get("audio_url"):
            directory = DATA_DIR / "temp_audio"
            directory.mkdir(parents=True, exist_ok=True)
            output = directory / f"{uuid.uuid4().hex}.mp3"
            if self.client.audio(result, output):
                self._ui(self._add_voice_bubble, str(output), "")

    def _finish_voice(self):
        self.is_busy = False
        self.is_recording = False
        self.mic_btn.configure(fg_color=C_PANEL_3, text_color=C_TEXT)

    # ---------- Мост с рабочими потоками ----------

    def _ui(self, func, *args):
        """Ставит обновление интерфейса в очередь: tkinter работает только в главном потоке."""
        self._ui_queue.put((func, args))

    def _drain_ui_queue(self):
        try:
            while True:
                func, args = self._ui_queue.get_nowait()
                func(*args)
        except queue.Empty:
            pass
        self.after(60, self._drain_ui_queue)


if __name__ == "__main__":
    app = GyertDesktopApp()
    if "--smoke-test" in sys.argv:
        app.update()
        app._toggle_theme()
        app._change_style("Коротко")
        app._add_bubble("Проверка Windows-клиента", "ai")
        app._copy_answer("GyertAI")
        assert app.clipboard_get() == "GyertAI"
        app.update()
        app.destroy()
    else:
        app.mainloop()
