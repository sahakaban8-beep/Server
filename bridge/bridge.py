#!/usr/bin/env python3
import asyncio
import logging
import os
import signal
import sys
import time
import zipfile
from datetime import datetime, timezone
from io import BytesIO
from pathlib import Path

from aiogram import Bot, Dispatcher, types
from aiogram.filters import Command
from aiogram.types import Message, TelegramObject
from aiogram.client.default import DefaultBotProperties

from config import settings
from agent_handler import AgentHandler
from healthcheck import HealthServer
from notifier import Notifier

logging.basicConfig(
    level=logging.INFO,
    format="%(asctime)s [%(levelname)s] %(name)s: %(message)s",
    datefmt="%Y-%m-%d %H:%M:%S",
)
logger = logging.getLogger("bridge")

WHITELIST = {settings.ADMIN_ID}

bot = Bot(
    token=settings.BOT_TOKEN,
    default=DefaultBotProperties(parse_mode="HTML"),
)
dp = Dispatcher()
agent = AgentHandler()
notifier = Notifier(bot, agent)
health_server = HealthServer(agent)

BRIDGE_START_TIME = datetime.now(timezone.utc).astimezone()

_last_command: dict[int, str] = {}
_rate_limiter: dict[int, list[float]] = {}

RATE_LIMIT = 20
RATE_WINDOW = 60

def get_python_version() -> str:
    return sys.version.split()[0]


def check_rate_limit(user_id: int) -> bool:
    now = time.time()
    timestamps = _rate_limiter.get(user_id, [])
    timestamps = [t for t in timestamps if now - t < RATE_WINDOW]
    if len(timestamps) >= RATE_LIMIT:
        return False
    timestamps.append(now)
    _rate_limiter[user_id] = timestamps
    return True


def authorized(message: Message) -> bool:
    uid = message.from_user.id if message.from_user else None
    if not uid:
        return False
    if not WHITELIST:
        return True
    return uid in WHITELIST


@dp.update.outer_middleware
async def logging_middleware(handler, event: TelegramObject, data: dict):
    user_info = "unknown"
    msg_text = ""
    if isinstance(event, Message):
        user = event.from_user
        if user:
            user_info = f"{user.id} (@{user.username or 'no_username'})"
        msg_text = event.text or event.caption or "(no text)"

    logger.info("Incoming message | user=%s | chat=%s | text=%s",
                user_info, event.chat.id if hasattr(event, 'chat') else 'N/A',
                msg_text[:200])

    return await handler(event, data)


@dp.message(Command("start", "help"))
async def cmd_help(message: Message):
    if not authorized(message):
        logger.warning("Access denied for user %s", message.from_user.id if message.from_user else None)
        return await message.reply("Access denied")
    _last_command[message.from_user.id] = message.text or ""
    text = (
        "Bridge — server manager via Telegram\n\n"
        "Commands:\n"
        "/start, /help — this help\n"
        "/status — projects & system status\n"
        "/workspace — show workspace path and contents\n"
        "/retry — repeat the last command\n"
        "/projects — list all projects with status\n\n"
        "Or just send any message — it will be passed to the AI agent.\n\n"
        "To upload a project: send a .zip file. It will be extracted to workspace.\n\n"
        "Rate limit: %d requests per minute.\n\n"
        "Examples:\n"
        "  show files in workspace\n"
        "  start CryptoBot\n"
        "  clone https://github.com/... myproject\n"
        "  status of all processes\n"
        "  install deps and run CryptoBot"
    ) % RATE_LIMIT
    await message.reply(text)


@dp.message(Command("status"))
async def cmd_status(message: Message):
    if not authorized(message):
        logger.warning("Access denied for user %s", message.from_user.id if message.from_user else None)
        return await message.reply("Access denied")
    _last_command[message.from_user.id] = message.text or ""

    if not check_rate_limit(message.from_user.id):
        return await message.reply("Rate limit exceeded. Please wait a moment.")

    ws = settings.WORKSPACE
    ws.mkdir(parents=True, exist_ok=True)

    uptime_delta = datetime.now(timezone.utc).astimezone() - BRIDGE_START_TIME
    days = uptime_delta.days
    hours, remainder = divmod(uptime_delta.seconds, 3600)
    minutes, _ = divmod(remainder, 60)
    uptime_str = f"{days}d {hours}h {minutes}m"

    lines = [f"Bridge uptime: {uptime_str}"]
    lines.append(f"Python: {get_python_version()}")

    oc_version = await agent.health()
    lines.append(f"OpenCode: {oc_version}")
    lines.append("")

    lines.append("Projects:")
    for name, path in settings.PROJECTS.items():
        lines.append(f"  {name}: {'exists' if path.exists() else 'not found'}")

    bridge_status = await agent.run_shell(
        "systemctl is-active bridge.service 2>/dev/null || echo unknown"
    )
    lines.append(f"\nBridge service: {bridge_status}")

    uptime_cmd = await agent.run_shell("uptime -p 2>/dev/null || echo unknown")
    lines.append(f"System uptime: {uptime_cmd}")

    disk = await agent.run_shell("df -h / | tail -1 | awk '{print $3\"/\"$2\" (\"$5\")\"}'")
    if disk:
        lines.append(f"Disk: {disk}")

    reply = "\n".join(lines)
    await message.reply(f"<pre>{reply}</pre>")


@dp.message(Command("workspace"))
async def cmd_workspace(message: Message):
    if not authorized(message):
        logger.warning("Access denied for user %s", message.from_user.id if message.from_user else None)
        return await message.reply("Access denied")
    _last_command[message.from_user.id] = message.text or ""
    ws = settings.WORKSPACE
    ws.mkdir(parents=True, exist_ok=True)
    items = sorted([f.name for f in ws.iterdir()]) if ws.exists() else []
    reply = f"Workspace: {ws}\n\nContents:\n"
    reply += "\n".join(f"  {f}" for f in items) if items else "  (empty)"
    await message.reply(f"<pre>{reply}</pre>")


@dp.message(Command("projects"))
async def cmd_projects(message: Message):
    if not authorized(message):
        logger.warning("Access denied for user %s", message.from_user.id if message.from_user else None)
        return await message.reply("Access denied")
    _last_command[message.from_user.id] = message.text or ""
    result = await agent.list_projects()
    await message.reply(f"<pre>{result}</pre>")


@dp.message(Command("retry"))
async def cmd_retry(message: Message):
    if not authorized(message):
        logger.warning("Access denied for user %s", message.from_user.id if message.from_user else None)
        return await message.reply("Access denied")
    uid = message.from_user.id
    last = _last_command.get(uid)
    if not last:
        return await message.reply("No previous command to retry.")
    logger.info("Retry command for user %d: %s", uid, last[:200])
    if not check_rate_limit(uid):
        return await message.reply("Rate limit exceeded. Please wait a moment.")

    try:
        await bot.send_chat_action(message.chat.id, action="typing")
    except Exception:
        pass
    try:
        result = await agent.execute(last)
    except Exception as e:
        logger.exception("Agent error during retry")
        result = f"Error: {e}"
    if not result:
        result = "(empty response)"
    if len(result) > 4000:
        result = result[:4000] + "\n\n... (truncated)"
    await message.reply(f"<pre>{result}</pre>")


@dp.message(types.ContentType.DOCUMENT)
async def handle_document(message: Message):
    if not authorized(message):
        return
    doc = message.document
    if not doc.file_name or not doc.file_name.endswith(".zip"):
        return await message.reply("Only .zip files are supported.")

    await message.reply(f"Downloading {doc.file_name}...")
    file = await bot.get_file(doc.file_id)
    file_bytes = await bot.download_file(file.file_path)

    name = doc.file_name.replace(".zip", "")
    extract_to = settings.WORKSPACE / name
    extract_to.mkdir(parents=True, exist_ok=True)

    try:
        with zipfile.ZipFile(BytesIO(file_bytes.getvalue())) as zf:
            zf.extractall(extract_to)
        total = sum(1 for _ in extract_to.rglob("*"))
        await message.reply(
            f"Extracted {doc.file_name} to {extract_to}\n"
            f"Files: {total}\n"
            f"Send a command like: start {name}"
        )
    except Exception as e:
        logger.exception("Failed to extract zip file %s", doc.file_name)
        await message.reply(f"Error extracting zip: {e}")


@dp.message()
async def handle_message(message: Message):
    if not authorized(message):
        return

    text = message.text or message.caption or ""
    if not text.strip():
        return await message.reply("Send a text message with your request.")

    uid = message.from_user.id
    _last_command[uid] = text

    if not check_rate_limit(uid):
        logger.warning("Rate limit hit for user %d", uid)
        return await message.reply("Rate limit exceeded. Please wait a moment.")

    logger.info("Executing command for user %d: %s", uid, text[:200])
    try:
        await bot.send_chat_action(message.chat.id, action="typing")
    except Exception:
        pass

    try:
        result = await agent.execute(text)
    except Exception as e:
        logger.exception("Agent error for user %d", uid)
        result = f"Error: {e}"

    if not result:
        result = "(empty response)"

    if len(result) > 4000:
        result = result[:4000] + "\n\n... (truncated)"

    await message.reply(f"<pre>{result}</pre>")


async def on_startup():
    settings.WORKSPACE.mkdir(parents=True, exist_ok=True)
    logger.info("Bridge started. Admin ID: %s", settings.ADMIN_ID)
    logger.info("Workspace: %s", settings.WORKSPACE)
    logger.info("Python version: %s", get_python_version())
    logger.info("OpenCode version: %s", await agent.health())
    logger.info("Rate limit: %d requests/%ds", RATE_LIMIT, RATE_WINDOW)
    if settings.OPENCODE_API_KEY:
        os.environ["OPENCODE_API_KEY"] = settings.OPENCODE_API_KEY
    if settings.OPENROUTER_API_KEY:
        os.environ["OPENROUTER_API_KEY"] = settings.OPENROUTER_API_KEY
    await health_server.start()
    await notifier.send("Bridge started and ready.")
    await notifier.start_background_monitor()


async def on_shutdown():
    logger.info("Bridge shutting down...")
    await health_server.stop()
    await notifier.stop()
    await notifier.send("Bridge stopped.")
    await bot.session.close()
    logger.info("Bridge shutdown complete.")


async def shutdown_handler():
    logger.info("Shutdown signal received, initiating graceful shutdown...")
    await on_shutdown()
    tasks = [t for t in asyncio.all_tasks() if t is not asyncio.current_task()]
    for t in tasks:
        t.cancel()
    await asyncio.gather(*tasks, return_exceptions=True)
    asyncio.get_event_loop().stop()


async def main():
    dp.startup.register(on_startup)
    dp.shutdown.register(on_shutdown)

    loop = asyncio.get_event_loop()

    try:
        loop.add_signal_handler(signal.SIGINT, lambda: asyncio.ensure_future(shutdown_handler()))
        loop.add_signal_handler(signal.SIGTERM, lambda: asyncio.ensure_future(shutdown_handler()))
    except NotImplementedError:
        logger.warning("Signal handlers not supported on this platform; falling back to default handling.")

    logger.info("Starting polling...")
    try:
        await dp.start_polling(bot)
    finally:
        await bot.session.close()


if __name__ == "__main__":
    asyncio.run(main())
