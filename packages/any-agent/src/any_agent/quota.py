"""Safe quota and exhaustion evidence reported by agent CLIs, without account discovery or display policy."""

from __future__ import annotations

from pathlib import Path
from typing import TYPE_CHECKING

from any_agent._json import Json, obj, opt_str, record
from any_agent._telemetry import decode, finite, payload, timestamp
from any_agent.usage import count

if TYPE_CHECKING:
    from collections.abc import Iterable

TAIL_BYTES = 262144


@record
class RateLimit:
    """Safe vendor evidence; unknown windows/statuses are absent, never copied as vendor text."""

    window: str | None
    exhausted: bool
    resets_at: float | None = None
    status: str | None = None


def rate_limit(info: dict[str, Json]) -> RateLimit:
    """Project Claude's rate_limit_info without retaining arbitrary vendor fields or strings."""
    window = info.get("rateLimitType")
    status = info.get("status")
    return RateLimit(
        window=window if isinstance(window, str) and window in ("five_hour", "seven_day", "seven_day_opus", "seven_day_sonnet") else None,
        exhausted=status == "rejected",
        resets_at=finite(info.get("resetsAt")),
        status=status if isinstance(status, str) and status in ("allowed", "allowed_warning", "rejected") else None,
    )


@record
class QuotaWindow:
    """A validated quota window; percent is finite and nonnegative, minutes a positive integer, reset epoch optional."""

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
    """One timestamped vendor quota report, in file order; reached is the vendor's rate_limit_reached_type."""

    at: float
    windows: tuple[QuotaWindow, ...]
    reached: str | None = None
    source: str = "codex"

    def rate_limit(self) -> RateLimit:
        """Only the vendor's reached marker proves exhaustion; utilization alone does not."""
        window = next((w for w in self.windows if w.name == self.reached), None)
        return RateLimit(
            window=window.name if window and window.name in ("primary", "secondary") else None,
            exhausted=bool(self.reached),
            resets_at=window.resets_at if window else None,
        )


def _tail(path: Path) -> Iterable[dict[str, Json]]:
    with path.open("rb") as stream:
        stream.seek(0, 2)
        start = max(0, stream.tell() - TAIL_BYTES)
        stream.seek(start)
        if start:
            stream.readline()
        return [decode(line) for line in stream.read().split(b"\n")[:-1]]


def quota_windows(source: Path | Iterable[Json]) -> tuple[QuotaReading, ...]:
    """Read Codex quota reports from a bounded file tail or decoded events. Invalid windows/times and torn tails are ignored; I/O raises."""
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
