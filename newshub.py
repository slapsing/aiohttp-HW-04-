from __future__ import annotations

import asyncio
from collections import deque
from datetime import datetime, timezone
from typing import Deque, Dict, List, Set
from uuid import uuid4

from aiohttp import web


class NewsHub:

    def __init__(self) -> None:
        self._clients: Set[web.WebSocketResponse] = set()
        self._lock = asyncio.Lock()

    async def register(self, ws: web.WebSocketResponse) -> None:
        async with self._lock:
            self._clients.add(ws)

    async def unregister(self, ws: web.WebSocketResponse) -> None:
        async with self._lock:
            self._clients.discard(ws)

    @property
    def clients_count(self) -> int:
        return len(self._clients)

    async def broadcast(self, message: Dict) -> None:
        to_drop: List[web.WebSocketResponse] = []
        for ws in list(self._clients):
            try:
                await ws.send_json(message)
            except Exception:
                to_drop.append(ws)
        for ws in to_drop:
            await self.unregister(ws)


class NewsStore:

    def __init__(self, maxlen: int = 50) -> None:
        self._items: Deque[Dict] = deque(maxlen=maxlen)
        self._lock = asyncio.Lock()

    async def add(self, title: str, text: str) -> Dict:
        msg = {
            "type": "news",
            "id": str(uuid4()),
            "ts": datetime.now(timezone.utc).isoformat(),
            "title": title,
            "text": text,
        }
        async with self._lock:
            self._items.append(msg)
        return msg

    async def list(self, limit: int = 50) -> List[Dict]:
        if limit <= 0:
            return []
        async with self._lock:
            items = list(self._items)
        return items[-limit:]

    async def count(self) -> int:
        async with self._lock:
            return len(self._items)
