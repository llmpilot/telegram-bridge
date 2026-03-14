"""Configuration for the Telegram Bridge MCP server."""

import hashlib
import os


def get_bot_token() -> str:
    token = os.environ.get("TELEGRAM_BOT_TOKEN", "")
    if not token:
        raise RuntimeError("TELEGRAM_BOT_TOKEN environment variable is required")
    return token


def get_chat_id() -> int:
    chat_id = os.environ.get("TELEGRAM_CHAT_ID", "")
    if not chat_id:
        raise RuntimeError("TELEGRAM_CHAT_ID environment variable is required")
    return int(chat_id)


def get_timeout_minutes() -> int:
    return int(os.environ.get("TIMEOUT_MINUTES", "5"))


def get_daemon_port() -> int:
    return int(os.environ.get("TELEGRAM_BRIDGE_PORT", "19876"))


# Max timeout a client can request (30 minutes)
MAX_TIMEOUT_SECONDS = 1800

# Max size of a single TCP message (1 MB)
MAX_MESSAGE_SIZE = 1024 * 1024


def get_auth_token() -> str:
    """Derive an auth token from the bot token.

    This ensures only processes that know the bot token can talk to the daemon.
    We don't transmit the bot token itself over TCP — just a hash of it.
    """
    bot_token = get_bot_token()
    return hashlib.sha256(f"telegram-bridge:{bot_token}".encode()).hexdigest()
