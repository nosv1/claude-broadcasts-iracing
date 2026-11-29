"""The websocket the overlay page connects to. It binds to localhost only and sends the overlay state whenever it
changes, plus the current state to each page that connects.

One command is accepted: {"cmd": "stop"}, from a client that isn't a web page (no Origin header). That is how
`broadcast toggle` (the Stream Deck button) turns a running overlay off.
"""

import json
import logging
from contextlib import asynccontextmanager
from typing import TYPE_CHECKING

from websockets.asyncio.client import connect
from websockets.asyncio.server import ServerConnection, broadcast, serve
from websockets.exceptions import InvalidHandshake, InvalidURI

from broadcast.engine import OFFLINE

if TYPE_CHECKING:
    from collections.abc import AsyncIterator

type Json = dict[str, object]

logger = logging.getLogger(__name__)

HOST = "127.0.0.1"
DEFAULT_PORT = 8765
MAX_CLIENTS = 8
MAX_MESSAGE_BYTES = 1024
MAX_MESSAGES_PER_CLIENT = 100
STOP = {"cmd": "stop"}


def _encode(state: Json) -> str:
    return json.dumps(state, separators=(",", ":"), ensure_ascii=False)


class Hub:
    """Connected overlay pages and the last state sent to them. `stop_requested` is set by a stop command."""

    def __init__(self) -> None:
        self._clients: set[ServerConnection] = set()
        self._last = _encode(OFFLINE)
        self.stop_requested = False

    def publish(self, state: Json) -> None:
        """Send `state` to every page, unless it is the same as the last one sent."""
        if state.get("v") is None or state.get("status") not in {"live", "offline"}:
            raise ValueError(f"not an overlay state: {state!r}")
        text = _encode(state)
        if text == self._last:
            return
        self._last = text
        broadcast(self._clients, text)

    async def _handle(self, conn: ServerConnection) -> None:
        if len(self._clients) >= MAX_CLIENTS:
            await conn.close(1013, "too many overlay pages")
            return
        self._clients.add(conn)
        try:
            await conn.send(self._last)
            count = 0
            async for message in conn:
                count += 1
                if count > MAX_MESSAGES_PER_CLIENT:
                    await conn.close(1008, "too many messages")
                    break
                self._command(conn, message)
        finally:
            self._clients.discard(conn)

    def _command(self, conn: ServerConnection, message: str | bytes) -> None:
        from_page = conn.request is not None and conn.request.headers.get("Origin") is not None
        try:
            parsed = json.loads(message)
        except ValueError:
            parsed = None
        if parsed == STOP and not from_page:
            logger.info("stop requested")
            self.stop_requested = True
        else:
            logger.warning("ignored a websocket message")

    @asynccontextmanager
    async def serving(self, port: int) -> AsyncIterator[None]:
        """Serve on localhost:`port` for the life of the `async with` block."""
        if not 1024 <= port <= 65535:
            raise ValueError(f"port {port} is outside 1024..65535")
        async with serve(self._handle, HOST, port, max_size=MAX_MESSAGE_BYTES):
            logger.info("overlay websocket on ws://%s:%d", HOST, port)
            yield


async def request_stop(port: int) -> bool:
    """Ask an overlay already running on `port` to stop. False when none is running."""
    if not 1024 <= port <= 65535:
        raise ValueError(f"port {port} is outside 1024..65535")
    try:
        async with connect(f"ws://{HOST}:{port}", open_timeout=2.0, close_timeout=2.0) as conn:
            await conn.send(json.dumps(STOP))
    except (OSError, TimeoutError, InvalidHandshake, InvalidURI):
        return False
    return True
