"""Fan-out of live events to every connected dashboard over WebSocket."""

from __future__ import annotations

import asyncio
import json
import logging

from fastapi import WebSocket

log = logging.getLogger("hub")


class Hub:
    def __init__(self) -> None:
        self.clients: set[WebSocket] = set()

    async def connect(self, ws: WebSocket) -> None:
        await ws.accept()
        self.clients.add(ws)

    def disconnect(self, ws: WebSocket) -> None:
        self.clients.discard(ws)

    async def broadcast(self, event: dict) -> None:
        if not self.clients:
            return
        message = json.dumps(event, default=str)
        clients = list(self.clients)
        results = await asyncio.gather(*(ws.send_text(message) for ws in clients), return_exceptions=True)
        for ws, result in zip(clients, results):
            if isinstance(result, Exception):
                self.disconnect(ws)


hub = Hub()
