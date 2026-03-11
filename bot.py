"""
Демо-бот для студии красоты — показывает клиентам Kwork/Авито
что такое "бот с ИИ под ключ".

Функции:
- Меню услуг с ценами
- Запись на приём (сбор имени, телефона, даты, услуги)
- ИИ-ответы на свободные вопросы (Claude API)
- Уведомление владельца о каждой записи
"""

import asyncio
import logging
import os
from dotenv import load_dotenv

load_dotenv()

from aiogram import Bot, Dispatcher, F
from aiogram.filters import Command, CommandStart
from aiogram.fsm.context import FSMContext
from aiogram.fsm.state import State, StatesGroup
from aiogram.fsm.storage.memory import MemoryStorage
from aiogram.types import (
    CallbackQuery,
    InlineKeyboardButton,
    InlineKeyboardMarkup,
    Message,
    ReplyKeyboardMarkup,
    KeyboardButton,
    ReplyKeyboardRemove,
)
import anthropic

logging.basicConfig(level=logging.INFO, format="%(asctime)s [%(levelname)s] %(message)s")
log = logging.getLogger(__name__)

BOT_TOKEN = os.getenv("TELEGRAM_BOT_TOKEN")
OWNER_ID = int(os.getenv("OWNER_TELEGRAM_ID", "0"))
ANTHROPIC_KEY = os.getenv("ANTHROPIC_API_KEY", "")
SALON_NAME = os.getenv("SALON_NAME", "Студия красоты")

bot = Bot(token=BOT_TOKEN)
dp = Dispatcher(storage=MemoryStorage())

# Инициализируем Claude (если ключ есть)
claude = anthropic.Anthropic(api_key=ANTHROPIC_KEY) if ANTHROPIC_KEY and not ANTHROPIC_KEY.startswith("вставь") else None

# ─── ПРАЙС-ЛИСТ ──────────────────────────────────────────────────────────────

SERVICES = {
    "manicure": {
        "name": "💅 Маникюр",
        "items": [
            ("Классический маникюр", "1 200 ₽", "45 мин"),
            ("Аппаратный маникюр", "1 500 ₽", "60 мин"),
            ("Маникюр + гель-лак", "2 500 ₽", "90 мин"),
            ("Французский маникюр", "2 800 ₽", "90 мин"),
            ("Наращивание ногтей", "3 500 ₽", "120 мин"),
        ],
    },
    "pedicure": {
        "name": "🦶 Педикюр",
        "items": [
            ("Классический педикюр", "1 800 ₽", "60 мин"),
            ("Аппаратный педикюр", "2 200 ₽", "75 мин"),
            ("Педикюр + гель-лак", "3 200 ₽", "90 мин"),
            ("Спа-педикюр", "3 800 ₽", "120 мин"),
        ],
    },
    "brows": {
        "name": "👁 Брови и ресницы",
        "items": [
            ("Коррекция бровей", "800 ₽", "30 мин"),
            ("Окрашивание бровей", "600 ₽", "20 мин"),
            ("Ламинирование бровей", "2 500 ₽", "60 мин"),
            ("Наращивание ресниц (классика)", "3 000 ₽", "120 мин"),
            ("Наращивание ресниц (2D/3D)", "4 000 ₽", "150 мин"),
            ("Ламинирование ресниц", "2 800 ₽", "90 мин"),
        ],
    },
    "face": {
        "name": "✨ Уход за лицом",
        "items": [
            ("Чистка лица (механическая)", "2 500 ₽", "60 мин"),
            ("УЗ-чистка лица", "3 000 ₽", "60 мин"),
            ("Пилинг", "2 800 ₽", "45 мин"),
            ("Биоревитализация", "6 500 ₽", "45 мин"),
            ("Мезотерапия", "5 500 ₽", "45 мин"),
        ],
    },
}

SYSTEM_PROMPT = f"""Ты — вежливый и профессиональный администратор студии красоты «{SALON_NAME}».
Отвечай на вопросы клиентов о наших услугах, ценах и записи.

ИНФОРМАЦИЯ О СТУДИИ:
Режим работы: Пн–Вс, 9:00–21:00
Адрес: уточняйте у администратора (это демо-бот)
Телефон: уточняйте у администратора

ПРАВИЛА:
- Отвечай коротко, дружелюбно, по делу
- Если клиент хочет записаться — предложи нажать кнопку "Записаться"
- Не придумывай услуги и цены вне прайс-листа
- На вопросы вне темы красоты — мягко переводи на тему студии

ПРАЙС (основное):
Маникюр от 1 200 ₽, педикюр от 1 800 ₽, брови от 600 ₽, уход за лицом от 2 500 ₽.
"""


# ─── FSM: СОСТОЯНИЯ ЗАПИСИ ────────────────────────────────────────────────────

class BookingState(StatesGroup):
    choosing_service = State()
    entering_name = State()
    entering_phone = State()
    entering_date = State()
    confirming = State()

class LeadState(StatesGroup):
    waiting_description = State()


# ─── КЛАВИАТУРЫ ──────────────────────────────────────────────────────────────

def main_menu() -> InlineKeyboardMarkup:
    return InlineKeyboardMarkup(inline_keyboard=[
        [InlineKeyboardButton(text="💅 Маникюр", callback_data="cat:manicure"),
         InlineKeyboardButton(text="🦶 Педикюр", callback_data="cat:pedicure")],
        [InlineKeyboardButton(text="👁 Брови и ресницы", callback_data="cat:brows"),
         InlineKeyboardButton(text="✨ Уход за лицом", callback_data="cat:face")],
        [InlineKeyboardButton(text="📅 Записаться на приём", callback_data="book:start")],
        [InlineKeyboardButton(text="❓ Задать вопрос", callback_data="ask")],
        [InlineKeyboardButton(text="💼 Хочу такой бот для своего бизнеса", callback_data="lead")],
    ])


def back_to_menu() -> InlineKeyboardMarkup:
    return InlineKeyboardMarkup(inline_keyboard=[
        [InlineKeyboardButton(text="← Главное меню", callback_data="menu")],
        [InlineKeyboardButton(text="📅 Записаться", callback_data="book:start")],
    ])


def service_keyboard() -> InlineKeyboardMarkup:
    rows = []
    for key, cat in SERVICES.items():
        rows.append([InlineKeyboardButton(text=cat["name"], callback_data=f"book:svc:{key}")])
    rows.append([InlineKeyboardButton(text="← Назад", callback_data="menu")])
    return InlineKeyboardMarkup(inline_keyboard=rows)


def confirm_keyboard() -> InlineKeyboardMarkup:
    return InlineKeyboardMarkup(inline_keyboard=[
        [InlineKeyboardButton(text="✅ Подтвердить запись", callback_data="book:confirm"),
         InlineKeyboardButton(text="✏️ Изменить", callback_data="book:start")],
    ])


def phone_keyboard() -> ReplyKeyboardMarkup:
    return ReplyKeyboardMarkup(
        keyboard=[[KeyboardButton(text="📱 Отправить номер", request_contact=True)]],
        resize_keyboard=True,
        one_time_keyboard=True,
    )


# ─── ХЭНДЛЕРЫ ────────────────────────────────────────────────────────────────

@dp.message(CommandStart())
async def cmd_start(message: Message, state: FSMContext):
    await state.clear()
    await message.answer(
        f"Добро пожаловать в *{SALON_NAME}*! 🌸\n\n"
        "Я помогу вам:\n"
        "• Узнать цены и услуги\n"
        "• Записаться на приём\n"
        "• Ответить на любые вопросы\n\n"
        "Выберите, что вас интересует:\n\n"
        "_Хотите такого бота для своего бизнеса? → «💼 Хочу такой бот»_",
        parse_mode="Markdown",
        reply_markup=main_menu(),
    )


@dp.callback_query(F.data == "menu")
async def cb_menu(callback: CallbackQuery, state: FSMContext):
    await state.clear()
    await callback.message.edit_text(
        f"*{SALON_NAME}* — чем могу помочь? 🌸",
        parse_mode="Markdown",
        reply_markup=main_menu(),
    )
    await callback.answer()


# ── Каталог услуг ─────────────────────────────────────────────────────────────

@dp.callback_query(F.data.startswith("cat:"))
async def cb_category(callback: CallbackQuery):
    key = callback.data.split(":")[1]
    cat = SERVICES.get(key)
    if not cat:
        await callback.answer("Категория не найдена")
        return

    lines = [f"*{cat['name']}*\n"]
    for name, price, duration in cat["items"]:
        lines.append(f"• {name} — *{price}* ({duration})")

    await callback.message.edit_text(
        "\n".join(lines),
        parse_mode="Markdown",
        reply_markup=back_to_menu(),
    )
    await callback.answer()


# ── Запись: старт ─────────────────────────────────────────────────────────────

@dp.callback_query(F.data == "book:start")
async def cb_book_start(callback: CallbackQuery, state: FSMContext):
    await state.set_state(BookingState.choosing_service)
    await callback.message.edit_text(
        "📅 *Запись на приём*\n\nВыберите категорию услуги:",
        parse_mode="Markdown",
        reply_markup=service_keyboard(),
    )
    await callback.answer()


@dp.callback_query(F.data.startswith("book:svc:"), BookingState.choosing_service)
async def cb_book_service(callback: CallbackQuery, state: FSMContext):
    key = callback.data.split(":")[2]
    cat = SERVICES.get(key)
    if not cat:
        await callback.answer("Ошибка")
        return

    await state.update_data(service=cat["name"])
    await state.set_state(BookingState.entering_name)
    await callback.message.edit_text(
        f"Отлично! Выбрана услуга: *{cat['name']}*\n\n"
        "Как вас зовут? (Введите имя и фамилию)",
        parse_mode="Markdown",
    )
    await callback.answer()


@dp.message(BookingState.entering_name)
async def booking_name(message: Message, state: FSMContext):
    name = message.text.strip()
    if len(name) < 2:
        await message.answer("Пожалуйста, введите корректное имя:")
        return
    await state.update_data(name=name)
    await state.set_state(BookingState.entering_phone)
    await message.answer(
        f"Приятно познакомиться, *{name}*! 👋\n\n"
        "Укажите ваш номер телефона для подтверждения записи:",
        parse_mode="Markdown",
        reply_markup=phone_keyboard(),
    )


@dp.message(BookingState.entering_phone, F.contact)
async def booking_phone_contact(message: Message, state: FSMContext):
    phone = message.contact.phone_number
    await _proceed_to_date(message, state, phone)


@dp.message(BookingState.entering_phone, F.text)
async def booking_phone_text(message: Message, state: FSMContext):
    phone = message.text.strip()
    # Простая валидация
    digits = ''.join(c for c in phone if c.isdigit())
    if len(digits) < 10:
        await message.answer("Введите корректный номер телефона (например: +7 999 123-45-67):")
        return
    await _proceed_to_date(message, state, phone)


async def _proceed_to_date(message: Message, state: FSMContext, phone: str):
    await state.update_data(phone=phone)
    await state.set_state(BookingState.entering_date)
    await message.answer(
        "📆 На какую дату и время хотите записаться?\n\n"
        "Например: *завтра в 15:00* или *15 марта в 11:30*\n\n"
        "Мы работаем: Пн–Вс, 9:00–21:00",
        parse_mode="Markdown",
        reply_markup=ReplyKeyboardRemove(),
    )


@dp.message(BookingState.entering_date)
async def booking_date(message: Message, state: FSMContext):
    date_str = message.text.strip()
    if len(date_str) < 3:
        await message.answer("Укажите желаемую дату и время:")
        return

    await state.update_data(date=date_str)
    data = await state.get_data()
    await state.set_state(BookingState.confirming)

    await message.answer(
        f"📋 *Проверьте данные записи:*\n\n"
        f"👤 Имя: {data['name']}\n"
        f"📱 Телефон: {data['phone']}\n"
        f"💅 Услуга: {data['service']}\n"
        f"📅 Дата/время: {data['date']}\n\n"
        "Всё верно?",
        parse_mode="Markdown",
        reply_markup=confirm_keyboard(),
    )


@dp.callback_query(F.data == "book:confirm", BookingState.confirming)
async def booking_confirm(callback: CallbackQuery, state: FSMContext):
    data = await state.get_data()
    await state.clear()

    # Уведомляем владельца — plain text, без Markdown (данные юзера могут содержать спецсимволы)
    owner_text = (
        f"🔔 Новая запись!\n\n"
        f"👤 {data['name']}\n"
        f"📱 {data['phone']}\n"
        f"💅 {data['service']}\n"
        f"📅 {data['date']}\n"
        f"TG: @{callback.from_user.username or '—'} (id: {callback.from_user.id})"
    )
    try:
        await bot.send_message(OWNER_ID, owner_text)
    except Exception as e:
        log.error(f"Owner notification failed: {e}")

    await callback.message.edit_text(
        f"✅ *Запись подтверждена!*\n\n"
        f"Ждём вас на *{data['service']}*\n"
        f"📅 {data['date']}\n\n"
        "Наш администратор свяжется с вами для подтверждения в течение 30 минут.\n\n"
        f"Если есть вопросы — напишите прямо здесь, я всегда на связи! 🌸",
        parse_mode="Markdown",
        reply_markup=InlineKeyboardMarkup(inline_keyboard=[
            [InlineKeyboardButton(text="← Главное меню", callback_data="menu")]
        ]),
    )
    await callback.answer("Запись оформлена!")


# ── ИИ-ответы на свободные вопросы ───────────────────────────────────────────

@dp.callback_query(F.data == "ask")
async def cb_ask(callback: CallbackQuery):
    await callback.message.edit_text(
        "❓ Задайте любой вопрос о наших услугах, ценах или записи — "
        "я отвечу прямо сейчас:",
        reply_markup=InlineKeyboardMarkup(inline_keyboard=[
            [InlineKeyboardButton(text="← Меню", callback_data="menu")]
        ]),
    )
    await callback.answer()


@dp.message(F.text & ~F.text.startswith("/"))
async def handle_free_text(message: Message, state: FSMContext):
    """Отвечаем на любые текстовые сообщения вне FSM через ИИ."""
    current_state = await state.get_state()
    if current_state:
        return  # Если идёт запись — не перехватываем

    await bot.send_chat_action(message.chat.id, "typing")

    if claude:
        try:
            response = claude.messages.create(
                model="claude-haiku-4-5-20251001",   # Haiku — быстрый и дешёвый для демо
                max_tokens=300,
                system=SYSTEM_PROMPT,
                messages=[{"role": "user", "content": message.text}],
            )
            answer = response.content[0].text
        except Exception as e:
            log.error(f"Claude error: {e}")
            answer = _fallback_answer(message.text)
    else:
        answer = _fallback_answer(message.text)

    await message.answer(
        answer,
        reply_markup=InlineKeyboardMarkup(inline_keyboard=[
            [InlineKeyboardButton(text="📅 Записаться", callback_data="book:start"),
             InlineKeyboardButton(text="📋 Все услуги", callback_data="menu")],
        ]),
    )


def _fallback_answer(text: str) -> str:
    """Ответ без ИИ — для демо без API ключа."""
    t = text.lower()
    if any(w in t for w in ["цен", "стоит", "сколько", "прайс"]):
        return (
            "Наши основные цены:\n\n"
            "💅 Маникюр — от 1 200 ₽\n"
            "🦶 Педикюр — от 1 800 ₽\n"
            "👁 Брови — от 600 ₽\n"
            "✨ Уход за лицом — от 2 500 ₽\n\n"
            "Выберите категорию в меню, чтобы увидеть полный прайс."
        )
    if any(w in t for w in ["адрес", "где", "находит", "как добрат"]):
        return "Адрес уточняйте у администратора — свяжемся с вами после записи 📍"
    if any(w in t for w in ["работает", "время", "часы", "режим"]):
        return "Работаем ежедневно с 9:00 до 21:00 🕐"
    return (
        "Благодарю за вопрос! 🌸 Для уточнения деталей нажмите «Записаться» — "
        "администратор свяжется с вами и ответит на все вопросы."
    )


# ─── ЗАХВАТ ЛИДОВ ────────────────────────────────────────────────────────────

@dp.callback_query(F.data == "lead")
async def cb_lead_start(callback: CallbackQuery, state: FSMContext):
    await state.set_state(LeadState.waiting_description)
    await callback.message.edit_text(
        "💼 *Хотите такого бота для своего бизнеса?*\n\n"
        "Этот бот сделан за 5 дней на Python + ИИ.\n\n"
        "Расскажите кратко:\n"
        "• Чем занимается ваш бизнес?\n"
        "• Что должен делать бот?\n\n"
        "Я передам запрос разработчику — он пришлёт расчёт:",
        parse_mode="Markdown",
        reply_markup=InlineKeyboardMarkup(inline_keyboard=[
            [InlineKeyboardButton(text="← Отмена", callback_data="menu")]
        ]),
    )
    await callback.answer()


@dp.message(LeadState.waiting_description)
async def lead_description(message: Message, state: FSMContext):
    await state.clear()
    user = message.from_user
    username = f"@{user.username}" if user.username else f"id{user.id}"
    full_name = f"{user.first_name or ''} {user.last_name or ''}".strip() or "Без имени"

    owner_text = (
        f"🔥 Новый лид — @Zaskworkbot (салон)!\n\n"
        f"👤 {full_name} ({username})\n"
        f"🔗 Написать: tg://user?id={user.id}\n\n"
        f"📝 Задача:\n{message.text}"
    )
    try:
        await bot.send_message(OWNER_ID, owner_text)
    except Exception as e:
        log.error(f"Lead notification failed: {e}")

    await message.answer(
        "✅ *Отлично! Запрос передан разработчику.*\n\n"
        "Он свяжется с вами в ближайший час — обсудит детали и пришлёт точный расчёт стоимости.\n\n"
        "_Разработка ботов от 25 000 ₽, срок 5-7 дней._",
        parse_mode="Markdown",
        reply_markup=InlineKeyboardMarkup(inline_keyboard=[
            [InlineKeyboardButton(text="← Вернуться в меню", callback_data="menu")]
        ]),
    )


# ─── ЗАПУСК ──────────────────────────────────────────────────────────────────

async def main():
    log.info(f"Demo bot '{SALON_NAME}' starting...")
    await dp.start_polling(bot, skip_updates=True)


if __name__ == "__main__":
    asyncio.run(main())
