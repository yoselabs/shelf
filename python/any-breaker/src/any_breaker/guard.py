from __future__ import annotations

import time
from typing import TYPE_CHECKING

from any_breaker.fact import Fact

if TYPE_CHECKING:
    from collections.abc import Awaitable, Callable

    from any_breaker.breaker import View
    from any_breaker.ledger import Ledger


class BreakerOpenError(Exception):
    def __init__(self, key: str, view: View) -> None:
        super().__init__(f"breaker open for {key!r} until {view.until}")
        self.key = key
        self.view = view


class Guard[T]:
    def __init__(
        self,
        ledger: Ledger,
        key: str,
        call: Callable[..., Awaitable[T]],
        judge: Callable[[T | None, Exception | None], str | None],
        clock: Callable[[], float] = time.time,
    ) -> None:
        self.ledger, self.key, self.call, self.judge, self.clock = ledger, key, call, judge, clock

    async def __call__(self, *args: object, source: str | None = None, **kwargs: object) -> T:
        view = self.ledger.allow(self.key, self.clock())
        if not view.usable:
            raise BreakerOpenError(self.key, view)
        result: T | None = None
        error: Exception | None = None
        try:
            result = await self.call(*args, **kwargs)
        except Exception as exc:
            error = exc
        kind = self.judge(result, error)
        if kind is not None:
            note = str(error) if error else ""
            self.ledger.record(Fact(kind, self.clock(), self.key, source=source, note=note))
        if error is not None:
            raise error
        return result  # type: ignore[return-value]
