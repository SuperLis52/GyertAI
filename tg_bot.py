import os
import re
import uuid
import asyncio
import html
from io import BytesIO
from dotenv import load_dotenv
from aiogram import Bot, Dispatcher, types, F
from aiogram.filters import Command, CommandStart
from aiogram.utils.keyboard import InlineKeyboardBuilder
from aiohttp import web
from ai_core import (
    ask_gyert,
    generate_image,
    speech_to_text,
    text_to_speech,
    clear_history,
    CONFERENCE_SPEECH,
    is_conference_command,
    analyze_transcript,
    logo_path,
)
import accounts
import voice_library
from image_study import MAX_IMAGE_BYTES, analyze_image, prepare_image

load_dotenv(encoding="utf-8-sig")
BOT_TOKEN = os.environ.get("BOT_TOKEN")

bot = Bot(token=BOT_TOKEN)
dp = Dispatcher()

# Диалог создания аккаунта: chat_id -> {"step": "login"|"password"|"code"|"promo", ...}
AWAITING = {}

# Бот подтверждений: только он присылает коды для входа в аккаунт.
VERIFY_BOT_URL = "https://t.me/gyert_verification_bot"

# Контакт поддержки GyertAI: показывается по команде /help.
SUPPORT_URL = "https://t.me/skyp_t0n"
SUPPORT_HANDLE = "@skyp_t0n"

# Мини-приложение внутри бота: та же страница, что и на сайте, но открывается
# прямо в Telegram — со своей шапкой, чатом, аккаунтом и подпиской.
MINI_APP_URL = f"{accounts.PUBLIC_BASE_URL}/app" if accounts.PUBLIC_BASE_URL else ""
MINI_APP_TITLE = "🚀 Открыть GyertAI"

def add_app_button(builder: InlineKeyboardBuilder):
    """Добавляет кнопку запуска мини-приложения, если адрес сайта настроен."""
    if MINI_APP_URL:
        builder.button(text=MINI_APP_TITLE, web_app=types.WebAppInfo(url=MINI_APP_URL))
    return builder

def get_main_keyboard():
    builder = InlineKeyboardBuilder()
    builder.button(text="🧹 Очистить память", callback_data="clear_mem")
    add_app_button(builder)
    builder.adjust(1)
    return builder.as_markup()

def _chat_id(event):
    chat = getattr(event, "chat", None)
    if chat is None:
        chat = getattr(getattr(event, "message", None), "chat", None)
    return getattr(chat, "id", None)

def remember_user(event):
    """Запоминает связку юзернейм -> чат: по ней сайт отправляет код подтверждения."""
    username = getattr(event.from_user, "username", None)
    chat_id = _chat_id(event)
    if username and chat_id is not None:
        accounts.link_telegram(username, chat_id)
    return username

def user_identity(message: types.Message):
    """Ключ для дневного лимита: аккаунт, если он создан, иначе сам чат."""
    username = remember_user(message)
    return accounts.resolve_identity(username, f"tg{_chat_id(message)}")

async def check_limit(message: types.Message) -> bool:
    """Списывает запрос и, если бесплатный лимит кончился, просит оформить подписку."""
    allowed, left = accounts.consume_request(user_identity(message))
    if allowed:
        return True
    await message.answer(
        f"⛔ Бесплатный лимит — {accounts.FREE_DAILY_LIMIT} запросов в день — исчерпан.\n\n"
        "Оформите подписку по команде /account:\n"
        "• неделя — 1.5 GRAM или 100 звёзд Telegram\n"
        "• месяц — 4 GRAM или 250 звёзд Telegram\n\n"
        "Или активируйте промокод там же.",
        parse_mode="HTML",
        reply_markup=get_main_keyboard(),
    )
    return False

@dp.message(CommandStart())
async def cmd_start(message: types.Message):
    remember_user(message)
    text = (
        "👋 Приветствую! Я <b>GyertAI</b> — интеллектуальное ядро экосистемы Gyert "
        "и умной станции <b>GyertStation</b>.\n\n"
        "Пиши мне любые задачи или отправляй голосовые сообщения — я отвечу голосом "
        "в стиле Джарвиса!\n\n"
        f"Без подписки доступно {accounts.FREE_DAILY_LIMIT} запросов в день. "
        "Создать аккаунт, активировать промокод или оформить подписку — по команде "
        "/account. Все команды и контакт поддержки — в /help.\n\n"
        "🚀 Полный интерфейс — в приложении внутри бота: кнопка ниже или /app."
    )
    logo = logo_path()
    if os.path.exists(logo):
        # Логотип приходит вместе с приветствием: тот же файл, что на сайте и в десктопе.
        try:
            await message.answer_photo(
                types.FSInputFile(logo),
                caption=text,
                parse_mode="HTML",
                reply_markup=get_main_keyboard(),
            )
            return
        except Exception as e:
            print("Не удалось отправить логотип:", e)
    await message.answer(text, parse_mode="HTML", reply_markup=get_main_keyboard())

@dp.message(Command("help"))
async def cmd_help(message: types.Message):
    remember_user(message)
    builder = InlineKeyboardBuilder()
    add_app_button(builder)
    builder.button(text=f"🆘 Поддержка: {SUPPORT_HANDLE}", url=SUPPORT_URL)
    builder.button(text="👤 Аккаунт и подписка", callback_data="help_account")
    builder.adjust(1)
    await message.answer(
        "🧭 <b>GyertAI — команды и поддержка</b>\n\n"
        "/start — приветствие и знакомство\n"
        "/app — приложение GyertAI прямо внутри Telegram\n"
        "/draw <i>описание</i> — нарисовать картинку, например "
        "<code>/draw кот в космическом шлеме</code>\n"
        "/tts <i>текст</i> — озвучить текст голосом Джарвиса\n"
        "/account — аккаунт, подписка, промокоды\n"
        "/help — эта справка\n\n"
        "Можно писать обычным текстом или отправлять голосовые — я отвечу голосом.\n\n"
        f"💬 <b>Поддержка:</b> <a href=\"{SUPPORT_URL}\">{SUPPORT_HANDLE}</a>\n"
        "Пишите туда, если не приходит код подтверждения, не активируется подписка "
        "или возникла любая ошибка.",
        parse_mode="HTML",
        disable_web_page_preview=True,
        reply_markup=builder.as_markup(),
    )

@dp.message(Command("app"))
async def cmd_app(message: types.Message):
    remember_user(message)
    if not MINI_APP_URL:
        await message.answer("Приложение пока недоступно: не настроен адрес сайта.")
        return
    builder = InlineKeyboardBuilder()
    add_app_button(builder)
    builder.adjust(1)
    await message.answer(
        "🚀 <b>GyertAI в Telegram</b>\n\n"
        "Откройте приложение — это тот же ассистент, но с полным интерфейсом прямо "
        "внутри Telegram: чат, голос, рисование картинок, аккаунт и подписка.",
        parse_mode="HTML",
        reply_markup=builder.as_markup(),
    )

@dp.callback_query(F.data == "help_account")
async def cb_help_account(callback: types.CallbackQuery):
    await callback.answer()
    await show_account(callback)

@dp.callback_query(F.data == "clear_mem")
async def cb_clear(callback: types.CallbackQuery):
    clear_history(f"tg_{callback.message.chat.id}")
    await callback.answer("Память диалога очищена!")
    await callback.message.answer("🧹 Память сброшена. Готов к новым задачам!")

# --- Раздел «Аккаунт» ---------------------------------------------------------

def account_keyboard(state):
    builder = InlineKeyboardBuilder()
    if state and state["login"]:
        builder.button(text="💳 Неделя — 1.5 GRAM", callback_data="acc_buy_week")
        builder.button(text="💳 Месяц — 4 GRAM", callback_data="acc_buy_month")
        builder.button(
            text=f"⭐ Неделя — {accounts.STARS_PLANS['week']} звёзд", callback_data="acc_stars_week"
        )
        builder.button(
            text=f"⭐ Месяц — {accounts.STARS_PLANS['month']} звёзд", callback_data="acc_stars_month"
        )
        builder.button(text="🔑 Ввести промокод", callback_data="acc_promo")
    else:
        builder.button(text="✨ Создать аккаунт", callback_data="acc_create")
    builder.adjust(1)
    return builder.as_markup()

def account_text(state, username):
    if not state or not state["login"]:
        return (
            "👤 <b>Аккаунт GyertAI</b>\n\n"
            "Аккаунт создаётся по вашему юзернейму в Telegram: придумываете логин и "
            "пароль, подтверждаете кодом из бота подтверждений — и входите с этими "
            "данными на сайте.\n\n"
            f"Без подписки доступно {accounts.FREE_DAILY_LIMIT} запросов в день."
        )
    if state["subscribed"]:
        status = f"активна до {state['until']}"
    else:
        status = "не оформлена"
    promo = state["promo_used"] or "—"
    return (
        "👤 <b>Аккаунт GyertAI</b>\n\n"
        f"Telegram: @{username or '—'}\n"
        f"Логин: <b>{html.escape(state['login'])}</b>\n"
        f"Подписка: {status}\n"
        f"Промокод: {promo}\n\n"
        f"Бесплатный лимит: {accounts.FREE_DAILY_LIMIT} запросов в день."
    )

async def show_account(event):
    """Показывает карточку аккаунта. event — Message или CallbackQuery."""
    username = accounts.normalize_username(getattr(event.from_user, "username", "") or "")
    state = accounts.account_state(username) if username else None
    text = account_text(state, username)
    markup = account_keyboard(state)
    if isinstance(event, types.CallbackQuery):
        await event.message.answer(text, parse_mode="HTML", reply_markup=markup)
    else:
        await event.answer(text, parse_mode="HTML", reply_markup=markup)

def code_keyboard():
    """Кнопки на время ожидания кода: переход в бот подтверждений и повтор отправки."""
    builder = InlineKeyboardBuilder()
    builder.button(text="🔐 Открыть бот подтверждений", url=VERIFY_BOT_URL)
    builder.button(text="↻ Отправить код ещё раз", callback_data="acc_resend")
    builder.adjust(1)
    return builder.as_markup()

async def send_code(message: types.Message, username: str):
    """Просит accounts отправить код и объясняет, где его взять."""
    ok, result = await asyncio.to_thread(accounts.send_login_code, username)
    if ok:
        text = (
            "🔐 Код подтверждения отправлен в бот подтверждений.\n\n"
            "Откройте его по кнопке ниже и пришлите сюда 6 цифр из сообщения. "
            "Код действует 10 минут."
        )
    else:
        text = (
            f"⚠️ {result}\n\n"
            "Откройте бот подтверждений по кнопке ниже, отправьте ему любое сообщение "
            "и нажмите «Отправить код ещё раз»."
        )
    await message.answer(text, reply_markup=code_keyboard())

@dp.message(Command("account"))
async def cmd_account(message: types.Message):
    remember_user(message)
    await show_account(message)

@dp.callback_query(F.data == "acc_create")
async def cb_account_create(callback: types.CallbackQuery):
    username = remember_user(callback)
    await callback.answer()
    if not username:
        await callback.message.answer(
            "Сначала задайте юзернейм в настройках Telegram — он нужен для входа на сайте."
        )
        return
    AWAITING[_chat_id(callback)] = {"step": "login", "login": None, "password": None}
    await callback.message.answer(
        "Придумайте логин для входа на сайте: 3–32 символа, латиница, цифры "
        "и подчёркивание.\n\nДля отмены напишите «отмена»."
    )

@dp.callback_query(F.data == "acc_resend")
async def cb_account_resend(callback: types.CallbackQuery):
    username = accounts.normalize_username(remember_user(callback) or "")
    await callback.answer()
    if not username:
        await callback.message.answer(
            "Сначала задайте юзернейм в настройках Telegram — он нужен для входа на сайте."
        )
        return
    state = AWAITING.get(_chat_id(callback))
    if not state or state["step"] != "code":
        await callback.message.answer("Начните заново: /account → «Создать аккаунт».")
        return
    await send_code(callback.message, username)

@dp.callback_query(F.data == "acc_promo")
async def cb_account_promo(callback: types.CallbackQuery):
    remember_user(callback)
    await callback.answer()
    AWAITING[_chat_id(callback)] = {"step": "promo"}
    await callback.message.answer("Введите промокод. Для отмены напишите «отмена».")

@dp.callback_query(F.data.in_({"acc_buy_week", "acc_buy_month"}))
async def cb_account_buy(callback: types.CallbackQuery):
    username = accounts.normalize_username(remember_user(callback) or "")
    await callback.answer()
    plan = "week" if callback.data == "acc_buy_week" else "month"
    days, price = accounts.PLANS[plan]
    ok, result = await asyncio.to_thread(accounts.create_invoice, username, plan)
    if not ok:
        await callback.message.answer(f"⚠️ {result}")
        return
    builder = InlineKeyboardBuilder()
    builder.button(text=f"Оплатить {price} GRAM", url=result)
    await callback.message.answer(
        f"💳 Счёт на <b>{price} GRAM</b> — подписка на {days} дней создан.\n"
        "Оплатите по кнопке ниже, подписка включится автоматически.",
        parse_mode="HTML",
        reply_markup=builder.as_markup(),
    )

@dp.callback_query(F.data.in_({"acc_stars_week", "acc_stars_month"}))
async def cb_account_buy_stars(callback: types.CallbackQuery):
    username = accounts.normalize_username(remember_user(callback) or "")
    await callback.answer()
    plan = "week" if callback.data == "acc_stars_week" else "month"
    stars = accounts.STARS_PLANS[plan]
    ok, result = await asyncio.to_thread(accounts.create_stars_invoice_link, plan, username)
    if not ok:
        await callback.message.answer(f"⚠️ {result}")
        return
    builder = InlineKeyboardBuilder()
    builder.button(text=f"⭐ Оплатить {stars} звёзд", url=result)
    await callback.message.answer(
        f"⭐ Счёт на <b>{stars} звёзд Telegram</b> — подписка на "
        f"{accounts.PLANS[plan][0]} дней.\n"
        "Оплатите по кнопке ниже, подписка включится автоматически.",
        parse_mode="HTML",
        reply_markup=builder.as_markup(),
    )

# Telegram присылает этот запрос перед оплатой — надо подтвердить в течение 10 секунд.
@dp.pre_checkout_query()
async def on_pre_checkout(query: types.PreCheckoutQuery):
    await query.answer(ok=True)

@dp.message(F.successful_payment)
async def on_stars_paid(message: types.Message):
    payment = message.successful_payment
    ok, result = await asyncio.to_thread(accounts.apply_stars_payment, payment.invoice_payload)
    if not ok:
        await message.answer(f"⚠️ Оплата прошла, но подписку не удалось начислить: {result}")
        return
    await message.answer(
        f"⭐ Спасибо за оплату! Подписка GyertAI активирована: {result}.",
        reply_markup=get_main_keyboard(),
    )

def in_account_dialog(message: types.Message) -> bool:
    return _chat_id(message) in AWAITING

@dp.message(F.text, in_account_dialog)
async def handle_account_input(message: types.Message):
    state = AWAITING[_chat_id(message)]
    text = (message.text or "").strip()

    if text.lower() in {"отмена", "cancel", "/cancel"}:
        AWAITING.pop(_chat_id(message), None)
        await message.answer("Хорошо, отменил.")
        return

    if state["step"] == "promo":
        username = remember_user(message)
        ok, result = accounts.redeem_promo(username or "", text)
        AWAITING.pop(_chat_id(message), None)
        await message.answer(result, reply_markup=get_main_keyboard())
        return

    if state["step"] == "login":
        if not re.match(r"^[A-Za-z0-9_]{3,32}$", text):
            await message.answer("Логин: 3–32 символа, только латиница, цифры и подчёркивание.")
            return
        if accounts.login_taken(text):
            await message.answer("Такой логин уже занят, придумайте другой.")
            return
        state["login"] = text
        state["step"] = "password"
        await message.answer("Теперь придумайте пароль (не короче 6 символов).")
        return

    if state["step"] == "password":
        if len(text) < 6:
            await message.answer("Пароль должен быть не короче 6 символов.")
            return
        state["password"] = text
        state["step"] = "code"
        await send_code(message, remember_user(message) or "")
        return

    # Остался шаг с кодом подтверждения из бота подтверждений.
    if not re.match(r"^\d{6}$", text):
        await message.answer(
            "Пришлите 6 цифр из сообщения бота подтверждений.",
            reply_markup=code_keyboard(),
        )
        return

    username = remember_user(message)
    ok, result = await asyncio.to_thread(
        accounts.register, username or "", text, state["login"], state["password"]
    )
    if not ok:
        await message.answer(f"⚠️ {result}", reply_markup=code_keyboard())
        return

    AWAITING.pop(_chat_id(message), None)
    await message.answer(
        f"✅ {result}\n\nЛогин: <b>{html.escape(state['login'])}</b>\n"
        "С этими данными можно войти на сайте GyertAI.",
        parse_mode="HTML",
        reply_markup=get_main_keyboard(),
    )

# Секретная активация речи на конференции: только точное сообщение,
# с полным совпадением регистра, пробелов и написания.
@dp.message(F.text.func(is_conference_command))
async def handle_conference_speech(message: types.Message):
    chat_id = message.chat.id
    await bot.send_chat_action(chat_id=chat_id, action="record_voice")

    await message.answer(html.escape(CONFERENCE_SPEECH), parse_mode="HTML")

    os.makedirs("temp_audio", exist_ok=True)
    out_mp3 = os.path.join("temp_audio", f"conference_{uuid.uuid4()}.mp3")
    try:
        await text_to_speech(CONFERENCE_SPEECH, out_mp3)
        await message.answer_audio(
            types.FSInputFile(out_mp3), title="GyertAI — Речь для конференции"
        )
    except Exception as e:
        await message.answer(f"⚠️ Не удалось озвучить речь: {e}")
    finally:
        if os.path.exists(out_mp3):
            os.remove(out_mp3)

# /tts <текст> — озвучить произвольный текст голосом Джарвиса, без обращения к ИИ
@dp.message(Command("tts"))
async def cmd_tts(message: types.Message):
    text = (message.text or "").partition(" ")[2].strip()
    if not text:
        await message.answer(
            "Напишите текст после команды, например:\n"
            "<code>/tts Добрый день, я GyertAI</code>",
            parse_mode="HTML",
        )
        return

    await bot.send_chat_action(chat_id=message.chat.id, action="record_voice")
    os.makedirs("temp_audio", exist_ok=True)
    out_mp3 = os.path.join("temp_audio", f"tts_{uuid.uuid4()}.mp3")
    try:
        await text_to_speech(text, out_mp3)
        await message.answer_audio(types.FSInputFile(out_mp3), title="GyertAI — озвучка")
    except Exception as e:
        await message.answer(f"⚠️ Не удалось озвучить текст: {e}")
    finally:
        if os.path.exists(out_mp3):
            os.remove(out_mp3)

# /draw <описание> — нарисовать картинку и прислать её в чат
async def send_generated_image(message: types.Message, prompt: str, caption: str = None):
    os.makedirs("temp_audio", exist_ok=True)
    out_jpg = os.path.join("temp_audio", f"img_{uuid.uuid4()}.jpg")
    await bot.send_chat_action(chat_id=message.chat.id, action="upload_photo")
    try:
        if not await generate_image(prompt, out_jpg):
            await message.answer("⚠️ Не удалось нарисовать картинку. Попробуйте ещё раз.")
            return
        await message.answer_photo(
            types.FSInputFile(out_jpg),
            caption=(caption or f"🎨 {prompt}")[:1000],
        )
    except Exception as e:
        await message.answer(f"⚠️ Не удалось отправить картинку: {e}")
    finally:
        if os.path.exists(out_jpg):
            os.remove(out_jpg)

@dp.message(Command("draw"))
async def cmd_draw(message: types.Message):
    prompt = (message.text or "").partition(" ")[2].strip()
    if not prompt:
        await message.answer(
            "Опишите картинку после команды, например:\n"
            "<code>/draw кот в космическом шлеме</code>",
            parse_mode="HTML",
        )
        return
    if not await check_limit(message):
        return
    await send_generated_image(message, prompt)

@dp.message(Command("analyze"))
async def cmd_analyze(message: types.Message):
    source = message.reply_to_message
    voice = source.voice if source else None
    if voice is None:
        await message.answer("Ответьте командой /analyze на голосовое сообщение, которое хотите разобрать.")
        return
    if voice.file_size and voice.file_size > 20 * 1024 * 1024:
        await message.answer("Выберите голосовое сообщение до 20 МБ.")
        return
    if not await check_limit(message):
        return
    os.makedirs("temp_audio", exist_ok=True)
    recording = os.path.join("temp_audio", f"analysis_{uuid.uuid4()}.ogg")
    try:
        await bot.send_chat_action(chat_id=message.chat.id, action="typing")
        await bot.download(file=voice.file_id, destination=recording)
        transcript = await speech_to_text(recording)
        if not transcript.strip():
            await message.answer("Речь не распознана.")
            return
        summary = await analyze_transcript(transcript)
        sender = message.from_user
        if sender and message.chat.type == "private":
            username = accounts.normalize_username(sender.username or "")
            if accounts.has_account(username) and accounts.chat_id_of(username) == str(sender.id):
                voice_library.save(f"user:{username}", transcript, summary)
        await message.answer("Разбор голосового\n\n" + summary)
        for offset in range(0, len(transcript), 3500):
            await message.answer("Расшифровка\n\n" + transcript[offset:offset + 3500])
    except Exception:
        await message.answer("Не удалось разобрать голосовое. Попробуйте ещё раз.")
    finally:
        if os.path.exists(recording):
            os.remove(recording)


@dp.message(F.text)
async def handle_text(message: types.Message):
    if not await check_limit(message):
        return
    chat_id = message.chat.id
    await bot.send_chat_action(chat_id=chat_id, action="typing")
    try:
        reply = await ask_gyert(f"tg_{chat_id}", message.text)
        await message.answer(reply, reply_markup=get_main_keyboard())
    except Exception as e:
        await message.answer(f"⚠️ Ошибка ядра: {e}")
        return

    # Озвучиваем ответ голосом Джарвиса и присылаем его аудиосообщением
    os.makedirs("temp_audio", exist_ok=True)
    out_mp3 = os.path.join("temp_audio", f"out_{uuid.uuid4()}.mp3")
    try:
        await bot.send_chat_action(chat_id=chat_id, action="record_voice")
        await text_to_speech(reply, out_mp3)
        await message.answer_audio(types.FSInputFile(out_mp3), title="GyertAI")
    except Exception as e:
        await message.answer(f"⚠️ Не удалось озвучить ответ: {e}")
    finally:
        if os.path.exists(out_mp3):
            os.remove(out_mp3)

@dp.message(F.photo)
async def handle_photo(message: types.Message):
    photo = message.photo[-1]
    if photo.file_size and photo.file_size > MAX_IMAGE_BYTES:
        await message.answer("Выбери фото до 8 МБ.")
        return
    if not await check_limit(message):
        return
    caption = (message.caption or "").strip()
    command, _, topic = caption.partition(" ")
    study = command.casefold() == "/test"
    prompt = (topic if study else caption) or (
        "Разбери этот конспект и подготовь тест." if study else "Объясни, что на фото, и разбери задачу, если она есть."
    )
    try:
        await bot.send_chat_action(chat_id=message.chat.id, action="typing")
        stream = BytesIO()
        await bot.download(photo.file_id, destination=stream)
        if stream.getbuffer().nbytes > MAX_IMAGE_BYTES:
            await message.answer("Выбери фото до 8 МБ.")
            return
        image_url = await asyncio.to_thread(prepare_image, stream.getvalue())
        result = await asyncio.to_thread(analyze_image, image_url, prompt[:2000], "study" if study else "photo")
        reply = result["reply"]
        for offset in range(0, len(reply), 3500):
            await message.answer(reply[offset:offset + 3500], parse_mode=None)
        if not study:
            return
        # A text quiz keeps the complete choices even when they exceed Telegram poll limits.
        questions = result.get("questions", [])
        if questions:
            parts = []
            for index, item in enumerate(questions, 1):
                choices = "\n".join(f"{letter}. {choice}" for letter, choice in zip("АБВ", item["choices"]))
                parts.append(f"{index}. {item['question']}\n{choices}")
            for block in parts:
                await message.answer(block, parse_mode=None)
            for index, item in enumerate(questions, 1):
                answer = "АБВ"[item["correct"]]
                await message.answer(
                    f"{index}. <tg-spoiler>{answer} · {html.escape(item['explanation'])}</tg-spoiler>",
                    parse_mode="HTML",
                )
    except Exception as error:
        print(f"[PHOTO] Telegram: {type(error).__name__}")
        await message.answer("Не удалось разобрать фото. Попробуй прислать более чёткий снимок.")


@dp.message(F.voice)
async def handle_voice(message: types.Message):
    if not await check_limit(message):
        return
    chat_id = message.chat.id
    await bot.send_chat_action(chat_id=chat_id, action="typing")
    os.makedirs("temp_audio", exist_ok=True)
    in_ogg = os.path.join("temp_audio", f"in_{uuid.uuid4()}.ogg")
    out_mp3 = os.path.join("temp_audio", f"out_{uuid.uuid4()}.mp3")

    try:
        await bot.download(file=message.voice.file_id, destination=in_ogg)
        user_text = await speech_to_text(in_ogg)
        if not user_text.strip():
            await message.answer("Речь не распознана. Попробуйте записать вопрос ещё раз.")
            return
        reply = await ask_gyert(f"tg_{chat_id}", user_text)

        await message.answer(
            f"<b>Распознано:</b> {html.escape(user_text)}\n\n"
            f"🤖 <b>GyertAI:</b> {html.escape(reply)}",
            parse_mode="HTML",
            reply_markup=get_main_keyboard()
        )

        await bot.send_chat_action(chat_id=chat_id, action="record_voice")
        await text_to_speech(reply, out_mp3)
        await message.answer_audio(types.FSInputFile(out_mp3), title="GyertAI Voice")
    except Exception as e:
        await message.answer(f"⚠️ Ошибка голоса: {e}")
    finally:
        for f in (in_ogg, out_mp3):
            if os.path.exists(f):
                os.remove(f)

async def handle_web(request):
    return web.Response(text="GyertAI Telegram Bot is Live!")

async def start_web_server():
    app = web.Application()
    app.router.add_get('/', handle_web)
    runner = web.AppRunner(app)
    await runner.setup()
    port = int(os.environ.get("PORT", 10000))
    site = web.TCPSite(runner, "0.0.0.0", port)
    await site.start()

async def configure_telegram_menu():
    # Кнопка приложения рядом с полем ввода — встроенное приложение вместо бота-как-чата
    if MINI_APP_URL:
        try:
            await bot.set_chat_menu_button(
                menu_button=types.MenuButtonWebApp(
                    text="GyertAI", web_app=types.WebAppInfo(url=MINI_APP_URL)
                )
            )
        except Exception as e:
            print("Не удалось установить кнопку приложения:", e)
    # Меню команд в Telegram: их видно по кнопке «/» и в справке /help
    try:
        await bot.set_my_commands([
            types.BotCommand(command="start", description="Приветствие"),
            types.BotCommand(command="app", description="Приложение GyertAI"),
            types.BotCommand(command="draw", description="Нарисовать картинку"),
            types.BotCommand(command="tts", description="Озвучить текст"),
            types.BotCommand(command="analyze", description="Разобрать голосовое в ответе"),
            types.BotCommand(command="account", description="Аккаунт и подписка"),
            types.BotCommand(command="help", description="Команды и поддержка"),
        ])
    except Exception as e:
        print("Не удалось обновить меню команд:", e)


async def main():
    await bot.delete_webhook(drop_pending_updates=True)
    await configure_telegram_menu()
    asyncio.create_task(start_web_server())
    print("🤖 Telegram-бот GyertAI успешно запущен!")
    await dp.start_polling(bot, skip_updates=True)

if __name__ == "__main__":
    asyncio.run(main())
