from __future__ import annotations

import re
import time
from pathlib import Path
from typing import TYPE_CHECKING

from any_agent._json import Json, obj, opt_str, record
from any_agent._telemetry import decode, finite, opened, payload, timestamp
from any_agent.reset_parse import parse_reset
from any_agent.usage import count

if TYPE_CHECKING:
    from collections.abc import Iterable

TAIL_BYTES = 262144
FULL_PERCENT = 100
CREDIT_REACHED = ("workspace_owner_credits_depleted", "workspace_member_credits_depleted")
REACHED = ("rate_limit_reached", "workspace_owner_usage_limit_reached", "workspace_member_usage_limit_reached", *CREDIT_REACHED)
USAGE_LIMIT_RE = re.compile(r"usage limit", re.IGNORECASE)


@record
class RateLimit:
    window: str | None
    exhausted: bool
    resets_at: float | None = None
    status: str | None = None
    on_credits: bool = False
    used: float | None = None


def rate_limit(info: dict[str, Json]) -> RateLimit:
    window = info.get("rateLimitType")
    status = info.get("status")
    used = finite(info.get("utilization"))
    return RateLimit(
        window=window if isinstance(window, str) and window in ("five_hour", "seven_day", "seven_day_opus", "seven_day_sonnet") else None,
        exhausted=status == "rejected",
        resets_at=finite(info.get("resetsAt")),
        status=status if isinstance(status, str) and status in ("allowed", "allowed_warning", "rejected") else None,
        on_credits=info.get("isUsingOverage") is True or info.get("overageInUse") is True,
        used=used if used is not None and 0 <= used <= 1 else None,
    )


@record
class QuotaWindow:
    name: str
    used_percent: float
    window_minutes: int
    resets_at: float | None = None

    @property
    def label(self) -> str:
        minutes = self.window_minutes
        return "weekly" if minutes >= 10080 else f"{minutes // 60} h" if minutes >= 60 and minutes % 60 == 0 else f"{minutes} min"


@record
class QuotaReading:
    at: float
    windows: tuple[QuotaWindow, ...]
    reached: str | None = None
    source: str = "codex"

    def rate_limit(self) -> RateLimit:
        window = self._spent()
        return RateLimit(
            window=window.name if window else None,
            exhausted=bool(self.reached),
            resets_at=window.resets_at if window else None,
            status=self.reached if self.reached in REACHED else None,
        )

    def _spent(self) -> QuotaWindow | None:
        if not self.reached or self.reached in CREDIT_REACHED:
            return None
        full = [w for w in self.windows if w.used_percent >= FULL_PERCENT]
        return max(full, key=lambda w: w.resets_at or 0, default=None)


def _now() -> float:
    return time.time()


def stated_limit(message: str | None, known: tuple[RateLimit, ...] = ()) -> tuple[RateLimit, ...]:
    if not message or not USAGE_LIMIT_RE.search(message) or any(limit.exhausted and limit.resets_at for limit in known):
        return ()
    at, _zone = parse_reset(message, _now())
    return (RateLimit(window=None, exhausted=True, resets_at=at),) if at else ()


def _tail(path: Path) -> Iterable[dict[str, Json]]:
    with opened(path) as stream:
        stream.seek(0, 2)
        start = max(0, stream.tell() - TAIL_BYTES)
        stream.seek(start)
        if start:
            stream.readline()
        return [decode(line) for line in stream.read().split(b"\n")[:-1]]


def quota_windows(source: Path | Iterable[Json]) -> tuple[QuotaReading, ...]:
    events = _tail(source) if isinstance(source, Path) else source
    readings: list[QuotaReading] = []
    for raw in events:
        event = obj(raw)
        at = timestamp(event.get("timestamp"))
        limits = obj(payload(event).get("rate_limits"))
        if at is None or not limits:
            continue
        windows: list[QuotaWindow] = []
        for name in ("primary", "secondary"):
            window = obj(limits.get(name))
            used, minutes = finite(window.get("used_percent")), count(window.get("window_minutes"))
            if used is not None and used >= 0 and minutes is not None and minutes > 0 and finite(minutes) is not None:
                windows.append(QuotaWindow(name=name, used_percent=used, window_minutes=minutes, resets_at=finite(window.get("resets_at"))))
        if windows:
            readings.append(QuotaReading(at=at, windows=tuple(windows), reached=opt_str(limits.get("rate_limit_reached_type"))))
    return tuple(readings)
