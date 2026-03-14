"""Session broker: connects to the daemon via TCP to send requests.

Used by the MCP server (session process) to communicate with the
single daemon that holds the Telegram bot connection.
"""

import asyncio
import json
import logging
import os
import subprocess
import sys

from telegram_bridge.config import get_auth_token, get_daemon_port

logger = logging.getLogger(__name__)


class SessionBroker:
    def __init__(self, port: int | None = None) -> None:
        self._port = port or get_daemon_port()
        self._auth_token: str | None = None

    def _get_auth_token(self) -> str:
        if self._auth_token is None:
            self._auth_token = get_auth_token()
        return self._auth_token

    async def _ensure_daemon(self) -> None:
        """Start the daemon if it's not already running."""
        if await self._ping():
            return

        logger.info("Daemon not running, starting it...")
        daemon_module = "telegram_bridge.daemon"
        env = os.environ.copy()

        if sys.platform == "win32":
            CREATE_NEW_PROCESS_GROUP = 0x00000200
            DETACHED_PROCESS = 0x00000008
            subprocess.Popen(
                [sys.executable, "-m", daemon_module],
                env=env,
                creationflags=DETACHED_PROCESS | CREATE_NEW_PROCESS_GROUP,
                stdout=subprocess.DEVNULL,
                stderr=subprocess.DEVNULL,
            )
        else:
            subprocess.Popen(
                [sys.executable, "-m", daemon_module],
                env=env,
                start_new_session=True,
                stdout=subprocess.DEVNULL,
                stderr=subprocess.DEVNULL,
            )

        # Wait for daemon to become available
        for _ in range(30):
            await asyncio.sleep(0.5)
            if await self._ping():
                logger.info("Daemon is ready.")
                return

        raise RuntimeError("Failed to start daemon within 15 seconds.")

    async def _ping(self) -> bool:
        """Check if daemon is reachable and authenticated."""
        try:
            response = await self._request({"type": "ping"}, timeout=3)
            return response.get("type") == "pong"
        except Exception:
            return False

    async def _request(self, data: dict, timeout: float = 600) -> dict:
        """Send a JSON request to the daemon and return the response."""
        # Attach auth token to every request
        data["auth"] = self._get_auth_token()

        reader, writer = await asyncio.wait_for(
            asyncio.open_connection("127.0.0.1", self._port),
            timeout=5,
        )
        try:
            writer.write(json.dumps(data).encode() + b"\n")
            await writer.drain()

            line = await asyncio.wait_for(reader.readline(), timeout=timeout)
            if not line:
                raise RuntimeError("Daemon closed connection without response.")
            return json.loads(line.decode())
        finally:
            writer.close()
            await writer.wait_closed()

    async def send_message(self, message: str) -> str:
        """Send a message (fire and forget)."""
        await self._ensure_daemon()
        response = await self._request({"type": "send", "message": message})
        if response.get("type") == "error":
            raise RuntimeError(response["message"])
        return "Message sent successfully."

    async def ask_question(self, message: str, timeout_seconds: int) -> str:
        """Send a question and wait for a reply."""
        await self._ensure_daemon()
        response = await self._request(
            {"type": "ask", "message": message, "timeout": timeout_seconds},
            timeout=timeout_seconds + 10,
        )
        if response.get("type") == "error":
            raise RuntimeError(response["message"])
        return response["text"]

    async def ask_with_buttons(
        self, message: str, options: list[str], timeout_seconds: int
    ) -> str:
        """Send a question with buttons and wait for selection."""
        await self._ensure_daemon()
        response = await self._request(
            {
                "type": "choice",
                "message": message,
                "options": options,
                "timeout": timeout_seconds,
            },
            timeout=timeout_seconds + 10,
        )
        if response.get("type") == "error":
            raise RuntimeError(response["message"])
        return response["text"]
