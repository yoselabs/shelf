from __future__ import annotations

from any_agent._json import Json, record
from any_agent.usage import count


@record
class ContextUsage:
    tokens: int | None = None
    peak_tokens: int | None = None
    window_tokens: int | None = None
    compactions: int | None = None

    def observe(self, tokens: int | None, window: int | None = None) -> ContextUsage:
        return ContextUsage(
            tokens=tokens,
            peak_tokens=max(self.peak_tokens or 0, tokens) if tokens is not None else self.peak_tokens,
            window_tokens=window if window is not None else self.window_tokens,
            compactions=self.compactions,
        )

    def compacted(self) -> ContextUsage:
        return ContextUsage(
            tokens=self.tokens, peak_tokens=self.peak_tokens, window_tokens=self.window_tokens, compactions=(self.compactions or 0) + 1
        )


def context_input(raw: dict[str, Json], primary: str, *cache: str) -> int | None:
    values = [count(raw.get(primary)), *(count(raw[key]) if key in raw else 0 for key in cache)]
    return sum(value for value in values if value is not None) if all(value is not None for value in values) else None
