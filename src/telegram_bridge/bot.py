"""Telegram bot that handles incoming messages and callback queries.

Runs inside the daemon process. Routes replies to waiting sessions
via callbacks keyed by message_id.
"""

import asyncio
import logging
from typing import Callable

from telegram import Bot, InlineKeyboardButton, InlineKeyboardMarkup, Update
from telegram.ext import (
    Application,
    CallbackQueryHandler,
    MessageHandler,
    filters,
)

logger = logging.getLogger(__name__)

# Callback signature: (answer: str) -> None
ReplyCallback = Callable[[str], None]

# Telegram limits callback_data to 64 bytes
MAX_CALLBACK_DATA = 64


def _escape_markdown(text: str) -> str:
    """Escape Markdown special characters for safe display."""
    for ch in r"\_*[]()~`>#+-=|{}.!":
        text = text.replace(ch, f"\\{ch}")
    return text


class TelegramBot:
    """Manages the Telegram bot and routes replies to registered callbacks."""

    def __init__(self, bot_token: str, chat_id: int) -> None:
        self._bot_token = bot_token
        self._chat_id = chat_id
        self._bot = Bot(token=bot_token)
        self._app: Application | None = None
        self._pending: dict[int, ReplyCallback] = {}  # message_id -> callback
        self._option_maps: dict[int, list[str]] = {}  # message_id -> options list
        self._lock = asyncio.Lock()

    async def start(self) -> None:
        """Start the Telegram bot polling."""
        self._app = Application.builder().token(self._bot_token).build()

        self._app.add_handler(
            MessageHandler(
                filters.TEXT & filters.Chat(self._chat_id) & filters.REPLY,
                self._handle_reply,
            )
        )
        self._app.add_handler(
            MessageHandler(
                filters.TEXT & filters.Chat(self._chat_id) & ~filters.REPLY,
                self._handle_text_message,
            )
        )
        self._app.add_handler(CallbackQueryHandler(self._handle_callback_query))

        await self._app.initialize()
        await self._app.start()
        await self._app.updater.start_polling(drop_pending_updates=True)
        logger.info("Telegram bot polling started.")

    async def stop(self) -> None:
        """Stop the Telegram bot."""
        if self._app:
            await self._app.updater.stop()
            await self._app.stop()
            await self._app.shutdown()
            logger.info("Telegram bot stopped.")

    async def send_message(self, text: str) -> None:
        """Send a message without expecting a reply."""
        await self._bot.send_message(
            chat_id=self._chat_id,
            text=text,
            parse_mode="Markdown",
        )

    async def ask_question(self, question: str, callback: ReplyCallback) -> int:
        """Send a question and register a callback for the reply. Returns message_id."""
        msg = await self._bot.send_message(
            chat_id=self._chat_id,
            text=f"❓ {question}",
            parse_mode="Markdown",
        )
        async with self._lock:
            self._pending[msg.message_id] = callback
        return msg.message_id

    async def ask_with_buttons(
        self, question: str, options: list[str], callback: ReplyCallback
    ) -> int:
        """Send a question with buttons and register a callback. Returns message_id."""
        keyboard = []
        for i, opt in enumerate(options):
            # callback_data is limited to 64 bytes by Telegram.
            # Use index as callback_data if the option text is too long.
            if len(opt.encode("utf-8")) <= MAX_CALLBACK_DATA:
                cb_data = opt
            else:
                cb_data = f"__idx__{i}"
            keyboard.append([InlineKeyboardButton(text=opt, callback_data=cb_data)])

        msg = await self._bot.send_message(
            chat_id=self._chat_id,
            text=f"❓ {question}",
            reply_markup=InlineKeyboardMarkup(keyboard),
            parse_mode="Markdown",
        )
        # Store the options mapping for index-based lookups
        async with self._lock:
            self._pending[msg.message_id] = callback
            self._option_maps[msg.message_id] = options
        return msg.message_id

    async def cancel_pending(self, message_id: int) -> None:
        """Remove a pending callback (e.g. on timeout)."""
        async with self._lock:
            self._pending.pop(message_id, None)
            self._option_maps.pop(message_id, None)

    async def _resolve(self, message_id: int, answer: str) -> bool:
        """Resolve a pending question. Returns True if found."""
        async with self._lock:
            callback = self._pending.pop(message_id, None)
            self._option_maps.pop(message_id, None)
        if callback:
            callback(answer)
            return True
        return False

    async def _handle_reply(self, update: Update, _context: object) -> None:
        """Handle a reply to a specific bot message."""
        if not update.message or not update.message.reply_to_message:
            return
        original_msg_id = update.message.reply_to_message.message_id
        text = update.message.text or ""
        if await self._resolve(original_msg_id, text):
            logger.info("Reply received for message %d", original_msg_id)

    async def _handle_text_message(self, update: Update, _context: object) -> None:
        """Handle a non-reply text — resolves the most recent pending question."""
        if not update.message or not update.message.text:
            return
        text = update.message.text
        async with self._lock:
            if not self._pending:
                return
            latest_msg_id = max(self._pending.keys())
            callback = self._pending.pop(latest_msg_id, None)
            self._option_maps.pop(latest_msg_id, None)
        if callback:
            callback(text)
            logger.info("Text resolved pending question %d", latest_msg_id)

    async def _handle_callback_query(self, update: Update, _context: object) -> None:
        """Handle an inline keyboard button press."""
        query = update.callback_query
        if not query or not query.message:
            return
        await query.answer()
        msg_id = query.message.message_id
        selected = query.data or ""

        # Resolve index-based callback_data back to the original option text
        if selected.startswith("__idx__"):
            async with self._lock:
                options = self._option_maps.get(msg_id, [])
            try:
                idx = int(selected.removeprefix("__idx__"))
                selected = options[idx]
            except (ValueError, IndexError):
                pass

        if await self._resolve(msg_id, selected):
            escaped = _escape_markdown(selected)
            try:
                await query.edit_message_text(
                    text=f"{query.message.text}\n\n✅ Selected: *{escaped}*",
                    parse_mode="Markdown",
                )
            except Exception as exc:
                logger.warning("Failed to edit message %d: %s", msg_id, exc)
            logger.info("Button selected for message %d: %r", msg_id, selected)
