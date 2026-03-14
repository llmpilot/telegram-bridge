"""MCP server entry point (session process).

Each Claude Code instance runs its own MCP session. All sessions
communicate with the single daemon process via TCP. The daemon is
auto-started if not already running.
"""

import logging

from fastmcp import FastMCP

from telegram_bridge.broker import SessionBroker
from telegram_bridge.config import get_timeout_minutes

logging.basicConfig(
    level=logging.INFO,
    format="%(asctime)s [%(name)s] %(levelname)s: %(message)s",
)
logger = logging.getLogger(__name__)

mcp = FastMCP("telegram-bridge")
_broker = SessionBroker()


@mcp.tool()
async def send_telegram_message(message: str) -> str:
    """Send a message to the user on Telegram. Use this for notifications,
    status updates, or any information that does not require a reply.

    Args:
        message: The message text to send (supports Markdown formatting).

    Returns:
        Confirmation that the message was sent.
    """
    return await _broker.send_message(message)


@mcp.tool()
async def ask_telegram_question(message: str, timeout_minutes: int | None = None) -> str:
    """Send a question to the user on Telegram and wait for their text reply.
    Use this when you need human input, a decision, clarification, or approval.

    The user can reply either by replying directly to the question message,
    or by sending a new message (which resolves the most recent pending question).

    Args:
        message: The question to ask (supports Markdown formatting).
        timeout_minutes: How long to wait for a reply (default from TIMEOUT_MINUTES env var).

    Returns:
        The user's reply text.
    """
    timeout = (timeout_minutes or get_timeout_minutes()) * 60
    return await _broker.ask_question(message, timeout_seconds=timeout)


@mcp.tool()
async def ask_telegram_choice(
    message: str,
    options: list[str],
    timeout_minutes: int | None = None,
) -> str:
    """Send a question to the user on Telegram with clickable button options.
    Use this when the user needs to choose from a predefined set of options.
    This makes it easier for the user to respond quickly by tapping a button
    instead of typing.

    The user can either tap one of the buttons or type a custom text reply.

    Args:
        message: The question to ask (supports Markdown formatting).
        options: List of option strings to show as buttons (one per row).
        timeout_minutes: How long to wait for a reply (default from TIMEOUT_MINUTES env var).

    Returns:
        The selected option text, or the user's custom text reply.
    """
    timeout = (timeout_minutes or get_timeout_minutes()) * 60
    return await _broker.ask_with_buttons(message, options, timeout_seconds=timeout)


def main() -> None:
    mcp.run(transport="stdio")


if __name__ == "__main__":
    main()
