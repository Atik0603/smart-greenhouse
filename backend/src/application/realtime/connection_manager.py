import asyncio
import logging
from typing import Any

from fastapi import WebSocket

logger = logging.getLogger(__name__)


class ConnectionManager:
    """The open dashboard sockets. Sends every frame to all of them."""

    def __init__(self) -> None:
        self._clients: set[WebSocket] = set()
        self._loop: asyncio.AbstractEventLoop | None = None

    def attach_loop(self, loop: asyncio.AbstractEventLoop) -> None:
        """Called once at startup with the server's event loop."""
        self._loop = loop

    async def connect(self, websocket: WebSocket) -> None:
        await websocket.accept()
        self._clients.add(websocket)

    def disconnect(self, websocket: WebSocket) -> None:
        self._clients.discard(websocket)

    @property
    def client_count(self) -> int:
        return len(self._clients)

    async def broadcast(self, message: dict[str, Any]) -> None:
        for websocket in list(self._clients):
            try:
                await websocket.send_json(message)
            except Exception:
                logger.info("Dropping a closed dashboard socket")
                self.disconnect(websocket)

    def broadcast_threadsafe(self, message: dict[str, Any]) -> None:
        """Safe to call from any thread (request handlers, the sampler)."""
        loop = self._loop
        if loop is None or loop.is_closed() or not self._clients:
            return                     # no server loop yet, or nobody listening
        asyncio.run_coroutine_threadsafe(self.broadcast(message), loop)