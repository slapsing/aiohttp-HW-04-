from __future__ import annotations

import asyncio
import time
from typing import Dict, Optional


class Metrics:
    def __init__(self) -> None:
        self._lock = asyncio.Lock()
        self.started = time.time()
        self.http_total = 0
        self.http_by_status: Dict[int, int] = {}
        self.news_created = 0
        self.last_news_ts: Optional[str] = None

    async def inc_http(self, status: int) -> None:
        async with self._lock:
            self.http_total += 1
            self.http_by_status[status] = self.http_by_status.get(status, 0) + 1

    async def inc_news(self, ts: str) -> None:
        async with self._lock:
            self.news_created += 1
            self.last_news_ts = ts

    async def snapshot(self) -> Dict:
        async with self._lock:
            return {
                "started": self.started,
                "http_total": self.http_total,
                "http_by_status": dict(self.http_by_status),
                "news_created": self.news_created,
                "last_news_ts": self.last_news_ts,
            }
