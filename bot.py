import asyncio
import logging
import os
import threading

from aiogram import Bot, Dispatcher, types
from aiogram.filters import Command
from aiogram.fsm.context import FSMContext
from aiogram.fsm.state import State, StatesGroup
from aiogram.types import InlineKeyboardButton, InlineKeyboardMarkup

# --- Настройка логирования ---
logging.basicConfig(
    level=logging.INFO,
    format="%(asctime)s - %(levelname)s - %(message)s"
)
logger = logging.getLogger(__name__)

# --- Токен берётся из переменной окружения (НЕ ВСТАВЛЯЙ ТОКЕН СЮДА!) ---
BOT_TOKEN = os.getenv("BOT_TOKEN")
if not BOT_TOKEN:
    raise ValueError(
        "Переменная окружения BOT_TOKEN не задана! "
        "Добавь её в настройках хостинга."
    )

bot = Bot(token=BOT_TOKEN)
dp = Dispatcher()


class PostStates(StatesGroup):
    waiting_post = State()
    waiting_buttons = State()


@dp.message(Command("start"))
async def start(message: types.Message, state: FSMContext):
    await state.clear()
    await message.answer(
        "👋 Привет! Отправь мне пост (текст, картинку или видео), "
        "к которому нужно прикрепить кнопки.",
        parse_mode="HTML"
    )
    await state.set_state(PostStates.waiting_post)


@dp.message(Command("cancel"))
async def cancel(message: types.Message, state: FSMContext):
    await state.clear()
    await message.answer(
        "❌ Действие отменено. Чтобы начать заново — нажми /start",
        parse_mode="HTML"
    )


@dp.message(PostStates.waiting_post)
async def get_post(message: types.Message, state: FSMContext):
    # Сохраняем ID чата и сообщения, чтобы потом скопировать именно этот пост
    await state.update_data(
        chat_id=message.chat.id,
        message_id=message.message_id,
    )
    await message.answer(
        "✅ Пост получен. Теперь отправь кнопки в формате:\n\n"
        "<code>Название кнопки - https://ссылка.ру</code>\n\n"
        "• Каждая кнопка — с новой строки.\n"
        "• Ссылка обязательна и должна начинаться с <b>http://</b> или <b>https://</b>.\n"
        "• Если хочешь несколько кнопок в одном ряду, добавь в конце строки "
        "число: <code>Кнопка 1 - https://a.com | 2</code> (2 кнопки в ряд).\n\n"
        "Пример:\n"
        "<code>Наш сайт - https://example.com\n"
        "Telegram-канал - https://t.me/channel | 2</code>",
        parse_mode="HTML"
    )
    await state.set_state(PostStates.waiting_buttons)


@dp.message(PostStates.waiting_buttons)
async def get_buttons(message: types.Message, state: FSMContext):
    # Если пришёл не текст (например, стикер) — просим текст
    if not message.text:
        await message.answer(
            "⚠️ Нужно отправить именно <b>текст</b> с кнопками. "
            "Попробуй ещё раз или нажми /cancel.",
            parse_mode="HTML"
        )
        return

    keyboard_rows = []
    current_row = []
    current_width = 1

    lines = message.text.strip().split("\n")

    for line in lines:
        line = line.strip()
        if not line:
            continue

        # Разбираем строку: "Текст - URL [| количество_в_ряду]"
        parts = line.split("|")
        main_part = parts[0].strip()
        row_width = None

        # Если указано число в ряду — пробуем его распарсить
        if len(parts) > 1:
            try:
                row_width = int(parts[1].strip())
                if row_width < 1:
                    row_width = 1
            except ValueError:
                await message.answer(
                    "⚠️ Ошибка в формате. После символа <code>|</code> "
                    "должно идти целое число (например, <code>| 2</code>).\n"
                    "Попробуй ещё раз или нажми /cancel.",
                    parse_mode="HTML"
                )
                return

        # Ищем разделитель " - " между названием и ссылкой
        if " - " not in main_part:
            await message.answer(
                "⚠️ Ошибка! Каждая строка должна быть в формате:\n"
                "<code>Название кнопки - https://ссылка.ру</code>\n"
                "Попробуй ещё раз или нажми /cancel.",
                parse_mode="HTML"
            )
            return

        text, url = main_part.split(" - ", 1)
        text = text.strip()
        url = url.strip()

        # Проверяем, что URL корректный
        if not url.startswith(("http://", "https://")):
            await message.answer(
                f"⚠️ Ссылка <code>{url}</code> некорректна. "
                "Она должна начинаться с <b>http://</b> или <b>https://</b>.",
                parse_mode="HTML"
            )
            return

        if not text:
            await message.answer(
                "⚠️ Название кнопки не может быть пустым.",
                parse_mode="HTML"
            )
            return

        # Если поменялась ширина ряда и в текущем ряду уже есть кнопки — сохраняем ряд
        if row_width is not None:
            if current_row and row_width != current_width:
                keyboard_rows.append(current_row)
                current_row = []
            current_width = row_width

        current_row.append(InlineKeyboardButton(text=text, url=url))

        # Если ряд заполнен до нужной ширины — сохраняем его
        if len(current_row) >= current_width:
            keyboard_rows.append(current_row)
            current_row = []

    # Если остались кнопки в незавершённом ряду — добавляем
    if current_row:
        keyboard_rows.append(current_row)

    if keyboard_rows:
        markup = InlineKeyboardMarkup(inline_keyboard=keyboard_rows)
        data = await state.get_data()

        try:
            await bot.copy_message(
                chat_id=message.chat.id,
                from_chat_id=data["chat_id"],
                message_id=data["message_id"],
                reply_markup=markup,
            )
            await message.answer(
                "✅ Готово! Пост с кнопками отправлен выше. "
                "Можешь пересылать его в канал.\n\n"
                "Чтобы сделать новый пост — нажми /start",
                parse_mode="HTML"
            )
        except Exception as e:
            logger.error(f"Ошибка при копировании сообщения: {e}")
            await message.answer(
                "❌ Не удалось отправить пост с кнопками. "
                "Попробуй ещё раз или начни заново через /start.",
                parse_mode="HTML"
            )
    else:
        await message.answer(
            "⚠️ Не удалось создать ни одной кнопки. "
            "Проверь формат и попробуй ещё раз.",
            parse_mode="HTML"
        )

    await state.clear()


# --- Веб-сервер для health-check (чтобы хостинг видел открытый порт) ---
def run_health_server():
    from http.server import BaseHTTPRequestHandler, HTTPServer

    class HealthHandler(BaseHTTPRequestHandler):
        def do_GET(self):
            if self.path == "/health":
                self.send_response(200)
                self.end_headers()
                self.wfile.write(b"OK")
            else:
                self.send_response(200)
                self.end_headers()
                self.wfile.write(b"Bot is running")

        def log_message(self, format, *args):
            pass

    port = int(os.environ.get("PORT", 8000))
    server = HTTPServer(("0.0.0.0", port), HealthHandler)
    logger.info(f"Health-check сервер запущен на порту {port}")
    server.serve_forever()


async def main():
    health_thread = threading.Thread(target=run_health_server, daemon=True)
    health_thread.start()

    logger.info("Бот запускается...")
    await dp.start_polling(bot)


if __name__ == "__main__":
    asyncio.run(main())