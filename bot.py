import asyncio
import logging
import os
import random
import time
from urllib.parse import urlsplit
from dotenv import load_dotenv
from aiogram import BaseMiddleware, Bot, Dispatcher
from aiogram.filters import Command, CommandStart
from aiogram.fsm.context import FSMContext
from aiogram.fsm.state import State, StatesGroup
from aiogram.types import (
    Message,
    CallbackQuery,
    ReplyKeyboardMarkup,
    KeyboardButton,
    ReplyKeyboardRemove,
    InlineKeyboardMarkup,
    InlineKeyboardButton,
    WebAppInfo,
    MenuButtonWebApp,
)
from aiogram.exceptions import (
    TelegramAPIError,
    TelegramForbiddenError,
)
from aiogram.utils.backoff import BackoffConfig
from database import (
    init_database,
    get_user,
    get_user_ban,
    create_user,
    get_next_profile,
    add_view,
    add_like,
    has_like,
    is_mutual_like,
    create_match,
    get_matches,
    get_match,
    add_message,
    delete_user,
    get_connection,
    update_search_settings,
    add_skip,
    undo_last_skip,
    reset_views,
    get_incoming_likes,
    remove_like,
    add_block,
    is_blocked,
    add_report,
    mark_messages_read,
    get_messages,
    delete_match,
    update_profile_city,
    update_profile_photos,
    message_matches_banned_words,
    is_report_notified,
    mark_report_notified,
    touch_user_activity,
    get_reengagement_candidates,
    expire_timed_user_bans,
    add_system_message,
    update_furry_badge,
    record_bot_user_seen,
)
from furry_badges import FURRY_BADGES
from profile_tags import PROFILE_TAG_CATEGORIES

# ==========================================
# НАСТРОЙКИ
# ==========================================

load_dotenv()
BOT_TOKEN = os.getenv("BOT_TOKEN")
if not BOT_TOKEN:
    raise ValueError(
        "Не найден BOT_TOKEN в файле .env"
    )
_bot_admin_ids = os.getenv("BOT_ADMIN_ID", "").strip()
_bot_admin_id_values = _bot_admin_ids.split(",") if _bot_admin_ids else []
try:
    if any(not admin_id.strip() for admin_id in _bot_admin_id_values):
        raise ValueError
    BOT_ADMIN_IDS = {
        int(admin_id.strip())
        for admin_id in _bot_admin_id_values
    }
except ValueError:
    raise ValueError(
        "BOT_ADMIN_ID должен содержать один или несколько числовых ID через запятую"
    )
MINI_APP_URL = os.getenv("MINI_APP_URL", "").strip()
if MINI_APP_URL:
    mini_app_address = urlsplit(MINI_APP_URL)
    if (
        mini_app_address.scheme != "https"
        or not mini_app_address.hostname
        or mini_app_address.path not in ("", "/")
        or mini_app_address.query
        or mini_app_address.fragment
    ):
        raise ValueError(
            "MINI_APP_URL должен быть публичным HTTPS-адресом в корне домена"
        )

bot = Bot(token=BOT_TOKEN)
dp = Dispatcher()

POLLING_LOCK_FILE = "/app/data/bot-polling.lock"
POLLING_LOCK_MAX_AGE_SECONDS = 180


def acquire_polling_lock():
    lock_path = os.path.abspath(POLLING_LOCK_FILE)
    lock_directory = os.path.dirname(lock_path)
    os.makedirs(lock_directory, exist_ok=True)
    payload = f"{os.getpid()}"
    try:
        fd = os.open(lock_path, os.O_CREAT | os.O_EXCL | os.O_WRONLY)
    except FileExistsError:
        try:
            lock_age = max(0, time.time() - os.path.getmtime(lock_path))
            with open(lock_path, "r", encoding="utf-8") as lock_file:
                owner_pid = lock_file.read().strip()
        except OSError:
            lock_age = POLLING_LOCK_MAX_AGE_SECONDS + 1
            owner_pid = ""
        if lock_age > POLLING_LOCK_MAX_AGE_SECONDS:
            try:
                os.unlink(lock_path)
                return acquire_polling_lock()
            except OSError:
                return False
        logging.warning(
            "Telegram polling is already owned by PID %s; this process will keep "
            "the Mini App and notifications but will not call getUpdates.",
            owner_pid or "unknown",
        )
        return False
    try:
        with os.fdopen(fd, "w", encoding="utf-8") as lock_file:
            lock_file.write(payload)
            lock_file.flush()
        return True
    except OSError:
        try:
            os.unlink(lock_path)
        except OSError:
            pass
        return False


def refresh_polling_lock():
    try:
        with open(POLLING_LOCK_FILE, "r", encoding="utf-8") as lock_file:
            if lock_file.read().strip() != str(os.getpid()):
                return False
        os.utime(POLLING_LOCK_FILE, None)
        return True
    except OSError:
        return False


def release_polling_lock():
    try:
        with open(POLLING_LOCK_FILE, "r", encoding="utf-8") as lock_file:
            if lock_file.read().strip() == str(os.getpid()):
                os.unlink(POLLING_LOCK_FILE)
    except (OSError, FileNotFoundError):
        pass

class UserBanMiddleware(BaseMiddleware):
    async def __call__(self, handler, event, data):
        telegram_event = getattr(event, "event", event)
        sender = getattr(telegram_event, "from_user", None)
        if sender and sender.id not in BOT_ADMIN_IDS:
            touch_user_activity(sender.id)
            record_bot_user_seen(sender.id)
            ban = get_user_ban(sender.id)
            if ban:
                reason = f"\nПричина: {ban['reason']}" if ban["reason"] else ""
                expiry = (
                    f"до {ban['expires_at']} UTC"
                    if ban["expires_at"]
                    else "навсегда"
                )
                message = (
                    f"🚫 Доступ к боту и приложению заблокирован {expiry}."
                    f"{reason}"
                )
                if isinstance(telegram_event, Message):
                    await telegram_event.answer(message)
                elif isinstance(telegram_event, CallbackQuery):
                    await telegram_event.answer(
                        "Доступ заблокирован.",
                        show_alert=True,
                    )
                return None
        return await handler(event, data)


dp.update.outer_middleware(UserBanMiddleware())

def limit_caption(text, max_length=1024):
    return text[:max_length]

# ==========================================
# СОСТОЯНИЯ
# ==========================================

class Registration(StatesGroup):
    captcha = State()
    name = State()
    age = State()
    gender = State()
    city = State()
    search_gender = State()
    search_age_min = State()
    search_age_max = State()
    description = State()
    profile_tags = State()
    photo = State()
    edit_name = State()
    edit_description = State()
    edit_photo = State()
    edit_city = State()
    # Настройки поиска
    settings_gender = State()
    settings_age_min = State()
    settings_age_max = State()

class ChatState(StatesGroup):
    chatting = State()

class LikeMessageState(StatesGroup):
    waiting = State()

# ==========================================
# КЛАВИАТУРЫ
# ==========================================

gender_keyboard = ReplyKeyboardMarkup(
    keyboard=[
        [
            KeyboardButton(text="👨 Парень"),
            KeyboardButton(text="👩 Девушка"),
        ]
    ],
    resize_keyboard=True,
)

search_gender_keyboard = ReplyKeyboardMarkup(
    keyboard=[
        [
            KeyboardButton(text="👨 Парни"),
            KeyboardButton(text="👩 Девушки"),
        ],
        [
            KeyboardButton(text="❤️ Все"),
        ],
    ],
    resize_keyboard=True,
)

main_keyboard_rows = [
    [
        KeyboardButton(text="💘 Знакомства"),
        KeyboardButton(text="💞 Мои мэтчи"),
    ],
    [
        KeyboardButton(text="❤️ Кто меня лайкнул"),
        KeyboardButton(text="↩️ Вернуть анкету"),
    ],
    [
        KeyboardButton(text="🔄 Показать анкеты заново"),
    ],
    [
        KeyboardButton(text="👤 Моя анкета"),
    ],
    [
        KeyboardButton(text="⚙️ Настройки поиска"),
    ],
]
if MINI_APP_URL:
    main_keyboard_rows.insert(
        0,
        [
            KeyboardButton(
                text="💖 Открыть",
                web_app=WebAppInfo(url=MINI_APP_URL),
            )
        ],
    )

main_keyboard = ReplyKeyboardMarkup(
    keyboard=main_keyboard_rows,
    resize_keyboard=True,
)

chat_keyboard = ReplyKeyboardMarkup(
    keyboard=[
        [
            KeyboardButton(text="↩️ Выйти из чата"),
        ]
    ],
    resize_keyboard=True,
)

# ==========================================
# КАПЧА
# ==========================================

CAPTCHA_SYMBOLS = [
    "🍎",
    "🍋",
    "🍉",
    "🍓",
    "🍒",
    "🍌",
    "🍇",
    "🥝",
]

def create_captcha():
    target = random.choice(CAPTCHA_SYMBOLS)
    options = random.sample(CAPTCHA_SYMBOLS, 4)
    if target not in options:
        options[random.randrange(4)] = target
    random.shuffle(options)
    keyboard = ReplyKeyboardMarkup(
        keyboard=[
            [
                KeyboardButton(text=options[0]),
                KeyboardButton(text=options[1]),
            ],
            [
                KeyboardButton(text=options[2]),
                KeyboardButton(text=options[3]),
            ],
        ],
        resize_keyboard=True,
        one_time_keyboard=True,
    )
    return target, keyboard

# ==========================================
# INLINE-КЛАВИАТУРЫ
# ==========================================

def create_profile_keyboard(profile_id):
    return InlineKeyboardMarkup(
        inline_keyboard=[
            [
                InlineKeyboardButton(
                    text="❤️ Нравится",
                    callback_data=f"like_{profile_id}",
                ),
                InlineKeyboardButton(
                    text="❌ Пропустить",
                    callback_data=f"skip_{profile_id}",
                ),
            ],
            [
                InlineKeyboardButton(
                    text="🚫 Заблокировать",
                    callback_data=f"block_{profile_id}",
                ),
                InlineKeyboardButton(
                    text="⚠️ Пожаловаться",
                    callback_data=f"report_{profile_id}",
                ),
            ],
        ]
    )

def create_like_back_keyboard(profile_id):
    return InlineKeyboardMarkup(
        inline_keyboard=[
            [
                InlineKeyboardButton(
                    text="💌 Ответить сообщением",
                    callback_data=f"like_message_{profile_id}",
                ),
                InlineKeyboardButton(
                    text="❤️ Лайкнуть в ответ",
                    callback_data=f"like_back_{profile_id}",
                ),
            ],
            [
                InlineKeyboardButton(
                    text="❌ Пропустить",
                    callback_data=f"skip_like_{profile_id}",
                ),
            ],
            [
                InlineKeyboardButton(
                    text="🚫 Заблокировать",
                    callback_data=f"block_{profile_id}",
                ),
                InlineKeyboardButton(
                    text="⚠️ Пожаловаться",
                    callback_data=f"report_{profile_id}",
                ),
            ],
        ]
    )

def create_my_profile_keyboard():
    return InlineKeyboardMarkup(
        inline_keyboard=[
            [
                InlineKeyboardButton(
                    text="✏️ Имя",
                    callback_data="profile_edit_name",
                ),
                InlineKeyboardButton(
                    text="📝 Описание",
                    callback_data="profile_edit_description",
                ),
            ],
            [
                InlineKeyboardButton(
                    text="📸 Фото",
                    callback_data="profile_edit_photo",
                ),
                InlineKeyboardButton(
                    text="📍 Город",
                    callback_data="profile_edit_city",
                )
            ],
            [
                InlineKeyboardButton(
                    text="🗑 Удалить анкету",
                    callback_data="delete_profile",
                )
            ],
        ]
    )

def create_delete_confirm_keyboard():
    return InlineKeyboardMarkup(
        inline_keyboard=[
            [
                InlineKeyboardButton(
                    text="❌ Да, удалить",
                    callback_data="delete_profile_yes",
                ),
                InlineKeyboardButton(
                    text="↩️ Отмена",
                    callback_data="delete_profile_no",
                ),
            ]
        ]
    )

def create_match_action_keyboard(profile_id):
    return InlineKeyboardMarkup(
        inline_keyboard=[
            [
                InlineKeyboardButton(
                    text="💬 Написать",
                    callback_data=f"chat_{profile_id}",
                ),
            ],
            [
                InlineKeyboardButton(
                    text="💞 Мои мэтчи",
                    callback_data="my_matches",
                ),
            ],
            [
                InlineKeyboardButton(
                    text="💔 Удалить мэтч",
                    callback_data=f"unmatch_{profile_id}",
                ),
            ],
            [
                InlineKeyboardButton(
                    text="🚫 Заблокировать",
                    callback_data=f"block_{profile_id}",
                ),
                InlineKeyboardButton(
                    text="⚠️ Пожаловаться",
                    callback_data=f"report_{profile_id}",
                ),
            ],
        ]
    )

def create_unmatch_confirm_keyboard(profile_id):
    return InlineKeyboardMarkup(
        inline_keyboard=[
            [
                InlineKeyboardButton(
                    text="💔 Да, удалить мэтч",
                    callback_data=f"confirm_unmatch_{profile_id}",
                ),
                InlineKeyboardButton(
                    text="↩️ Отмена",
                    callback_data=f"cancel_unmatch_{profile_id}",
                ),
            ]
        ]
    )

def create_block_confirm_keyboard(profile_id):
    return InlineKeyboardMarkup(
        inline_keyboard=[
            [
                InlineKeyboardButton(
                    text="🚫 Да, заблокировать",
                    callback_data=f"confirm_block_{profile_id}",
                ),
                InlineKeyboardButton(
                    text="↩️ Отмена",
                    callback_data=f"cancel_block_{profile_id}",
                ),
            ]
        ]
    )

# ==========================================
# /START
# ==========================================

@dp.message(CommandStart())
async def start_handler(
    message: Message,
    state: FSMContext,
):
    user = get_user(message.from_user.id)
    await state.clear()
    if user:
        await message.answer(
            f"С возвращением, {user['name']}! ❤️\n\n"
            "Твоя анкета уже существует.",
            reply_markup=main_keyboard,
        )
        return
    target, keyboard = create_captcha()
    await state.set_state(Registration.captcha)
    await state.update_data(captcha_target=target)
    await message.answer(
        "Привет! 👋\n\n"
        "Добро пожаловать в наш бот знакомств ❤️\n\n"
        "Перед созданием анкеты нужно пройти "
        "небольшую проверку.\n\n"
        f"🤖 Нажми кнопку с символом {target}",
        reply_markup=keyboard,
    )

# ==========================================
# КАПЧА
# ==========================================

@dp.message(Registration.captcha)
async def captcha_handler(
    message: Message,
    state: FSMContext,
):
    data = await state.get_data()
    target = data.get("captcha_target")
    if not target:
        target, keyboard = create_captcha()
        await state.update_data(captcha_target=target)
        await message.answer(
            "🤖 Давай попробуем ещё раз.\n\n"
            f"Нажми кнопку с символом {target}",
            reply_markup=keyboard,
        )
        return
    if message.text != target:
        target, keyboard = create_captcha()
        await state.update_data(captcha_target=target)
        await message.answer(
            "❌ Неверно.\n\n"
            "Пройди проверку ещё раз.\n\n"
            f"Нажми кнопку с символом {target}",
            reply_markup=keyboard,
        )
        return
    await state.update_data(captcha_passed=True)
    await state.set_state(Registration.name)
    await message.answer(
        "✅ Проверка пройдена!\n\n"
        "Теперь создадим твою анкету ❤️\n\n"
        "Как тебя зовут?",
        reply_markup=ReplyKeyboardRemove(),
    )

# ==========================================
# РЕГИСТРАЦИЯ — ИМЯ
# ==========================================

@dp.message(Registration.name)
async def registration_name(
    message: Message,
    state: FSMContext,
):
    if not message.text:
        await message.answer("Напиши своё имя текстом.")
        return
    name = message.text.strip()
    if len(name) < 2:
        await message.answer(
            "Имя слишком короткое.\n"
            "Напиши ещё раз."
        )
        return
    await state.update_data(name=name)
    await state.set_state(Registration.age)
    await message.answer(
        "Сколько тебе лет?\n\n"
        "Напиши число от 18 до 100."
    )

# ==========================================
# РЕГИСТРАЦИЯ — ВОЗРАСТ
# ==========================================

@dp.message(Registration.age)
async def registration_age(
    message: Message,
    state: FSMContext,
):
    if not message.text:
        await message.answer(
            "Напиши возраст числом.\n"
            "Например: 24"
        )
        return
    try:
        age = int(message.text)
    except ValueError:
        await message.answer(
            "Нужно написать число.\n"
            "Например: 24"
        )
        return
    if age < 18 or age > 100:
        await message.answer("Возраст должен быть от 18 до 100 лет.")
        return
    await state.update_data(age=age)
    await state.set_state(Registration.gender)
    await message.answer(
        "Укажи свой пол:",
        reply_markup=gender_keyboard,
    )

# ==========================================
# РЕГИСТРАЦИЯ — ПОЛ
# ==========================================

@dp.message(Registration.gender)
async def registration_gender(
    message: Message,
    state: FSMContext,
):
    if message.text not in ["👨 Парень", "👩 Девушка"]:
        await message.answer(
            "Выбери вариант кнопкой ниже.",
            reply_markup=gender_keyboard,
        )
        return
    if message.text == "👨 Парень":
        gender = "male"
    else:
        gender = "female"
    await state.update_data(gender=gender)
    await state.set_state(Registration.city)
    await message.answer(
        "В каком городе ты живёшь?\n\n"
        "Напиши название города."
    )

# ==========================================
# РЕГИСТРАЦИЯ — ГОРОД
# ==========================================

@dp.message(Registration.city)
async def registration_city(
    message: Message,
    state: FSMContext,
):
    if not message.text:
        await message.answer("Напиши название города.")
        return
    city = message.text.strip()
    if len(city) < 2:
        await message.answer(
            "Название города слишком короткое.\n"
            "Напиши ещё раз."
        )
        return
    await state.update_data(city=city)
    await state.set_state(Registration.search_gender)
    await message.answer(
        "Кого ты хочешь найти? ❤️",
        reply_markup=search_gender_keyboard,
    )

# ==========================================
# РЕГИСТРАЦИЯ — КОГО ИЩЕМ
# ==========================================

@dp.message(Registration.search_gender)
async def registration_search_gender(
    message: Message,
    state: FSMContext,
):
    options = {
        "👨 Парни": "male",
        "👩 Девушки": "female",
        "❤️ Все": "all",
    }
    if message.text not in options:
        await message.answer(
            "Выбери вариант кнопкой.",
            reply_markup=search_gender_keyboard,
        )
        return
    search_gender = options[message.text]
    await state.update_data(search_gender=search_gender)
    await state.set_state(Registration.search_age_min)
    await message.answer(
        "От какого возраста искать?\n\n"
        "Например: 18"
    )

# ==========================================
# РЕГИСТРАЦИЯ — МИНИМАЛЬНЫЙ ВОЗРАСТ
# ==========================================

@dp.message(Registration.search_age_min)
async def registration_search_age_min(
    message: Message,
    state: FSMContext,
):
    if not message.text:
        await message.answer(
            "Напиши возраст числом.\n"
            "Например: 18"
        )
        return
    try:
        age_min = int(message.text)
    except ValueError:
        await message.answer(
            "Напиши возраст числом.\n"
            "Например: 18"
        )
        return
    if age_min < 18 or age_min > 100:
        await message.answer("Возраст должен быть от 18 до 100.")
        return
    await state.update_data(search_age_min=age_min)
    await state.set_state(Registration.search_age_max)
    await message.answer(
        "До какого возраста искать?\n\n"
        "Например: 30"
    )

# ==========================================
# РЕГИСТРАЦИЯ — МАКСИМАЛЬНЫЙ ВОЗРАСТ
# ==========================================

@dp.message(Registration.search_age_max)
async def registration_search_age_max(
    message: Message,
    state: FSMContext,
):
    if not message.text:
        await message.answer(
            "Напиши возраст числом.\n"
            "Например: 30"
        )
        return
    try:
        age_max = int(message.text)
    except ValueError:
        await message.answer(
            "Напиши возраст числом.\n"
            "Например: 30"
        )
        return
    data = await state.get_data()
    if age_max < 18 or age_max > 100:
        await message.answer("Возраст должен быть от 18 до 100.")
        return
    age_min = data.get("search_age_min")
    if not isinstance(age_min, int):
        await state.clear()
        await message.answer(
            "Потерялись данные регистрации.\n\n"
            "Напиши /start, чтобы начать создание анкеты заново.",
            reply_markup=ReplyKeyboardRemove(),
        )
        return
    if age_max < age_min:
        await message.answer(
            "Максимальный возраст не может быть "
            "меньше минимального."
        )
        return
    await state.update_data(search_age_max=age_max)
    await state.set_state(Registration.description)
    await message.answer(
        "📝 Расскажи немного о себе.\n\n"
        "Напиши несколько слов о себе, своих интересах или том, "
        "кого хочешь встретить.\n\n"
        "Можно написать «Пропустить», если не хочешь заполнять описание."
    )

# ==========================================
# РЕГИСТРАЦИЯ — ОПИСАНИЕ
# ==========================================

@dp.message(Registration.description)
async def registration_description(
    message: Message,
    state: FSMContext,
):
    description = (message.text or "").strip()
    if description.lower() == "пропустить":
        description = ""
    elif len(description) > 1000:
        await message.answer("Описание слишком длинное. Максимум — 1000 символов.")
        return
    await state.update_data(description=description)
    await state.update_data(profile_tags=[])
    await state.set_state(Registration.profile_tags)
    await message.answer(
        "🏷 Выбери интересы для анкеты — не больше 7.\n"
        "Открой категорию, отметь подходящие теги и нажми «Готово».\n"
        "Этот шаг можно пропустить.",
        reply_markup=registration_tag_categories_keyboard(),
    )


def registration_tag_categories_keyboard():
    rows = []
    for index in range(0, len(PROFILE_TAG_CATEGORIES), 2):
        row = [
            InlineKeyboardButton(
                text=PROFILE_TAG_CATEGORIES[index]["name"],
                callback_data=f"reg_tag_category:{index}",
            )
        ]
        if index + 1 < len(PROFILE_TAG_CATEGORIES):
            row.append(
                InlineKeyboardButton(
                    text=PROFILE_TAG_CATEGORIES[index + 1]["name"],
                    callback_data=f"reg_tag_category:{index + 1}",
                )
            )
        rows.append(row)
    rows.append([
        InlineKeyboardButton(
            text="Пропустить и продолжить →",
            callback_data="reg_tag_done",
        )
    ])
    return InlineKeyboardMarkup(inline_keyboard=rows)


def registration_tag_category_keyboard(category_index, selected_tags):
    category = PROFILE_TAG_CATEGORIES[category_index]
    rows = []
    for index in range(0, len(category["tags"]), 2):
        row = []
        for tag_index in range(index, min(index + 2, len(category["tags"]))):
            tag_id = f"{category['id']}:{tag_index}"
            selected = tag_id in selected_tags
            row.append(
                InlineKeyboardButton(
                    text=f"{'✓ ' if selected else ''}{category['tags'][tag_index]}",
                    callback_data=f"reg_tag:{category_index}:{tag_index}",
                )
            )
        rows.append(row)
    rows.append([
        InlineKeyboardButton(
            text="‹ Категории",
            callback_data="reg_tag_categories",
        ),
        InlineKeyboardButton(
            text=f"Готово ({len(selected_tags)}/7)",
            callback_data="reg_tag_done",
        ),
    ])
    return InlineKeyboardMarkup(inline_keyboard=rows)


@dp.callback_query(lambda callback: callback.data.startswith("reg_tag_category:"))
async def registration_tag_category(callback: CallbackQuery, state: FSMContext):
    if await state.get_state() != Registration.profile_tags.state:
        await callback.answer("Этот шаг регистрации уже завершён.")
        return
    try:
        category_index = int(callback.data.split(":", 1)[1])
        if not 0 <= category_index < len(PROFILE_TAG_CATEGORIES):
            raise ValueError
        category = PROFILE_TAG_CATEGORIES[category_index]
    except (ValueError, IndexError):
        await callback.answer("Категория не найдена.")
        return
    data = await state.get_data()
    await callback.message.edit_text(
        f"🏷 {category['name']}\nВыбрано: {len(data.get('profile_tags', []))}/7",
        reply_markup=registration_tag_category_keyboard(
            category_index,
            data.get("profile_tags", []),
        ),
    )
    await callback.answer()


@dp.callback_query(lambda callback: callback.data.startswith("reg_tag:"))
async def registration_tag_toggle(callback: CallbackQuery, state: FSMContext):
    if await state.get_state() != Registration.profile_tags.state:
        await callback.answer("Этот шаг регистрации уже завершён.")
        return
    try:
        _, category_text, tag_text = callback.data.split(":")
        category_index = int(category_text)
        tag_index = int(tag_text)
        if not 0 <= category_index < len(PROFILE_TAG_CATEGORIES):
            raise ValueError
        category = PROFILE_TAG_CATEGORIES[category_index]
        if not 0 <= tag_index < len(category["tags"]):
            raise ValueError
    except (ValueError, IndexError):
        await callback.answer("Тег не найден.")
        return
    tag_id = f"{category['id']}:{tag_index}"
    data = await state.get_data()
    selected_tags = list(data.get("profile_tags", []))
    if tag_id in selected_tags:
        selected_tags.remove(tag_id)
    elif len(selected_tags) >= 7:
        await callback.answer("Можно выбрать не больше 7 тегов.", show_alert=True)
        return
    else:
        selected_tags.append(tag_id)
    await state.update_data(profile_tags=selected_tags)
    await callback.message.edit_reply_markup(
        reply_markup=registration_tag_category_keyboard(
            category_index,
            selected_tags,
        )
    )
    await callback.answer()


@dp.callback_query(lambda callback: callback.data == "reg_tag_categories")
async def registration_tag_categories(callback: CallbackQuery, state: FSMContext):
    if await state.get_state() != Registration.profile_tags.state:
        await callback.answer("Этот шаг регистрации уже завершён.")
        return
    await callback.message.edit_text(
        "🏷 Выбери категорию интересов.\n"
        "Можно выбрать до 7 тегов всего.",
        reply_markup=registration_tag_categories_keyboard(),
    )
    await callback.answer()


@dp.callback_query(lambda callback: callback.data == "reg_tag_done")
async def registration_tag_done(callback: CallbackQuery, state: FSMContext):
    if await state.get_state() != Registration.profile_tags.state:
        await callback.answer("Этот шаг регистрации уже завершён.")
        return
    await state.set_state(Registration.photo)
    await callback.message.edit_text(
        "📸 Теперь отправь от 1 до 3 фотографий.\n\n"
        "После этого напиши «Готово». Лучше отправлять обычные фотографии через Telegram, а не файлы."
    )
    await callback.answer()

# ==========================================
# РЕГИСТРАЦИЯ — ФОТО
# ==========================================

@dp.message(Registration.photo)
async def registration_photo(
    message: Message,
    state: FSMContext,
):
    data = await state.get_data()
    required_fields = (
        "name",
        "age",
        "gender",
        "city",
        "search_gender",
        "search_age_min",
        "search_age_max",
        "description",
    )
    if any(field not in data for field in required_fields):
        await state.clear()
        await message.answer(
            "Потерялись данные регистрации, поэтому анкету не удалось сохранить.\n\n"
            "Напиши /start, чтобы начать создание анкеты заново.",
            reply_markup=ReplyKeyboardRemove(),
        )
        return
    photo_file_ids = data.get("photo_file_ids", [])
    if message.photo:
        photo_file_ids = [*photo_file_ids, message.photo[-1].file_id][:3]
        await state.update_data(photo_file_ids=photo_file_ids)
        if len(photo_file_ids) < 3:
            await message.answer(
                f"Фото добавлено ({len(photo_file_ids)}/3).\n\n"
                "Можешь отправить ещё фото или напиши «Готово», чтобы сохранить анкету."
            )
            return
    elif (message.text or "").strip().casefold() != "готово":
        await message.answer(
            "📸 Отправь фотографию или напиши «Готово» после загрузки фото."
        )
        return
    if not photo_file_ids:
        await message.answer("Отправь хотя бы одну фотографию.")
        return
    photo_file_id = photo_file_ids[0]
    create_user(
        telegram_id=message.from_user.id,
        name=data["name"],
        age=data["age"],
        gender=data["gender"],
        city=data["city"],
        search_gender=data["search_gender"],
        search_age_min=data["search_age_min"],
        search_age_max=data["search_age_max"],
        photo_file_id=photo_file_id,
        description=data["description"],
        photo_file_ids=photo_file_ids,
        profile_tags=data.get("profile_tags", []),
    )
    await state.clear()
    await message.answer(
        "🎉 Анкета создана!\n\n"
        f"👤 {data['name']}\n"
        f"🎂 {data['age']} лет\n"
        f"📍 {data['city']}\n\n"
        "Теперь можно начинать знакомиться ❤️",
        reply_markup=main_keyboard,
    )

# ==========================================
# ЗНАКОМСТВА
# ==========================================

@dp.message(Command("furry"))
@dp.message(lambda message: (message.text or "").strip().casefold() == "фурри")
async def choose_furry_badge(message: Message):
    if not get_user(message.from_user.id):
        await message.answer("Сначала создай анкету через /start.")
        return
    badge_buttons = [
        InlineKeyboardButton(
            text=f"{badge['emoji']} {badge['name']}",
            callback_data=f"furry_badge:{badge_id}",
        )
        for badge_id, badge in FURRY_BADGES.items()
    ]
    keyboard = InlineKeyboardMarkup(
        inline_keyboard=[
            badge_buttons[index:index + 2]
            for index in range(0, len(badge_buttons), 2)
        ]
    )
    badge_list = "\n".join(
        f"{badge['emoji']} {badge['name']}"
        for badge in FURRY_BADGES.values()
    )
    await message.answer(
        "Привет! Выбери звериный значок для своего ника в приложении:\n\n"
        f"{badge_list}\n\n"
        "Ты сможешь поменять его, снова отправив /furry.",
        reply_markup=keyboard,
    )


@dp.callback_query(
    lambda callback: (callback.data or "").startswith("furry_badge:")
)
async def select_furry_badge(callback: CallbackQuery):
    badge_id = callback.data.removeprefix("furry_badge:")
    badge = FURRY_BADGES.get(badge_id)
    if not badge:
        await callback.answer("Неизвестный значок.", show_alert=True)
        return
    if not get_user(callback.from_user.id):
        await callback.answer(
            "Сначала создай анкету через /start.",
            show_alert=True,
        )
        return
    if not update_furry_badge(callback.from_user.id, badge_id):
        await callback.answer(
            "Не удалось найти анкету. Создай её через /start.",
            show_alert=True,
        )
        return
    await callback.answer(f"Выбран значок: {badge['name']}!")
    if callback.message:
        await callback.message.edit_text(
            f"🎉 Ты выбрал значок {badge['emoji']} {badge['name']}!\n"
            "Он появится рядом с твоим именем в приложении."
        )


@dp.message(
    lambda message: message.text == "💘 Знакомства"
)
async def start_dating(message: Message):
    user = get_user(message.from_user.id)
    if not user:
        await message.answer(
            "Сначала нужно создать анкету.\n\n"
            "Напиши /start"
        )
        return
    await show_next_profile(message, user)

async def show_next_profile(message: Message, user):
    profile = get_next_profile(
        telegram_id=user["telegram_id"],
        city=user["city"],
        search_gender=user["search_gender"],
        age_min=user["search_age_min"],
        age_max=user["search_age_max"],
    )
    if not profile:
        await message.answer(
            "😔 Подходящих анкет больше нет.\n\n"
            "Попробуй изменить настройки поиска."
        )
        return
    add_view(
        viewer_id=user["telegram_id"],
        viewed_id=profile["telegram_id"],
    )
    await send_profile_card(message, profile)

async def send_profile_card(message: Message, profile):
    caption = (
        "💘 Новая анкета!\n\n"
        f"👤 {profile['name']}\n"
        f"🎂 {profile['age']} лет\n"
        f"📍 {profile['city']}"
    )

    if profile["description"]:
        caption += f"\n\n📝 {profile['description']}"
    keyboard = create_profile_keyboard(profile["telegram_id"])
    if profile["photo_file_id"]:
        await message.answer_photo(
            photo=profile["photo_file_id"],
            caption=limit_caption(caption),
            reply_markup=keyboard,
        )
    else:
        await message.answer(caption, reply_markup=keyboard)

# ==========================================
# ВХОДЯЩИЕ ЛАЙКИ И ВОЗВРАТ АНКЕТЫ
# ==========================================

async def show_next_incoming_like(message: Message, user_id):
    incoming_likes = get_incoming_likes(user_id)
    if not incoming_likes:
        await message.answer(
            "❤️ Новых лайков пока нет.\n\n"
            "Когда кто-нибудь тебя лайкнет, анкета появится здесь.",
            reply_markup=main_keyboard,
        )
        return
    profile = incoming_likes[0]
    caption = (
        "❤️ Тебе поставили лайк!\n\n"
        f"👤 {profile['name']}\n"
        f"🎂 {profile['age']} лет\n"
        f"📍 {profile['city']}"
    )
    if profile["description"]:
        caption += f"\n\n📝 {profile['description']}"
    if profile["like_message"]:
        caption += f"\n\n💌 Сообщение для тебя: {profile['like_message']}"
    keyboard = create_like_back_keyboard(profile["telegram_id"])
    if profile["photo_file_id"]:
        await message.answer_photo(
            photo=profile["photo_file_id"],
            caption=limit_caption(caption),
            reply_markup=keyboard,
        )
    else:
        await message.answer(caption, reply_markup=keyboard)

@dp.message(lambda message: message.text == "❤️ Кто меня лайкнул")
async def incoming_likes(message: Message):
    if not get_user(message.from_user.id):
        await message.answer("Сначала создай анкету через /start.")
        return
    await show_next_incoming_like(message, message.from_user.id)

@dp.message(lambda message: message.text == "↩️ Вернуть анкету")
async def undo_skip(message: Message):
    user = get_user(message.from_user.id)
    if not user:
        await message.answer("Сначала создай анкету через /start.")
        return
    profile_id = undo_last_skip(message.from_user.id)
    if not profile_id:
        await message.answer("Пока нечего возвращать — ты ещё не пропускал анкеты.")
        return
    profile = get_user(profile_id)
    if not profile or is_blocked(message.from_user.id, profile_id):
        await message.answer(
            "Эту анкету уже нельзя показать. Продолжай знакомиться!",
            reply_markup=main_keyboard,
        )
        return
    await send_profile_card(message, profile)

@dp.message(lambda message: message.text == "🔄 Показать анкеты заново")
async def reset_profile_queue(message: Message):
    user = get_user(message.from_user.id)
    if not user:
        await message.answer("Сначала создай анкету через /start.")
        return
    reset_views(message.from_user.id)
    await message.answer("🔄 История просмотров очищена. Показываю анкеты заново.")
    await show_next_profile(message, user)

# ==========================================
# ПРОПУСТИТЬ АНКЕТУ
# ==========================================

@dp.callback_query(
    lambda callback: (
        callback.data.startswith("skip_")
        and not callback.data.startswith("skip_like_")
    )
)
async def skip_profile(callback: CallbackQuery):
    await callback.answer("Анкета пропущена ❌")
    try:
        await callback.message.edit_reply_markup(reply_markup=None)
    except Exception:
        pass
    user = get_user(callback.from_user.id)
    if not user:
        return
    try:
        skipped_id = int(callback.data.replace("skip_", ""))
    except ValueError:
        await callback.message.answer("Ошибка анкеты.")
        return
    if skipped_id == user["telegram_id"] or not get_user(skipped_id):
        await callback.message.answer("Анкета больше недоступна.")
        return
    add_skip(user["telegram_id"], skipped_id)
    await show_next_profile(callback.message, user)

# ==========================================
# ЛАЙКНУТЬ В ОТВЕТ
# ==========================================

@dp.callback_query(
    lambda callback: callback.data.startswith("like_message_")
)
async def start_like_message(callback: CallbackQuery, state: FSMContext):
    try:
        profile_id = int(callback.data.replace("like_message_", ""))
    except ValueError:
        await callback.answer("Ошибка анкеты.")
        return
    user = get_user(callback.from_user.id)
    if not user or not get_user(profile_id):
        await callback.answer("Анкета больше недоступна.")
        return
    if not has_like(profile_id, user["telegram_id"]):
        await callback.answer("Этот лайк уже недоступен.")
        return
    await state.clear()
    await state.update_data(like_target_id=profile_id)
    await state.set_state(LikeMessageState.waiting)
    await callback.answer()
    await callback.message.answer(
        "Напиши одно сообщение для этого человека — оно придёт вместе "
        "с уведомлением о лайке.\n\n"
        "До 500 символов. Чтобы отменить, напиши «Отмена».",
    )

@dp.message(LikeMessageState.waiting)
async def send_like_message(message: Message, state: FSMContext):
    if not message.text:
        await message.answer("Напиши сообщение текстом или «Отмена».")
        return
    text = message.text.strip()
    if text.casefold() == "отмена":
        await state.clear()
        await message.answer("Отправка сообщения к лайку отменена.")
        return
    if not text or len(text) > 500:
        await message.answer("Сообщение должно содержать от 1 до 500 символов.")
        return
    data = await state.get_data()
    profile_id = data.get("like_target_id")
    user = get_user(message.from_user.id)
    profile = get_user(profile_id) if profile_id else None
    if (
        not user
        or not profile
        or not has_like(profile_id, user["telegram_id"])
        or is_blocked(user["telegram_id"], profile_id)
    ):
        await state.clear()
        await message.answer("Этот лайк больше недоступен.")
        return
    add_like(user["telegram_id"], profile_id, text)
    await state.clear()
    if is_mutual_like(user["telegram_id"], profile_id):
        new_match = create_match(user["telegram_id"], profile_id)
        await message.answer(
            f"💘 Мэтч с {profile['name']}! Сообщение отправлено.",
            reply_markup=create_match_action_keyboard(profile_id),
        )
        if new_match and profile["notify_matches"]:
            try:
                await bot.send_message(
                    profile_id,
                    f"💘 МЭТЧ!\n\nТы понравился(ась) "
                    f"{user['name']}! ❤️\n\nТеперь можно начать общаться.",
                    reply_markup=create_match_action_keyboard(
                        user["telegram_id"]
                    ),
                )
            except TelegramAPIError:
                logging.exception("Failed to notify user about like-message match")
        return
    await message.answer("❤️ Лайк с сообщением отправлен!")
    if profile["notify_likes"]:
        caption = (
            "❤️ Тебе поставили лайк!\n\n"
            f"👤 {user['name']}\n"
            f"🎂 {user['age']} лет\n"
            f"📍 {user['city']}"
        )
        if user["description"]:
            caption += f"\n\n📝 {user['description']}"
        caption += f"\n\n💌 Сообщение для тебя: {text}"
        caption += "\n\nХочешь поставить лайк в ответ?"
        try:
            if user["photo_file_id"]:
                await bot.send_photo(
                    profile_id,
                    user["photo_file_id"],
                    caption=limit_caption(caption),
                    reply_markup=create_like_back_keyboard(user["telegram_id"]),
                )
            else:
                await bot.send_message(
                    profile_id,
                    caption,
                    reply_markup=create_like_back_keyboard(user["telegram_id"]),
                )
        except TelegramAPIError:
            logging.exception("Failed to notify user about like with message")

@dp.callback_query(
    lambda callback: callback.data.startswith("like_back_")
)
async def like_back(callback: CallbackQuery):
    try:
        profile_id = int(callback.data.replace("like_back_", ""))
    except ValueError:
        await callback.answer("Ошибка анкеты.")
        return
    user = get_user(callback.from_user.id)
    if not user:
        await callback.answer("Сначала создай анкету.")
        return
    profile = get_user(profile_id)
    if not profile:
        await callback.answer("Эта анкета больше недоступна.")
        return
    if is_blocked(user["telegram_id"], profile_id):
        await callback.answer("Этот пользователь недоступен.")
        return
    if profile_id == user["telegram_id"]:
        await callback.answer("Нельзя лайкнуть самого себя 😄")
        return
    # Проверяем, что этот пользователь
    # действительно ранее поставил нам лайк.
    if not has_like(profile_id, user["telegram_id"]):
        await callback.answer("Этот лайк уже недоступен.")
        return
    add_like(
        from_user=user["telegram_id"],
        to_user=profile_id,
    )
    new_match = create_match(
        user_one=user["telegram_id"],
        user_two=profile_id,
    )
    try:
        await callback.message.edit_reply_markup(reply_markup=None)
    except Exception:
        pass
    await callback.answer("💘 Взаимная симпатия!")
    await callback.message.answer(
        "💘 МЭТЧ!\n\n"
        f"Вы понравились друг другу с "
        f"{profile['name']}! ❤️\n\n"
        "Теперь можно начать общаться.",
        reply_markup=create_match_action_keyboard(profile_id),
    )
    # Уведомляем второго пользователя только
    # при создании нового мэтча.
    if new_match and profile["notify_matches"]:
        try:
            match_text = (
                "💘 МЭТЧ!\n\n"
                f"Ты понравился(ась) "
                f"{user['name']}! ❤️\n\n"
                "Вы понравились друг другу.\n"
                "Теперь можно начать общаться."
            )
            if user["photo_file_id"]:
                await bot.send_photo(
                    chat_id=profile_id,
                    photo=user["photo_file_id"],
                    caption=limit_caption(match_text),
                    reply_markup=create_match_action_keyboard(
                        user["telegram_id"]
                    ),
                )
            else:
                await bot.send_message(
                    chat_id=profile_id,
                    text=match_text,
                    reply_markup=create_match_action_keyboard(
                        user["telegram_id"]
                    ),
                )
        except Exception:
            pass
    await show_next_incoming_like(callback.message, user["telegram_id"])

# ==========================================
# ПРОПУСТИТЬ ПОЛУЧЕННЫЙ ЛАЙК
# ==========================================

@dp.callback_query(
    lambda callback: callback.data.startswith("skip_like_")
)
async def skip_received_like(callback: CallbackQuery):
    try:
        profile_id = int(callback.data.replace("skip_like_", ""))
    except ValueError:
        await callback.answer("Ошибка анкеты.")
        return
    user = get_user(callback.from_user.id)
    if not user or not has_like(profile_id, user["telegram_id"]):
        await callback.answer("Этот лайк уже недоступен.")
        return
    remove_like(profile_id, user["telegram_id"])
    try:
        await callback.message.edit_reply_markup(reply_markup=None)
    except Exception:
        pass
    await callback.answer("Лайк пропущен ❌")
    await show_next_incoming_like(callback.message, callback.from_user.id)

# ==========================================
# ЛАЙК
# ==========================================

@dp.callback_query(
    lambda callback: (
        callback.data.startswith("like_")
        and not callback.data.startswith("like_back_")
    )
)
async def like_profile(callback: CallbackQuery):
    try:
        profile_id = int(callback.data.replace("like_", ""))
    except ValueError:
        await callback.answer("Ошибка анкеты.")
        return
    user = get_user(callback.from_user.id)
    if not user:
        await callback.answer("Сначала создай анкету.")
        return
    profile = get_user(profile_id)
    if not profile:
        await callback.answer("Эта анкета больше недоступна.")
        return
    if profile_id == user["telegram_id"]:
        await callback.answer("Нельзя лайкнуть самого себя 😄")
        return
    if is_blocked(user["telegram_id"], profile_id):
        await callback.answer("Этот пользователь недоступен.")
        return
    # --------------------------------------
    # ДОБАВЛЯЕМ ЛАЙК
    # --------------------------------------
    new_like = add_like(
        from_user=user["telegram_id"],
        to_user=profile_id,
    )
    # --------------------------------------
    # ПРОВЕРЯЕМ ВЗАИМНЫЙ ЛАЙК
    # --------------------------------------
    mutual = is_mutual_like(
        user_id=user["telegram_id"],
        other_user_id=profile_id,
    )
    try:
        await callback.message.edit_reply_markup(reply_markup=None)
    except Exception:
        pass
    # ======================================
    # ЕСЛИ МЭТЧ
    # ======================================
    if mutual:
        new_match = create_match(
            user_one=user["telegram_id"],
            user_two=profile_id,
        )
        await callback.answer("💘 Взаимная симпатия!")
        await callback.message.answer(
            "💘 МЭТЧ!\n\n"
            f"Вы понравились друг другу с "
            f"{profile['name']}! ❤️\n\n"
            "Теперь можно начать общаться.",
            reply_markup=create_match_action_keyboard(profile_id),
        )
        # ----------------------------------
        # УВЕДОМЛЯЕМ ВТОРОГО ПОЛЬЗОВАТЕЛЯ
        # ----------------------------------
        if new_match and profile["notify_matches"]:
            try:
                match_text = (
                    "💘 МЭТЧ!\n\n"
                    f"Ты понравился(ась) "
                    f"{user['name']}! ❤️\n\n"
                    "Вы понравились друг другу.\n"
                    "Теперь можно начать общаться."
                )
                if user["photo_file_id"]:
                    await bot.send_photo(
                        chat_id=profile_id,
                        photo=user["photo_file_id"],
                        caption=limit_caption(match_text),
                        reply_markup=create_match_action_keyboard(
                            user["telegram_id"]
                        ),
                    )
                else:
                    await bot.send_message(
                        chat_id=profile_id,
                        text=match_text,
                        reply_markup=create_match_action_keyboard(
                            user["telegram_id"]
                        ),
                    )
            except Exception:
                pass
    # ======================================
    # ОБЫЧНЫЙ ЛАЙК
    # ======================================
    else:
        await callback.answer("Лайк отправлен ❤️")
        await callback.message.answer("❤️ Лайк отправлен!")
        # ----------------------------------
        # УВЕДОМЛЯЕМ ПОЛУЧАТЕЛЯ ЛАЙКА
        # ----------------------------------
        if new_like and profile["notify_likes"]:
            try:
                like_caption = (
                    "❤️ Тебе поставили лайк!\n\n"
                    f"👤 {user['name']}\n"
                    f"🎂 {user['age']} лет\n"
                    f"📍 {user['city']}"
                )
                if user["description"]:
                    like_caption += f"\n\n📝 {user['description']}"
                like_caption += "\n\nХочешь поставить лайк в ответ?"
                like_keyboard = create_like_back_keyboard(
                    user["telegram_id"]
                )
                if user["photo_file_id"]:
                    await bot.send_photo(
                        chat_id=profile_id,
                        photo=user["photo_file_id"],
                        caption=limit_caption(like_caption),
                        reply_markup=like_keyboard,
                    )
                else:
                    await bot.send_message(
                        chat_id=profile_id,
                        text=like_caption,
                        reply_markup=like_keyboard,
                    )
            except Exception:
                pass
    # --------------------------------------
    # ПОКАЗЫВАЕМ СЛЕДУЮЩУЮ АНКЕТУ
    # --------------------------------------
    await show_next_profile(callback.message, user)

# ==========================================
# ЖАЛОБЫ, БЛОКИРОВКИ И УДАЛЕНИЕ МЭТЧА
# ==========================================

@dp.callback_query(lambda callback: callback.data.startswith("block_"))
async def request_block(callback: CallbackQuery):
    try:
        profile_id = int(callback.data.replace("block_", ""))
    except ValueError:
        await callback.answer("Ошибка анкеты.")
        return
    if profile_id == callback.from_user.id or not get_user(profile_id):
        await callback.answer("Анкета недоступна.")
        return
    await callback.message.edit_reply_markup(
        reply_markup=create_block_confirm_keyboard(profile_id)
    )
    await callback.answer()

@dp.callback_query(lambda callback: callback.data.startswith("cancel_block_"))
async def cancel_block(callback: CallbackQuery):
    try:
        profile_id = int(callback.data.replace("cancel_block_", ""))
    except ValueError:
        await callback.answer("Ошибка анкеты.")
        return
    await callback.message.edit_reply_markup(
        reply_markup=(
            create_match_action_keyboard(profile_id)
            if get_match(callback.from_user.id, profile_id)
            else create_profile_keyboard(profile_id)
        )
    )
    await callback.answer("Блокировка отменена")

@dp.callback_query(lambda callback: callback.data.startswith("confirm_block_"))
async def confirm_block(
    callback: CallbackQuery,
    state: FSMContext,
):
    try:
        profile_id = int(callback.data.replace("confirm_block_", ""))
    except ValueError:
        await callback.answer("Ошибка анкеты.")
        return
    if profile_id == callback.from_user.id or not get_user(profile_id):
        await callback.answer("Анкета недоступна.")
        return
    add_block(callback.from_user.id, profile_id)
    state_data = await state.get_data()
    if state_data.get("partner_id") == profile_id:
        await state.clear()
    await callback.message.edit_reply_markup(reply_markup=None)
    await callback.message.answer(
        "🚫 Пользователь заблокирован. Его анкеты и сообщения больше не будут доступны.",
        reply_markup=main_keyboard,
    )
    await callback.answer("Пользователь заблокирован")

@dp.callback_query(lambda callback: callback.data.startswith("report_"))
async def report_profile(callback: CallbackQuery):
    try:
        profile_id = int(callback.data.replace("report_", ""))
    except ValueError:
        await callback.answer("Ошибка анкеты.")
        return
    reporter = get_user(callback.from_user.id)
    reported = get_user(profile_id)
    if not reporter or not reported or profile_id == callback.from_user.id:
        await callback.answer("Анкета недоступна.")
        return
    reporter_id = reporter["telegram_id"]
    reported_id = reported["telegram_id"]
    add_report(reporter_id, reported_id)
    if is_report_notified(reporter_id, reported_id):
        await callback.answer("Ты уже отправлял жалобу на эту анкету.")
        return
    if not BOT_ADMIN_IDS:
        logging.error("BOT_ADMIN_ID is not configured; report stored without notification")
        await callback.answer("Жалоба сохранена, но администратор не настроен.")
        return
    report_text = (
        "⚠️ Жалоба на анкету\n\n"
        f"Отправитель ID {reporter['telegram_id']}: {reporter['name'][:100]}\n"
        f"Анкета ID {reported['telegram_id']}: {reported['name'][:100]}"
    )
    failed_admin_ids = []
    for admin_id in sorted(BOT_ADMIN_IDS):
        try:
            await bot.send_message(admin_id, report_text)
        except TelegramAPIError:
            logging.exception(
                "Failed to notify admin %s about a user report",
                admin_id,
            )
            failed_admin_ids.append(admin_id)
    if failed_admin_ids:
        await callback.answer("Жалоба сохранена, но уведомить администратора не удалось.")
        return
    mark_report_notified(reporter_id, reported_id)
    await callback.answer("Жалоба отправлена модератору. Спасибо!")

@dp.callback_query(lambda callback: callback.data.startswith("unmatch_"))
async def request_unmatch(callback: CallbackQuery):
    try:
        other_user_id = int(callback.data.replace("unmatch_", ""))
    except ValueError:
        await callback.answer("Ошибка мэтча.")
        return
    if not get_match(callback.from_user.id, other_user_id):
        await callback.answer("Мэтч уже недоступен.")
        return
    await callback.message.edit_reply_markup(
        reply_markup=create_unmatch_confirm_keyboard(other_user_id)
    )
    await callback.answer()

@dp.callback_query(lambda callback: callback.data.startswith("cancel_unmatch_"))
async def cancel_unmatch(callback: CallbackQuery):
    try:
        other_user_id = int(callback.data.replace("cancel_unmatch_", ""))
    except ValueError:
        await callback.answer("Ошибка мэтча.")
        return
    profile = get_user(other_user_id)
    if not profile or not get_match(callback.from_user.id, other_user_id):
        await callback.answer("Мэтч уже недоступен.")
        return
    await callback.message.edit_reply_markup(
        reply_markup=create_match_action_keyboard(other_user_id)
    )
    await callback.answer("Отменено")

@dp.callback_query(lambda callback: callback.data.startswith("confirm_unmatch_"))
async def confirm_unmatch(
    callback: CallbackQuery,
    state: FSMContext,
):
    try:
        other_user_id = int(callback.data.replace("confirm_unmatch_", ""))
    except ValueError:
        await callback.answer("Ошибка мэтча.")
        return
    match = get_match(callback.from_user.id, other_user_id)
    if not match:
        await callback.answer("Мэтч уже недоступен.")
        return
    delete_match(callback.from_user.id, other_user_id)
    state_data = await state.get_data()
    if state_data.get("partner_id") == other_user_id:
        await state.clear()
    await callback.message.edit_reply_markup(reply_markup=None)
    await callback.message.answer(
        "💔 Мэтч удалён. История переписки удалена.",
        reply_markup=main_keyboard,
    )
    try:
        await bot.send_message(
            other_user_id,
            "💔 Ваш мэтч был удалён. История переписки больше недоступна.",
        )
    except TelegramAPIError:
        logging.exception("Failed to notify user about removed match")
    await callback.answer("Мэтч удалён")

# ==========================================
# МОИ МЭТЧИ
# ==========================================

@dp.message(
    lambda message: message.text == "💞 Мои мэтчи"
)
async def my_matches(message: Message):
    user = get_user(message.from_user.id)
    if not user:
        await message.answer(
            "Сначала создай анкету.\n\n"
            "Напиши /start"
        )
        return
    matches = get_matches(message.from_user.id)
    if not matches:
        await message.answer(
            "💞 Пока мэтчей нет.\n\n"
            "Продолжай знакомиться — "
            "здесь появятся люди, которым "
            "ты тоже понравился ❤️",
            reply_markup=main_keyboard,
        )
        return
    await message.answer(
        "💞 Твои мэтчи\n\n"
        "Выбери человека, с которым хочешь "
        "пообщаться:"
    )
    for match in matches:
        unread_label = (
            f" · {match['unread_count']} новых"
            if match["unread_count"]
            else ""
        )
        keyboard = InlineKeyboardMarkup(
            inline_keyboard=[
                [
                    InlineKeyboardButton(
                        text=(
                            f"💬 {match['name']}, {match['age']}"
                            f"{unread_label}"
                        ),
                        callback_data=(
                            f"chat_{match['other_user_id']}"
                        ),
                    )
                ],
                [
                    InlineKeyboardButton(
                        text="💔 Удалить мэтч",
                        callback_data=f"unmatch_{match['other_user_id']}",
                    ),
                    InlineKeyboardButton(
                        text="🚫 Заблокировать",
                        callback_data=f"block_{match['other_user_id']}",
                    ),
                ],
                [
                    InlineKeyboardButton(
                        text="⚠️ Пожаловаться",
                        callback_data=f"report_{match['other_user_id']}",
                    )
                ],
            ]
        )
        if match["photo_file_id"]:
            await message.answer_photo(
                photo=match["photo_file_id"],
                caption=(
                    f"💘 {match['name']}\n"
                    f"🎂 {match['age']} лет\n"
                    f"📍 {match['city']}"
                ),
                reply_markup=keyboard,
            )
        else:
            await message.answer(
                (
                    f"💘 {match['name']}\n"
                    f"🎂 {match['age']} лет\n"
                    f"📍 {match['city']}"
                ),
                reply_markup=keyboard,
            )

# ==========================================
# ОТКРЫТЬ ЧАТ
# ==========================================

@dp.callback_query(
    lambda callback: callback.data.startswith("chat_")
)
async def open_chat(
    callback: CallbackQuery,
    state: FSMContext,
):
    try:
        other_user_id = int(callback.data.replace("chat_", ""))
    except ValueError:
        await callback.answer("Ошибка чата.")
        return
    current_user_id = callback.from_user.id
    if current_user_id == other_user_id:
        await callback.answer("Нельзя открыть чат с собой.")
        return
    current_user = get_user(current_user_id)
    other_user = get_user(other_user_id)
    if not current_user or not other_user:
        await callback.answer("Пользователь не найден.")
        return
    if is_blocked(current_user_id, other_user_id):
        await callback.answer("Этот пользователь недоступен.")
        return
    match = get_match(current_user_id, other_user_id)
    if not match:
        await callback.answer("У вас нет мэтча.")
        return
    await state.clear()
    await state.update_data(
        match_id=match["id"],
        partner_id=other_user_id,
        partner_name=other_user["name"],
    )
    await state.set_state(ChatState.chatting)
    await callback.answer()
    await callback.message.answer(
        f"💬 Чат с {other_user['name']}\n\n"
        "Пиши сообщение — я передам его "
        "твоему мэтчу.\n\n"
        "Чтобы выйти из чата, нажми "
        "«↩️ Выйти из чата».",
        reply_markup=chat_keyboard,
    )
    mark_messages_read(match["id"], current_user_id)
    history = get_messages(match["id"])
    if history:
        await callback.message.answer("📜 Последние сообщения:")
        for stored_message in history:
            sender_name = (
                current_user["name"]
                if stored_message["sender_id"] == current_user_id
                else other_user["name"]
            )
            if stored_message["media_type"] == "photo":
                content = "📷 Фото"
            elif stored_message["media_type"] == "audio":
                content = "🎧 Аудио"
            else:
                content = stored_message["text"]
            if stored_message["text"]:
                content += f"\n{stored_message['text']}"
            text = f"{sender_name}: {content}"
            for start in range(0, len(text), 3900):
                await callback.message.answer(text[start:start + 3900])

# ==========================================
# ОТПРАВКА СООБЩЕНИЯ В ЧАТ
# ==========================================

@dp.message(ChatState.chatting)
async def send_chat_message(
    message: Message,
    state: FSMContext,
):
    if message.text == "↩️ Выйти из чата":
        data = await state.get_data()
        partner_name = data.get("partner_name", "пользователем")
        await state.clear()
        await message.answer(
            f"Ты вышел из чата с {partner_name}.",
            reply_markup=main_keyboard,
        )
        return
    media_type = "text"
    media_file_id = None
    media_mime_type = None
    media_file_name = None
    if message.photo:
        media_type = "photo"
        media_file_id = message.photo[-1].file_id
        media_mime_type = "image/jpeg"
        media_file_name = "photo.jpg"
    elif message.audio:
        media_type = "audio"
        media_file_id = message.audio.file_id
        media_mime_type = message.audio.mime_type or "audio/mpeg"
        media_file_name = message.audio.file_name or "audio"
    elif message.voice:
        media_type = "audio"
        media_file_id = message.voice.file_id
        media_mime_type = message.voice.mime_type or "audio/ogg"
        media_file_name = "voice.ogg"
    elif (
        message.document
        and message.document.mime_type
        and (
            message.document.mime_type.startswith("image/")
            or message.document.mime_type.startswith("audio/")
        )
    ):
        media_type = (
            "photo"
            if message.document.mime_type.startswith("image/")
            else "audio"
        )
        media_file_id = message.document.file_id
        media_mime_type = message.document.mime_type
        media_file_name = message.document.file_name or "attachment"

    text = (message.text or message.caption or "").strip()
    if not text and media_type == "text":
        await message.answer(
            "В чате можно отправлять текст, фотографии и аудиофайлы."
        )
        return
    if len(text) > 4000:
        await message.answer(
            "Текст сообщения слишком длинный.\n"
            "Максимум — 4000 символов."
        )
        return
    data = await state.get_data()
    match_id = data.get("match_id")
    partner_id = data.get("partner_id")
    partner_name = data.get("partner_name", "пользователь")
    if not match_id or not partner_id:
        await state.clear()
        await message.answer(
            "Чат больше недоступен.",
            reply_markup=main_keyboard,
        )
        return
    match = get_match(message.from_user.id, partner_id)
    if not match or is_blocked(message.from_user.id, partner_id):
        await state.clear()
        await message.answer(
            "❌ Этот мэтч больше недоступен.",
            reply_markup=main_keyboard,
        )
        return
    if message_matches_banned_words(text, partner_id):
        await message.answer(
            "Сообщение не отправлено: собеседник настроил фильтр сообщений."
        )
        return
    sender = get_user(message.from_user.id)
    if not sender:
        await state.clear()
        await message.answer(
            "Анкета отправителя больше недоступна.",
            reply_markup=main_keyboard,
        )
        return
    add_message(
        match_id=match_id,
        sender_id=message.from_user.id,
        receiver_id=partner_id,
        text=text,
        media_type=media_type,
        media_file_id=media_file_id,
        media_mime_type=media_mime_type,
        media_file_name=media_file_name,
    )
    partner = get_user(partner_id)
    if partner and not partner["notify_messages"]:
        await message.answer(
            f"✅ Сообщение сохранено для {partner_name}. "
            "У собеседника отключены уведомления о сообщениях."
        )
        return
    try:
        reply_markup = InlineKeyboardMarkup(
            inline_keyboard=[
                [
                    InlineKeyboardButton(
                        text="💬 Ответить",
                        callback_data=f"chat_{message.from_user.id}",
                    )
                ]
            ]
        )
        if media_type == "photo" and message.photo:
            caption = f"📷 Фото от {sender['name'][:100]}"
            if text:
                caption += f"\n\n{text}"
            await bot.send_photo(
                partner_id,
                media_file_id,
                caption=caption[:1024],
                reply_markup=reply_markup,
            )
        elif media_type == "photo":
            caption = f"📷 Фото от {sender['name'][:100]}"
            if text:
                caption += f"\n\n{text}"
            await bot.send_document(
                partner_id,
                media_file_id,
                caption=caption[:1024],
                reply_markup=reply_markup,
            )
        elif media_type == "audio" and message.audio:
            caption = f"🎧 Аудио от {sender['name'][:100]}"
            if text:
                caption += f"\n\n{text}"
            await bot.send_audio(
                partner_id,
                media_file_id,
                caption=caption[:1024],
                reply_markup=reply_markup,
            )
        elif media_type == "audio" and message.voice:
            caption = f"🎧 Аудио от {sender['name'][:100]}"
            if text:
                caption += f"\n\n{text}"
            await bot.send_voice(
                partner_id,
                media_file_id,
                caption=caption[:1024],
                reply_markup=reply_markup,
            )
        elif media_type == "audio":
            caption = f"🎧 Аудио от {sender['name'][:100]}"
            if text:
                caption += f"\n\n{text}"
            await bot.send_document(
                partner_id,
                media_file_id,
                caption=caption[:1024],
                reply_markup=reply_markup,
            )
        else:
            await bot.send_message(
                partner_id,
                f"💬 Сообщение от {sender['name'][:100]}:\n\n{text}",
                reply_markup=reply_markup,
            )
        await message.answer(f"✅ Отправлено {partner_name}.")
    except TelegramAPIError:
        logging.exception("Failed to deliver a chat message")
        await message.answer(
            "⚠️ Не удалось доставить сообщение.\n\n"
            "Возможно, пользователь заблокировал "
            "бота или чат с ним недоступен."
        )

# ==========================================
# МОЯ АНКЕТА
# ==========================================

@dp.message(
    lambda message: message.text == "👤 Моя анкета"
)
async def my_profile(message: Message):
    user = get_user(message.from_user.id)
    if not user:
        await message.answer(
            "У тебя пока нет анкеты.\n\n"
            "Напиши /start, чтобы создать её."
        )
        return
    caption = (
        "👤 Твоя анкета\n\n"
        f"Имя: {user['name']}\n"
        f"Возраст: {user['age']}\n"
        f"Город: {user['city']}"
    )

    if user["description"]:
        caption += f"\n\n📝 {user['description']}"
    
    keyboard = create_my_profile_keyboard()
    if user["photo_file_id"]:
        await message.answer_photo(
            photo=user["photo_file_id"],
            caption=limit_caption(caption),
            reply_markup=keyboard,
        )
    else:
        await message.answer(
            caption,
            reply_markup=keyboard,
        )

# ==========================================
# РЕДАКТИРОВАНИЕ АНКЕТЫ
# ==========================================

@dp.callback_query(
    lambda callback: callback.data == "profile_edit_name"
)
async def start_edit_name(
    callback: CallbackQuery,
    state: FSMContext,
):
    user = get_user(callback.from_user.id)
    if not user:
        await callback.answer("Анкета не найдена.")
        return
    await callback.answer("Открываю редактирование ✏️")
    await state.set_state(Registration.edit_name)
    await callback.message.answer(
        "✏️ Редактирование анкеты\n\n"
        f"Текущее имя: {user['name']}\n\n"
        "Напиши новое имя:"
    )

@dp.callback_query(
    lambda callback: callback.data == "profile_edit_description"
)
async def start_edit_description(
    callback: CallbackQuery,
    state: FSMContext,
):
    if not get_user(callback.from_user.id):
        await callback.answer("Анкета не найдена.")
        return
    await state.set_state(Registration.edit_description)
    await callback.answer()
    await callback.message.answer(
        "📝 Напиши новое описание о себе.\n\n"
        "Чтобы удалить описание, напиши «Пропустить»."
    )

@dp.callback_query(
    lambda callback: callback.data == "profile_edit_photo"
)
async def start_edit_photo(
    callback: CallbackQuery,
    state: FSMContext,
):
    if not get_user(callback.from_user.id):
        await callback.answer("Анкета не найдена.")
        return
    await state.set_state(Registration.edit_photo)
    await callback.answer()
    await callback.message.answer(
        "📸 Отправь от 1 до 3 фотографий.\n\n"
        "Когда закончишь, напиши «Готово». Старые фотографии будут заменены."
    )

@dp.callback_query(
    lambda callback: callback.data == "profile_edit_city"
)
async def start_edit_city(
    callback: CallbackQuery,
    state: FSMContext,
):
    if not get_user(callback.from_user.id):
        await callback.answer("Анкета не найдена.")
        return
    await state.set_state(Registration.edit_city)
    await callback.answer()
    await callback.message.answer("📍 Напиши название нового города.")

@dp.message(Registration.edit_name)
async def edit_profile_name(
    message: Message,
    state: FSMContext,
):
    if not message.text:
        await message.answer("Напиши новое имя текстом.")
        return
    name = message.text.strip()
    if len(name) < 2:
        await message.answer(
            "Имя слишком короткое.\n"
            "Напиши имя ещё раз."
        )
        return
    connection = get_connection()
    try:
        connection.execute(
            """
            UPDATE users
            SET name = ?
            WHERE telegram_id = ?
            """,
            (name, message.from_user.id),
        )
        connection.commit()
    finally:
        connection.close()
    await state.clear()
    await message.answer(
        f"✅ Имя изменено на: {name}",
        reply_markup=main_keyboard,
    )

@dp.message(Registration.edit_description)
async def edit_profile_description(
    message: Message,
    state: FSMContext,
):
    description = (message.text or "").strip()
    if description.lower() == "пропустить":
        description = ""
    elif len(description) > 1000:
        await message.answer("Описание слишком длинное. Максимум — 1000 символов.")
        return
    connection = get_connection()
    try:
        connection.execute(
            """
            UPDATE users
            SET description = ?
            WHERE telegram_id = ?
            """,
            (description, message.from_user.id),
        )
        connection.commit()
    finally:
        connection.close()
    await state.clear()
    await message.answer(
        "✅ Описание анкеты обновлено!",
        reply_markup=main_keyboard,
    )

@dp.message(Registration.edit_photo)
async def edit_profile_photo(
    message: Message,
    state: FSMContext,
):
    data = await state.get_data()
    photo_file_ids = data.get("photo_file_ids", [])
    if message.photo:
        photo_file_ids = [*photo_file_ids, message.photo[-1].file_id][:3]
        await state.update_data(photo_file_ids=photo_file_ids)
        if len(photo_file_ids) < 3:
            await message.answer(
                f"Фото добавлено ({len(photo_file_ids)}/3). "
                "Отправь ещё фото или напиши «Готово»."
            )
            return
    elif (message.text or "").strip().casefold() != "готово":
        await message.answer("Отправь фотографию или напиши «Готово».")
        return
    if not photo_file_ids:
        await message.answer("Отправь хотя бы одну фотографию.")
        return
    update_profile_photos(message.from_user.id, photo_file_ids)
    await state.clear()
    await message.answer("✅ Фотография обновлена!", reply_markup=main_keyboard)

@dp.message(Registration.edit_city)
async def edit_profile_city(
    message: Message,
    state: FSMContext,
):
    if not message.text:
        await message.answer("Напиши название города текстом.")
        return
    city = message.text.strip()
    if len(city) < 2:
        await message.answer("Название города слишком короткое. Попробуй ещё раз.")
        return
    update_profile_city(message.from_user.id, city)
    await state.clear()
    await message.answer(
        f"✅ Город обновлён: {city}",
        reply_markup=main_keyboard,
    )

# ==========================================
# УДАЛЕНИЕ АНКЕТЫ
# ==========================================

@dp.callback_query(
    lambda callback: callback.data == "delete_profile"
)
async def delete_profile_confirm(callback: CallbackQuery):
    await callback.message.edit_reply_markup(
        reply_markup=create_delete_confirm_keyboard()
    )
    await callback.answer()

@dp.callback_query(
    lambda callback: callback.data == "delete_profile_no"
)
async def delete_profile_no(callback: CallbackQuery):
    await callback.message.edit_reply_markup(
        reply_markup=create_my_profile_keyboard()
    )
    await callback.answer("Удаление отменено")

@dp.callback_query(
    lambda callback: callback.data == "delete_profile_yes"
)
async def delete_profile_yes(
    callback: CallbackQuery,
    state: FSMContext,
):
    user = get_user(callback.from_user.id)
    if not user:
        await callback.answer("Анкета уже удалена.")
        return
    delete_user(callback.from_user.id)
    await state.clear()
    try:
        await callback.message.edit_reply_markup(reply_markup=None)
    except Exception:
        pass
    await callback.message.answer(
        "🗑 Анкета удалена.\n\n"
        "Все твои лайки, мэтчи, сообщения "
        "и история просмотров тоже удалены.\n\n"
        "Если захочешь вернуться — просто "
        "напиши /start ❤️",
        reply_markup=ReplyKeyboardMarkup(
            keyboard=[
                [
                    KeyboardButton(text="/start")
                ]
            ],
            resize_keyboard=True,
        ),
    )
    await callback.answer("Анкета удалена")

# ==========================================
# НАСТРОЙКИ ПОИСКА
# ==========================================

@dp.message(
    lambda message: message.text == "⚙️ Настройки поиска"
)
async def search_settings(
    message: Message,
    state: FSMContext,
):
    user = get_user(message.from_user.id)
    if not user:
        await message.answer(
            "Сначала создай анкету.\n\n"
            "Напиши /start"
        )
        return
    gender_names = {
        "male": "👨 Парни",
        "female": "👩 Девушки",
        "all": "❤️ Все",
    }
    current_gender = gender_names.get(
        user["search_gender"],
        "Не указано",
    )
    await state.set_state(Registration.settings_gender)
    await message.answer(
        "⚙️ Настройки поиска\n\n"
        f"Сейчас ищем: {current_gender}\n"
        f"Возраст: {user['search_age_min']}–"
        f"{user['search_age_max']} лет\n"
        f"Город: {user['city']}\n\n"
        "Кого хочешь искать?",
        reply_markup=search_gender_keyboard,
    )

# ==========================================
# НАСТРОЙКИ — ПОЛ
# ==========================================

@dp.message(Registration.settings_gender)
async def settings_gender(
    message: Message,
    state: FSMContext,
):
    options = {
        "👨 Парни": "male",
        "👩 Девушки": "female",
        "❤️ Все": "all",
    }
    if message.text not in options:
        await message.answer(
            "Выбери вариант кнопкой.",
            reply_markup=search_gender_keyboard,
        )
        return
    await state.update_data(settings_gender=options[message.text])
    await state.set_state(Registration.settings_age_min)
    user = get_user(message.from_user.id)
    await message.answer(
        "🎂 От какого возраста искать?\n\n"
        f"Сейчас: {user['search_age_min']} лет\n\n"
        "Напиши новый минимальный возраст "
        "от 18 до 100."
    )

# ==========================================
# НАСТРОЙКИ — МИНИМАЛЬНЫЙ ВОЗРАСТ
# ==========================================

@dp.message(Registration.settings_age_min)
async def settings_age_min(
    message: Message,
    state: FSMContext,
):
    if not message.text:
        await message.answer(
            "Напиши возраст числом.\n"
            "Например: 18"
        )
        return
    try:
        age_min = int(message.text)
    except ValueError:
        await message.answer(
            "Напиши возраст числом.\n"
            "Например: 18"
        )
        return
    if age_min < 18 or age_min > 100:
        await message.answer("Возраст должен быть от 18 до 100.")
        return
    await state.update_data(settings_age_min=age_min)
    await state.set_state(Registration.settings_age_max)
    user = get_user(message.from_user.id)
    await message.answer(
        "🎂 До какого возраста искать?\n\n"
        f"Сейчас: {user['search_age_max']} лет\n\n"
        "Напиши новый максимальный возраст "
        "от 18 до 100."
    )

# ==========================================
# НАСТРОЙКИ — МАКСИМАЛЬНЫЙ ВОЗРАСТ
# ==========================================

@dp.message(Registration.settings_age_max)
async def settings_age_max(
    message: Message,
    state: FSMContext,
):
    if not message.text:
        await message.answer(
            "Напиши возраст числом.\n"
            "Например: 30"
        )
        return
    try:
        age_max = int(message.text)
    except ValueError:
        await message.answer(
            "Напиши возраст числом.\n"
            "Например: 30"
        )
        return
    if age_max < 18 or age_max > 100:
        await message.answer("Возраст должен быть от 18 до 100.")
        return
    data = await state.get_data()
    age_min = data.get("settings_age_min")
    if age_min is None:
        await state.clear()
        await message.answer(
            "Произошла ошибка настроек.\n"
            "Открой настройки поиска ещё раз.",
            reply_markup=main_keyboard,
        )
        return
    if age_max < age_min:
        await message.answer(
            f"Максимальный возраст не может быть "
            f"меньше минимального ({age_min})."
        )
        return
    search_gender = data.get("settings_gender")
    if not search_gender:
        await state.clear()
        await message.answer(
            "Произошла ошибка настроек.\n"
            "Открой настройки поиска ещё раз.",
            reply_markup=main_keyboard,
        )
        return
    update_search_settings(
        telegram_id=message.from_user.id,
        search_gender=search_gender,
        search_age_min=age_min,
        search_age_max=age_max,
    )
    await state.clear()
    gender_names = {
        "male": "👨 Парни",
        "female": "👩 Девушки",
        "all": "❤️ Все",
    }
    await message.answer(
        "✅ Настройки поиска сохранены!\n\n"
        f"🔎 Ищем: {gender_names[search_gender]}\n"
        f"🎂 Возраст: {age_min}–{age_max} лет\n\n"
        "Теперь новые анкеты будут подбираться "
        "по этим настройкам.",
        reply_markup=main_keyboard,
    )

# ==========================================
# ЗАПУСК
# ==========================================

async def notification_scheduler():
    while True:
        try:
            expired_bans = expire_timed_user_bans()
            for ban in expired_bans:
                text = "✅ Срок блокировки истёк. Доступ к боту и приложению восстановлен."
                add_system_message(
                    ban["telegram_id"],
                    text,
                    notification_key=ban["notification_key"],
                )
                try:
                    await bot.send_message(ban["telegram_id"], text)
                except TelegramForbiddenError:
                    logging.info(
                        "Skipped expired-ban notification for blocked user %s",
                        ban["telegram_id"],
                    )
                except TelegramAPIError:
                    logging.exception(
                        "Could not notify user %s about expired ban",
                        ban["telegram_id"],
                    )

            for candidate in get_reengagement_candidates():
                stage = candidate["stage"]
                text = (
                    "Привет! Заметили, что ты давно не заходил. "
                    "Заходи в ШУЕ Знакомства и продолжай общаться — мы тебя ждём 💜"
                )
                if stage == "14":
                    text = "Привет! Мы скучаем — зайди в ШУЕ Знакомства, появились новые анкеты и собеседники 💜"
                elif stage == "30":
                    text = "Давно не виделись в ШУЕ Знакомства. Заходи, чтобы снова найти знакомства и продолжить общение 💜"
                add_system_message(
                    candidate["telegram_id"],
                    text,
                    notification_key=candidate["notification_key"],
                )
                try:
                    await bot.send_message(candidate["telegram_id"], text)
                except TelegramForbiddenError:
                    logging.info(
                        "Skipped re-engagement notification for blocked user %s",
                        candidate["telegram_id"],
                    )
                except TelegramAPIError:
                    logging.exception(
                        "Could not send re-engagement notification to user %s",
                        candidate["telegram_id"],
                    )
        except Exception:
            logging.exception("Notification scheduler iteration failed")
        await asyncio.sleep(60 * 60)


async def main():
    init_database()
    from miniapp import start_miniapp_server
    polling_owner = acquire_polling_lock()

    if MINI_APP_URL:
        await bot.set_chat_menu_button(
            menu_button=MenuButtonWebApp(
                text="💖 Открыть",
                web_app=WebAppInfo(url=MINI_APP_URL),
            )
        )
    web_runner = await start_miniapp_server(bot, BOT_TOKEN, BOT_ADMIN_IDS)
    logging.info("Bot and Telegram Mini App are starting")
    scheduler_task = (
        asyncio.create_task(notification_scheduler())
        if polling_owner
        else None
    )
    lock_task = None
    if polling_owner:
        async def polling_lock_heartbeat():
            while True:
                await asyncio.sleep(60)
                if not refresh_polling_lock():
                    logging.error("Polling lock was lost")
                    return
        lock_task = asyncio.create_task(polling_lock_heartbeat())
    try:
        if polling_owner:
            await dp.start_polling(
                bot,
                polling_timeout=25,
                backoff_config=BackoffConfig(
                    min_delay=10,
                    max_delay=120,
                    factor=2,
                    jitter=0,
                ),
            )
        else:
            await asyncio.Event().wait()
    finally:
        if scheduler_task:
            scheduler_task.cancel()
        if lock_task:
            lock_task.cancel()
        if polling_owner:
            release_polling_lock()
        await web_runner.cleanup()

if __name__ == "__main__":
    asyncio.run(main())