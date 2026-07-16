import logging
import os
import re
from datetime import datetime, timedelta

from dotenv import load_dotenv
from telegram import BotCommand, Update
from telegram.ext import Application, CommandHandler, ContextTypes

# Загружаем токен из файла .env (там он лежит в переменной BOT_TOKEN)
load_dotenv()
TOKEN = os.getenv("BOT_TOKEN")

# Включаем логи, чтобы в консоли было видно, что происходит и если что-то сломается
logging.basicConfig(
    format="%(asctime)s - %(name)s - %(levelname)s - %(message)s",
    level=logging.INFO,
)
logger = logging.getLogger(__name__)

# Понимаем строки вида "30m", "2h", "1d"
DURATION_RE = re.compile(r"^(\d+)([mhd])$")
UNIT_SECONDS = {"m": 60, "h": 3600, "d": 86400}
UNIT_NAMES = {"m": "мин.", "h": "ч.", "d": "дн."}


async def start(update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
    text = (
        "Привет! Я бот-напоминалка.\n\n"
        "Вот что я умею:\n"
        "/remind 30m Текст — напомнить через 30 минут "
        "(m — минуты, h — часы, d — дни)\n"
        "/list — показать мои активные напоминания\n"
        "/cancel 2 — отменить напоминание номер 2 из списка\n"
    )
    await update.message.reply_text(text)


async def remind(update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
    if not context.args or len(context.args) < 2:
        await update.message.reply_text(
            "Так не получится 🙂 Напиши в формате:\n/remind 30m Позвонить клиенту"
        )
        return

    duration_raw = context.args[0]
    text = " ".join(context.args[1:])

    match = DURATION_RE.match(duration_raw)
    if not match:
        await update.message.reply_text(
            "Не понял время. Используй число + букву: 30m, 2h или 1d."
        )
        return

    amount = int(match.group(1))
    unit = match.group(2)
    seconds = amount * UNIT_SECONDS[unit]

    chat_id = update.effective_chat.id
    due_time = datetime.now() + timedelta(seconds=seconds)

    job = context.job_queue.run_once(
        send_reminder,
        when=seconds,
        chat_id=chat_id,
        data=text,
    )

    reminders = context.bot_data.setdefault("reminders", {})
    chat_reminders = reminders.setdefault(chat_id, [])
    chat_reminders.append({"text": text, "due": due_time, "job": job})

    await update.message.reply_text(
        f"Готово! Напомню через {amount} {UNIT_NAMES[unit]}: {text}"
    )


async def send_reminder(context: ContextTypes.DEFAULT_TYPE) -> None:
    job = context.job
    chat_id = job.chat_id
    text = job.data

    await context.bot.send_message(chat_id=chat_id, text=f"🔔 Напоминание: {text}")

    reminders = context.bot_data.get("reminders", {})
    chat_reminders = reminders.get(chat_id, [])
    reminders[chat_id] = [r for r in chat_reminders if r["job"] is not job]


async def list_reminders(update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
    chat_id = update.effective_chat.id
    reminders = context.bot_data.get("reminders", {})
    chat_reminders = reminders.get(chat_id, [])

    if not chat_reminders:
        await update.message.reply_text("У тебя пока нет активных напоминаний.")
        return

    lines = ["Твои напоминания:"]
    now = datetime.now()
    for i, r in enumerate(chat_reminders, start=1):
        left = r["due"] - now
        minutes_left = max(0, int(left.total_seconds() // 60))
        lines.append(f"{i}. {r['text']} (осталось ~{minutes_left} мин.)")

    await update.message.reply_text("\n".join(lines))


async def cancel(update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
    chat_id = update.effective_chat.id
    reminders = context.bot_data.get("reminders", {})
    chat_reminders = reminders.get(chat_id, [])

    if not context.args:
        await update.message.reply_text(
            "Укажи номер напоминания из /list, например: /cancel 1"
        )
        return

    try:
        number = int(context.args[0])
    except ValueError:
        await update.message.reply_text("Номер должен быть числом, например: /cancel 2")
        return

    if number < 1 or number > len(chat_reminders):
        await update.message.reply_text("Такого номера нет. Посмотри /list.")
        return

    reminder = chat_reminders.pop(number - 1)
    reminder["job"].schedule_removal()

    await update.message.reply_text(f"Отменил напоминание: {reminder['text']}")


async def setup_commands(application: Application) -> None:
    # Это и есть то самое меню (значок ☰ рядом с полем ввода в Telegram)
    await application.bot.set_my_commands(
        [
            BotCommand("start", "Приветствие и список команд"),
            BotCommand("remind", "Создать напоминание: 30m/2h/1d + текст"),
            BotCommand("list", "Показать активные напоминания"),
            BotCommand("cancel", "Отменить напоминание по номеру"),
        ]
    )


def main() -> None:
    if not TOKEN:
        raise RuntimeError(
            "Не найден токен бота. Проверь файл .env и переменную BOT_TOKEN."
        )

    application = Application.builder().token(TOKEN).post_init(setup_commands).build()

    application.add_handler(CommandHandler("start", start))
    application.add_handler(CommandHandler("remind", remind))
    application.add_handler(CommandHandler("list", list_reminders))
    application.add_handler(CommandHandler("cancel", cancel))

    application.run_polling()


if __name__ == "__main__":
    main()
