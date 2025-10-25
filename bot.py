
import asyncio
import logging
import os
from dataclasses import dataclass

from aiogram import Bot, Dispatcher, F
from aiogram.enums import ParseMode
from aiogram.client.default import DefaultBotProperties
from aiogram.filters import CommandStart, Command
from aiogram.fsm.context import FSMContext
from aiogram.fsm.state import State, StatesGroup
from aiogram.types import (
    Message, CallbackQuery,
    ReplyKeyboardMarkup, KeyboardButton,
    InlineKeyboardMarkup, InlineKeyboardButton
)
from dotenv import load_dotenv

# ---------- Конфиг ----------
load_dotenv()
BOT_TOKEN = os.getenv("BOT_TOKEN")
ADMIN_CHAT_ID = os.getenv("ADMIN_CHAT_ID")  # необязательно

logging.basicConfig(level=logging.INFO)

# === Ценообразование (под цель: 3 камеры ≈ 70 000 ₽ при "14 дней") ===
CAMERA_UNIT_STD = 18000       # средняя ставка за 1 камеру (оборудование+кабель+монтаж)
PREMIUM_MULTIPLIER = 1.30     # премиум наценка

STORAGE_COST = {
    "3-4": 10000,
    "7": 12000,
    "14": 16000,   # 3 камеры * 18 000 = 54 000 + 16 000 = ~70 000 ₽
    "30": 22000,
    "gt30": 28000
}

WELCOME_TEXT = """🤝 <b>Компания «Наблюдайзер»</b>
Подберём и установим видеонаблюдение, которое будет действительно работать на вас.
Ответьте на несколько вопросов — и мы свяжемся, чтобы обсудить детали и подарок. 🎁"""

CALLER_NOTE = "☎️ В случае чего, будем звонить с номера: <b>+7 (930) 283-81-38</b>."

# ---------- Кнопки (короткие ключи для callback_data) ----------
LOC = {
    "house": "частный дом",
    "flat": "квартира",
    "dacha": "дача",
    "office": "офис",
    "shop": "магазин",
    "mcd": "МКД/подъезд",
    "warehouse": "склад",
    "other": "другое",
}

STORAGE = {
    "3-4": "3-4 дня",
    "7": "7 дней",
    "14": "14 дней (оптимально)",
    "30": "30 дней",
    "gt30": "более 30 дней",
}

EQUIP = {
    "std": "Стандарт (2Мп Full HD)",
    "prem": "Премиум (4Мп+ Ultra HD)",
    "consult": "Не определились, нужна консультация",
}

TIME = {
    "asap": "Как можно скорее",
    "2w": "в течение 2 недель",
    "nd": "пока не определились",
}

GIFT = {
    "remote": "бесплатная настройка удаленного доступа",
    "ipcam": "ip камера в подарок",
}

WHEN = {
    "after10": "после 10:00",
    "after14": "после 14:00",
    "after18": "после 18:00",
    "text": "укажу текстом",
}

BACK_BTN = InlineKeyboardButton(text="⬅️ Назад", callback_data="back")

# ---------- Состояния ----------
class Quiz(StatesGroup):
    Q1_LOCATION = State()
    CITY = State()
    Q2_OUTDOOR = State()
    Q2_INDOOR = State()
    Q3_STORAGE = State()
    Q4_EQUIP = State()
    Q5_TIME = State()
    Q6_GIFT = State()
    PHONE = State()
    NAME = State()
    WHEN = State()
    WHEN_TEXT = State()
    COMMENT = State()

# ---------- Модель данных ----------
@dataclass
class Form:
    location_key: str | None = None
    location: str | None = None
    city: str | None = None
    outdoor: int = 0
    indoor: int = 0
    storage_key: str | None = None
    storage: str | None = None
    equip_key: str | None = None
    equip: str | None = None
    time_key: str | None = None
    time: str | None = None
    gift_key: str | None = None
    gift: str | None = None
    phone: str | None = None
    name: str | None = None
    when_key: str | None = None
    when_text: str | None = None
    comment: str | None = None

def kb_main() -> ReplyKeyboardMarkup:
    return ReplyKeyboardMarkup(
        keyboard=[[KeyboardButton(text="🚀 Начать расчёт")]],
        resize_keyboard=True
    )

def ikb_from_map(mapping: dict[str, str], prefix: str, with_back: bool = False) -> InlineKeyboardMarkup:
    rows = [[InlineKeyboardButton(text=label, callback_data=f"{prefix}:{key}")] for key, label in mapping.items()]
    if with_back:
        rows.append([BACK_BTN])
    return InlineKeyboardMarkup(inline_keyboard=rows)

# ---------- Переходы (go_*) ----------
async def go_q1(message, state):
    await state.set_state(Quiz.Q1_LOCATION)
    await message.answer("📍 1) Куда устанавливать камеры?", reply_markup=ikb_from_map(LOC, "loc"))

async def go_city(message, state):
    await state.set_state(Quiz.CITY)
    await message.answer("🗺️ 1.1) Укажите город/посёлок/деревню установки. Напишите «назад» — чтобы вернуться.")

async def go_q2_outdoor(message, state):
    await state.set_state(Quiz.Q2_OUTDOOR)
    await message.answer("📷 2) Сколько камер на улице? Введите число (0, 1, 2, ...). Напишите «назад» — чтобы вернуться.")

async def go_q2_indoor(message, state):
    await state.set_state(Quiz.Q2_INDOOR)
    await message.answer("🏢 Сколько камер внутри помещений? Введите число. Напишите «назад» — чтобы вернуться.")

async def go_q3_storage(message, state):
    await state.set_state(Quiz.Q3_STORAGE)
    await message.answer("💾 3) Сколько хранить запись?", reply_markup=ikb_from_map(STORAGE, "storage", with_back=True))

async def go_q4_equip(message, state):
    await state.set_state(Quiz.Q4_EQUIP)
    await message.answer("🧩 4) Какой тип оборудования?", reply_markup=ikb_from_map(EQUIP, "equip", with_back=True))

async def go_q5_time(message, state):
    await state.set_state(Quiz.Q5_TIME)
    await message.answer("⏱️ 5) Когда нужна установка?", reply_markup=ikb_from_map(TIME, "time", with_back=True))

async def go_q6_gift(message, state):
    await state.set_state(Quiz.Q6_GIFT)
    await message.answer("🎁 Выберите Ваш подарок:", reply_markup=ikb_from_map(GIFT, "gift", with_back=True))

async def go_phone(message, state):
    await state.set_state(Quiz.PHONE)
    await message.answer(
        "📞 Оставьте, пожалуйста, номер телефона (только РФ, формат +7XXXXXXXXXX). "
        "Перезвоним для уточнений деталей 😊\n\n" + CALLER_NOTE
        + "\n\nНапишите «назад» — чтобы вернуться."
    )

async def go_name(message, state):
    await state.set_state(Quiz.NAME)
    await message.answer("🧑‍💼 Как вас зовут? Можно указать компанию. Напишите «назад» — чтобы вернуться.")

async def go_when(message, state):
    await state.set_state(Quiz.WHEN)
    await message.answer(
        "📆 Когда удобно связаться? Выберите вариант или укажите текстом «после HH:MM».",
        reply_markup=ikb_from_map(WHEN, "when", with_back=True)
    )

async def go_when_text(message, state):
    await state.set_state(Quiz.WHEN_TEXT)
    await message.answer("✍️ Напишите, пожалуйста: например, «после 14:30» или «после 19:00 в будни». Напишите «назад» — чтобы вернуться.")

async def go_comment(message, state):
    await state.set_state(Quiz.COMMENT)
    await message.answer("📝 Добавьте комментарий к заявке (адрес, особенности, пожелания). Если не нужно — напишите «-». Напишите «назад» — чтобы вернуться.")

# ---------- Хендлеры ----------
async def cmd_start(message: Message, state: FSMContext):
    await state.clear()
    await message.answer(WELCOME_TEXT, reply_markup=kb_main())

async def begin_quiz(message: Message, state: FSMContext):
    await go_q1(message, state)

# === Q1 LOCATION
async def q1_pick(call: CallbackQuery, state: FSMContext):
    if call.data == "back":
        # у первого шага "Назад" нет
        await call.answer()
        return
    try:
        _, key = call.data.split(":", 1)
    except Exception:
        await call.answer("Ошибка выбора.", show_alert=True)
        return
    label = LOC.get(key, "другое")
    await state.update_data(location_key=key, location=label)
    await call.message.edit_text(f"Вы выбрали: <b>{label}</b>")
    await call.answer()
    await go_city(call.message, state)

# === CITY (free text)
async def collect_city(message: Message, state: FSMContext):
    text = (message.text or "").strip()
    if text.lower() == "назад":
        await go_q1(message, state)
        return
    await state.update_data(city=text)
    await go_q2_outdoor(message, state)

# === Q2 OUTDOOR
async def q2_outdoor(message: Message, state: FSMContext):
    text = (message.text or "").strip().lower()
    if text == "назад":
        await go_city(message, state)
        return
    if not text.isdigit():
        await message.answer("Нужна цифра. Попробуйте ещё раз (например, 0 или 4). Или напишите «назад».")
        return
    await state.update_data(outdoor=int(text))
    await go_q2_indoor(message, state)

# === Q2 INDOOR
async def q2_indoor(message: Message, state: FSMContext):
    text = (message.text or "").strip().lower()
    if text == "назад":
        await go_q2_outdoor(message, state)
        return
    if not text.isdigit():
        await message.answer("Нужна цифра. Попробуйте ещё раз (например, 0 или 6). Или напишите «назад».")
        return
    await state.update_data(indoor=int(text))
    await go_q3_storage(message, state)

# === Q3 STORAGE
async def q3_pick(call: CallbackQuery, state: FSMContext):
    if call.data == "back":
        await call.answer()
        await go_q2_indoor(call.message, state)
        return
    try:
        _, key = call.data.split(":", 1)
    except Exception:
        await call.answer("Ошибка выбора.", show_alert=True)
        return
    label = STORAGE.get(key, "14 дней (оптимально)")
    await state.update_data(storage_key=key, storage=label)
    await call.message.edit_text(f"Хранение: <b>{label}</b>")
    await call.answer()
    await go_q4_equip(call.message, state)

# === Q4 EQUIP
async def q4_pick(call: CallbackQuery, state: FSMContext):
    if call.data == "back":
        await call.answer()
        await go_q3_storage(call.message, state)
        return
    try:
        _, key = call.data.split(":", 1)
    except Exception:
        await call.answer("Ошибка выбора.", show_alert=True)
        return
    label = EQUIP.get(key, "Не определились, нужна консультация")
    await state.update_data(equip_key=key, equip=label)
    await call.message.edit_text(f"Оборудование: <b>{label}</b>")
    await call.answer()
    await go_q5_time(call.message, state)

# === Q5 TIME
async def q5_pick(call: CallbackQuery, state: FSMContext):
    if call.data == "back":
        await call.answer()
        await go_q4_equip(call.message, state)
        return
    try:
        _, key = call.data.split(":", 1)
    except Exception:
        await call.answer("Ошибка выбора.", show_alert=True)
        return
    label = TIME.get(key, "пока не определились")
    await state.update_data(time_key=key, time=label)
    await call.message.edit_text(f"Сроки: <b>{label}</b>")
    await call.answer()
    await go_q6_gift(call.message, state)

# === Q6 GIFT
async def q6_pick(call: CallbackQuery, state: FSMContext):
    if call.data == "back":
        await call.answer()
        await go_q5_time(call.message, state)
        return
    try:
        _, key = call.data.split(":", 1)
    except Exception:
        await call.answer("Ошибка выбора.", show_alert=True)
        return
    label = GIFT.get(key, "бесплатная настройка удаленного доступа")
    await state.update_data(gift_key=key, gift=label)

    data = await state.get_data()
    summary = (
        "🧾 <b>Заявка (предварительные ответы)</b>\n"
        f"Объект: {data.get('location')}\n"
        f"Населённый пункт: {data.get('city')}\n"
        f"Камер: улица {data.get('outdoor')} шт, внутри {data.get('indoor')} шт\n"
        f"Хранение: {data.get('storage')}\n"
        f"Оборудование: {data.get('equip')}\n"
        f"Сроки: {data.get('time')}\n"
        f"Подарок: {data.get('gift')}\n\n"
        "📞 Оставьте, пожалуйста, номер телефона (только РФ, формат +7XXXXXXXXXX). "
        "Перезвоним для уточнений деталей 😊\n\n"
        + CALLER_NOTE
        + "\n\nНапишите «назад» — чтобы вернуться."
    )
    await call.message.edit_text(summary, parse_mode=ParseMode.HTML)
    await call.answer()
    await state.set_state(Quiz.PHONE)

# === PHONE
async def collect_phone(message: Message, state: FSMContext):
    text = (message.text or "").strip()
    if text.lower() == "назад":
        await go_q6_gift(message, state)
        return
    await state.update_data(phone=text)
    await go_name(message, state)

# === NAME
async def collect_name(message: Message, state: FSMContext):
    text = (message.text or "").strip()
    if text.lower() == "назад":
        await go_phone(message, state)
        return
    await state.update_data(name=text)
    await go_when(message, state)

# === WHEN
async def when_pick(call: CallbackQuery, state: FSMContext):
    if call.data == "back":
        await call.answer()
        await go_name(call.message, state)
        return
    try:
        _, key = call.data.split(":", 1)
    except Exception:
        await call.answer("Ошибка выбора.", show_alert=True)
        return

    if key == "text":
        await call.message.edit_text("✍️ Напишите, пожалуйста, текстом: например, «после 14:30» или «после 19:00 в будни». Напишите «назад» — чтобы вернуться.")
        await call.answer()
        await state.set_state(Quiz.WHEN_TEXT)
        return

    label = WHEN.get(key, "после 18:00")
    await state.update_data(when_key=key, when_text=label)
    await go_comment(call.message, state)
    await call.answer()

# === WHEN_TEXT
async def when_text(message: Message, state: FSMContext):
    text = (message.text or "").strip()
    if text.lower() == "назад":
        await go_when(message, state)
        return
    await state.update_data(when_key="text", when_text=text)
    await go_comment(message, state)

# === COMMENT
async def collect_comment(message: Message, state: FSMContext, bot: Bot):
    text = (message.text or "").strip()
    if text.lower() == "назад":
        # из комментария назад -> выбор времени
        await go_when(message, state)
        return
    comment = "" if text == "-" else text
    await state.update_data(comment=comment)
    await send_admin_and_thank(message, state, bot)

# ---------- Оценка и отправка ----------
def estimate_cost(data: dict) -> int:
    cams = int(data.get("outdoor", 0)) + int(data.get("indoor", 0))
    if cams <= 0:
        cams = 1
    base = cams * CAMERA_UNIT_STD
    if data.get("equip_key") == "prem":
        base = int(base * PREMIUM_MULTIPLIER)
    storage = STORAGE_COST.get(data.get("storage_key") or "14", 16000)
    return base + storage

async def send_admin_and_thank(target_message: Message, state: FSMContext, bot: Bot):
    data = await state.get_data()
    total = estimate_cost(data)  # внутренняя оценка — админу

    # 💰 Показываем пользователю ориентировочную цену
    approx_text = (
        f"💰 Примерная стоимость установки: <b>от {total:,} ₽</b>\n"
        "(точная сумма будет рассчитана после консультации)\n\n"
        "✅ Спасибо! Мы свяжемся с вами в ближайшее время. Меню: /start"
    )
    await target_message.answer(approx_text, parse_mode=ParseMode.HTML)

    # 👨‍💻 Отправляем админу полную заявку
    if ADMIN_CHAT_ID:
        admin_text = (
            "📩 <b>Новая заявка</b>\n"
            f"От: @{target_message.from_user.username or target_message.from_user.id}\n"
            f"Имя: {data.get('name')}\n"
            f"Телефон: {data.get('phone')}\n"
            f"Когда связаться: {data.get('when_text')}\n"
            f"Комментарий: {data.get('comment') or '—'}\n\n"
            f"Объект: {data.get('location')}\n"
            f"Населённый пункт: {data.get('city')}\n"
            f"Камер: улица {data.get('outdoor')} / внутри {data.get('indoor')}\n"
            f"Хранение: {data.get('storage')}\n"
            f"Оборудование: {data.get('equip')}\n"
            f"Сроки: {data.get('time')}\n"
            f"Подарок: {data.get('gift')}\n"
            f"(внутр. оценка: ~{total:,} ₽)"
        )
        try:
            await bot.send_message(int(ADMIN_CHAT_ID), admin_text, parse_mode=ParseMode.HTML)
        except Exception as e:
            logging.error(f"Не удалось отправить админу: {e}")

    await state.clear()

# ---------- Перехват свободных текстов вне опроса ----------
async def forward_any_text(message: Message, bot: Bot, state: FSMContext):
    cur = await state.get_state()
    if cur:  # если в опросе — не перехватываем
        return
    if ADMIN_CHAT_ID and message.text:
        txt = (
            "📝 <b>Сообщение для бота</b>\n"
            f"От: @{message.from_user.username or message.from_user.id}\n"
            f"Текст: {message.text}"
        )
        try:
            await bot.send_message(int(ADMIN_CHAT_ID), txt, parse_mode=ParseMode.HTML)
        except Exception as e:
            logging.error(f"Не удалось переслать админу: {e}")
    await message.answer("Спасибо! Мы получили ваше сообщение. Меню: /start")

# ---------- Регистрация ----------
def setup(dp: Dispatcher):
    dp.message.register(cmd_start, CommandStart())
    dp.message.register(begin_quiz, F.text == "🚀 Начать расчёт")
    dp.message.register(begin_quiz, Command("quiz"))

    dp.callback_query.register(q1_pick, (F.data.startswith("loc:")) | (F.data == "back"), Quiz.Q1_LOCATION)
    dp.message.register(collect_city, Quiz.CITY)
    dp.message.register(q2_outdoor, Quiz.Q2_OUTDOOR)
    dp.message.register(q2_indoor, Quiz.Q2_INDOOR)
    dp.callback_query.register(q3_pick, (F.data.startswith("storage:")) | (F.data == "back"), Quiz.Q3_STORAGE)
    dp.callback_query.register(q4_pick, (F.data.startswith("equip:")) | (F.data == "back"), Quiz.Q4_EQUIP)
    dp.callback_query.register(q5_pick, (F.data.startswith("time:")) | (F.data == "back"), Quiz.Q5_TIME)
    dp.callback_query.register(q6_pick, (F.data.startswith("gift:")) | (F.data == "back"), Quiz.Q6_GIFT)

    dp.message.register(collect_phone, Quiz.PHONE)
    dp.message.register(collect_name, Quiz.NAME)
    dp.callback_query.register(when_pick, (F.data.startswith("when:")) | (F.data == "back"), Quiz.WHEN)
    dp.message.register(when_text, Quiz.WHEN_TEXT)
    dp.message.register(collect_comment, Quiz.COMMENT)

    # в конце — перехват любых текстов вне опроса
    dp.message.register(forward_any_text, F.text)

async def main():
    if not BOT_TOKEN:
        raise RuntimeError("BOT_TOKEN не задан")

    bot = Bot(
        token=BOT_TOKEN,
        default=DefaultBotProperties(parse_mode=ParseMode.HTML)
    )
    dp = Dispatcher()
    setup(dp)
    await dp.start_polling(bot)

if __name__ == "__main__":
    asyncio.run(main())
