"""Daemon process: runs the Telegram bot + TCP server for MCP sessions.

Start once, keep running. Multiple MCP sessions connect via TCP.
Each connection sends one JSON request, gets one JSON response.
Connections are authenticated via a token derived from the bot token.
"""

import asyncio
import json
import logging
import os
import sys

from telegram_bridge.bot import TelegramBot
from telegram_bridge.config import (
    MAX_MESSAGE_SIZE,
    MAX_TIMEOUT_SECONDS,
    get_auth_token,
    get_bot_token,
    get_chat_id,
    get_daemon_port,
)

logging.basicConfig(
    level=logging.INFO,
    format="%(asctime)s [%(name)s] %(levelname)s: %(message)s",
)
logger = logging.getLogger(__name__)


class Daemon:
    def __init__(self, bot_token: str, chat_id: int, port: int) -> None:
        self._bot = TelegramBot(bot_token, chat_id)
        self._port = port
        self._auth_token = get_auth_token()

    async def _handle_connection(
        self, reader: asyncio.StreamReader, writer: asyncio.StreamWriter
    ) -> None:
        """Handle one session request."""
        try:
            # Read with size limit to prevent memory exhaustion
            line = await asyncio.wait_for(
                reader.readuntil(b"\n"), timeout=10.0
            )
            if len(line) > MAX_MESSAGE_SIZE:
                return

            request = json.loads(line.decode())

            # Authenticate: every request must include the auth token
            if request.get("auth") != self._auth_token:
                logger.warning("Rejected unauthenticated connection.")
                response = {"type": "error", "message": "Authentication failed."}
                writer.write(json.dumps(response).encode() + b"\n")
                await writer.drain()
                return

            req_type = request.get("type")

            if req_type == "send":
                await self._bot.send_message(request["message"])
                response = {"type": "ok"}

            elif req_type == "ask":
                timeout = min(request.get("timeout", 300), MAX_TIMEOUT_SECONDS)
                response = await self._handle_ask(request["message"], timeout)

            elif req_type == "choice":
                timeout = min(request.get("timeout", 300), MAX_TIMEOUT_SECONDS)
                response = await self._handle_choice(
                    request["message"], request["options"], timeout
                )

            elif req_type == "ping":
                response = {"type": "pong"}

            else:
                response = {"type": "error", "message": f"Unknown type: {req_type}"}

            writer.write(json.dumps(response).encode() + b"\n")
            await writer.drain()

        except asyncio.TimeoutError:
            logger.warning("Session connection timed out during handshake.")
        except asyncio.IncompleteReadError:
            logger.warning("Session sent incomplete data.")
        except Exception as exc:
            logger.error("Session error: %s", exc)
            try:
                error_resp = {"type": "error", "message": str(exc)}
                writer.write(json.dumps(error_resp).encode() + b"\n")
                await writer.drain()
            except Exception:
                pass
        finally:
            writer.close()
            await writer.wait_closed()

    async def _handle_ask(self, message: str, timeout: int) -> dict:
        """Send question, wait for reply via asyncio.Future."""
        loop = asyncio.get_running_loop()
        future: asyncio.Future[str] = loop.create_future()

        def on_reply(answer: str) -> None:
            if not future.done():
                future.set_result(answer)

        msg_id = await self._bot.ask_question(message, on_reply)

        try:
            answer = await asyncio.wait_for(future, timeout=timeout)
            return {"type": "reply", "text": answer}
        except asyncio.TimeoutError:
            await self._bot.cancel_pending(msg_id)
            return {
                "type": "error",
                "message": f"No reply within {timeout // 60} minutes.",
            }

    async def _handle_choice(
        self, message: str, options: list[str], timeout: int
    ) -> dict:
        """Send question with buttons, wait for selection."""
        loop = asyncio.get_running_loop()
        future: asyncio.Future[str] = loop.create_future()

        def on_reply(answer: str) -> None:
            if not future.done():
                future.set_result(answer)

        msg_id = await self._bot.ask_with_buttons(message, options, on_reply)

        try:
            answer = await asyncio.wait_for(future, timeout=timeout)
            return {"type": "reply", "text": answer}
        except asyncio.TimeoutError:
            await self._bot.cancel_pending(msg_id)
            return {
                "type": "error",
                "message": f"No reply within {timeout // 60} minutes.",
            }

    async def run(self) -> None:
        """Start bot + TCP server."""
        await self._bot.start()

        server = await asyncio.start_server(
            self._handle_connection, "127.0.0.1", self._port
        )
        addr = server.sockets[0].getsockname()
        logger.info("Daemon TCP server listening on %s:%d", addr[0], addr[1])

        async with server:
            await server.serve_forever()

        await self._bot.stop()


def main() -> None:
    bot_token = get_bot_token()
    chat_id = get_chat_id()
    port = get_daemon_port()

    daemon = Daemon(bot_token, chat_id, port)

    try:
        asyncio.run(daemon.run())
    except KeyboardInterrupt:
        logger.info("Daemon stopped.")


if __name__ == "__main__":
    main()
