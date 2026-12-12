"""Typed model-request telemetry from a Codex rollout."""

from __future__ import annotations

from typing import TYPE_CHECKING

from any_agent._json import Json, obj, opt_str, record
from any_agent._telemetry import payload, records, timestamp
from any_agent.usage import Usage, count

if TYPE_CHECKING:
    from pathlib import Path


@record
class RolloutTurn:
    """One reported model request (not a user turn); duration is seconds since the previous usage report, not inference latency."""

    at: float
    usage: Usage
    model: str = ""
    duration: float | None = None

    @property
    def incomplete(self) -> bool:
        """Whether any core token count was unreported."""
        return self.usage.incomplete is True


def _codex_usage(raw: dict[str, Json]) -> Usage:
    incoming, cached, outgoing = (count(raw.get(key)) for key in ("input_tokens", "cached_input_tokens", "output_tokens"))
    return Usage(
        input=incoming,
        cached=cached,
        output=outgoing,
        reasoning=count(raw.get("reasoning_output_tokens")),
        requests=1,
        incomplete=any(value is None for value in (incoming, cached, outgoing)),
    )


def rollout_turns(path: Path) -> tuple[RolloutTurn, ...]:
    """Read complete Codex token_count records, deduplicating repeated running totals. Bad records/torn tails are ignored; I/O raises."""
    turns: list[RolloutTurn] = []
    model = ""
    previous: float | None = None
    last_total: Usage | None = None
    for event in records(path):
        if event.get("type") == "turn_context":
            model = opt_str(obj(event.get("payload")).get("model")) or ""
        rec = payload(event)
        if rec.get("type") != "token_count":
            continue
        info = obj(rec.get("info"))
        raw, total = obj(info.get("last_token_usage")), obj(info.get("total_token_usage"))
        at = timestamp(event.get("timestamp"))
        if not raw or at is None:
            continue
        running = _codex_usage(total) if total else None
        if running is not None and not running.counted:
            running = None
        if running is not None and running == last_total:
            continue
        last_total = running
        duration = at - previous if previous is not None and at > previous else None
        turns.append(RolloutTurn(at=at, usage=_codex_usage(raw), model=model, duration=duration))
        previous = at
    return tuple(turns)
