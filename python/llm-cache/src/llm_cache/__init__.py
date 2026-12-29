from __future__ import annotations

import time
from typing import TYPE_CHECKING, cast

from any_llm import Completion
from any_ttl_cache import TtlTable
from content_digest import digest_text

if TYPE_CHECKING:
    from collections.abc import Callable

    import aiosqlite

_SCHEMA = """
CREATE TABLE IF NOT EXISTS llm_cache (
    cache_key         TEXT NOT NULL,
    model_id          TEXT NOT NULL,
    text              TEXT NOT NULL,
    prompt_tokens     INTEGER NOT NULL DEFAULT 0,
    completion_tokens INTEGER NOT NULL DEFAULT 0,
    cost_usd          REAL NOT NULL DEFAULT 0.0,
    latency_ms        INTEGER NOT NULL DEFAULT 0,
    cached_at         INTEGER NOT NULL,
    expires_at        INTEGER NOT NULL,
    PRIMARY KEY (cache_key, model_id)
);
"""
_INDEX = "CREATE INDEX IF NOT EXISTS llm_cache_expires ON llm_cache(expires_at);"


def hash_text(text: str) -> str:
    return digest_text(text, length=64)


def make_key(*parts: str) -> str:
    return ":".join(hash_text(p) for p in parts)


class LlmCache:
    def __init__(self, conn: aiosqlite.Connection, *, ttl_s: int = 900, clock: Callable[[], float] = time.time) -> None:
        self._conn = conn
        self._ttl_s = max(0, ttl_s)
        self._table = TtlTable(
            name="llm_cache",
            keys=("cache_key", "model_id"),
            values=("text", "prompt_tokens", "completion_tokens", "cost_usd", "latency_ms"),
            stamped="cached_at",
            schema=_SCHEMA + _INDEX,
            clock=clock,
        )
        self._schema_ready = False

    @property
    def ttl_s(self) -> int:
        return self._ttl_s

    async def ensure_schema(self) -> None:
        if self._schema_ready:
            return
        await self._table.ensure(self._conn)
        self._schema_ready = True

    async def get(self, *, key: str, model: str) -> Completion | None:
        await self.ensure_schema()
        entry = await self._table.get(self._conn, (key, model))
        if entry is None:
            return None
        text, prompt_tokens, completion_tokens, cost_usd, latency_ms = cast("tuple[str, int, int, float, int]", entry.values)
        return Completion(
            text=text,
            model=model,
            prompt_tokens=prompt_tokens,
            completion_tokens=completion_tokens,
            cost_usd=float(cost_usd),
            latency_ms=latency_ms,
        )

    async def put(self, *, key: str, model: str, completion: Completion) -> None:
        await self.ensure_schema()
        await self._table.put(
            self._conn,
            (key, model),
            (completion.text, completion.prompt_tokens, completion.completion_tokens, completion.cost_usd, completion.latency_ms),
            ttl_s=self._ttl_s,
        )

    async def evict_expired(self) -> int:
        await self.ensure_schema()
        return await self._table.evict_expired(self._conn)

    async def size(self) -> int:
        await self.ensure_schema()
        return await self._table.count(self._conn)


__all__ = [
    "LlmCache",
    "hash_text",
    "make_key",
]
