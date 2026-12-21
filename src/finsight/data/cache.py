"""A tiny SQLite-backed HTTP response cache.

Filings and XBRL data change rarely, so caching them for a day makes repeat research
instant and keeps us well inside the SEC's fair-access limits. A new connection is
opened per operation, which keeps it safe to use from several threads.
"""

from __future__ import annotations

import hashlib
import sqlite3
import time
from collections.abc import Callable
from pathlib import Path

_SCHEMA = """
CREATE TABLE IF NOT EXISTS http_cache (
    key TEXT PRIMARY KEY,
    url TEXT NOT NULL,
    body BLOB NOT NULL,
    stored_at REAL NOT NULL
)
"""


class ResponseCache:
    def __init__(
        self, path: Path, ttl_seconds: int, *, clock: Callable[[], float] = time.time
    ) -> None:
        self.path = path
        self.ttl_seconds = ttl_seconds
        self._clock = clock
        path.parent.mkdir(parents=True, exist_ok=True)
        with self._connect() as conn:
            conn.execute(_SCHEMA)

    def _connect(self) -> sqlite3.Connection:
        return sqlite3.connect(self.path, timeout=10)

    @staticmethod
    def make_key(url: str) -> str:
        return hashlib.sha256(url.encode()).hexdigest()

    def get(self, url: str) -> bytes | None:
        if self.ttl_seconds == 0:
            return None
        with self._connect() as conn:
            row = conn.execute(
                "SELECT body, stored_at FROM http_cache WHERE key = ?", (self.make_key(url),)
            ).fetchone()
        if row is None or self._clock() - row[1] > self.ttl_seconds:
            return None
        body: bytes = row[0]
        return body

    def set(self, url: str, body: bytes) -> None:
        with self._connect() as conn:
            conn.execute(
                "INSERT OR REPLACE INTO http_cache (key, url, body, stored_at) VALUES (?, ?, ?, ?)",
                (self.make_key(url), url, body, self._clock()),
            )

    def clear(self) -> None:
        with self._connect() as conn:
            conn.execute("DELETE FROM http_cache")
