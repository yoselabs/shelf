from __future__ import annotations

from typing import TYPE_CHECKING

from any_agent._json import Json, opt_int, record

if TYPE_CHECKING:
    from collections.abc import Iterable


def count(x: Json) -> int | None:
    n = opt_int(x)
    return n if n is not None and n >= 0 else None


@record
class Usage:
    input: int | None = None
    cached: int | None = None
    output: int | None = None
    reasoning: int | None = None
    requests: int | None = None
    cumulative: Usage | None = None
    incomplete: bool | None = None

    @property
    def counted(self) -> bool:
        return any(n is not None for n in (self.input, self.cached, self.output, self.reasoning))


def usage_of(res: dict[str, Json]) -> Usage | None:
    tokens, cumulative = _tokens(res.get("tokens")), _tokens(res.get("cumulative"))
    requests = count(res.get("requests"))
    incomplete = res.get("usage_incomplete")
    incomplete = incomplete if isinstance(incomplete, bool) else None
    if tokens is None and cumulative is None and requests is None and incomplete is None:
        return None
    base = tokens or Usage()
    return Usage(
        input=base.input,
        cached=base.cached,
        output=base.output,
        reasoning=base.reasoning,
        requests=requests,
        cumulative=cumulative,
        incomplete=incomplete,
    )


def _tokens(x: Json) -> Usage | None:
    if not isinstance(x, dict):
        return None
    u = Usage(input=count(x.get("in")), cached=count(x.get("cached")), output=count(x.get("out")), reasoning=count(x.get("reasoning")))
    return u if u.counted else None


def sum_usage(usages: Iterable[Usage | None]) -> Usage:
    items = tuple(usages)
    if not items:
        return Usage()

    def total(field: str) -> int | None:
        values = [count(getattr(item, field)) if item is not None else None for item in items]
        return sum(value for value in values if value is not None) if all(value is not None for value in values) else None

    incomplete = (
        True
        if any(item is None or item.incomplete is True for item in items)
        else None
        if any(item is not None and item.incomplete is None for item in items)
        else False
    )
    return Usage(
        input=total("input"),
        cached=total("cached"),
        output=total("output"),
        reasoning=total("reasoning"),
        requests=total("requests"),
        incomplete=incomplete,
    )
