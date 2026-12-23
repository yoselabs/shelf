"""Per-call context measurements, separate from cumulative token accounting."""

from __future__ import annotations

from any_agent._json import Json, record
from any_agent.usage import count


@record
class ContextUsage:
    """Latest model input (including cache), observed invocation peak, reported capacity and completed compactions.

    Counts are tokens, never thousands. None means unreported; peaks cover observed calls only, including interrupted runs.
    """

    tokens: int | None = None
    peak_tokens: int | None = None
    window_tokens: int | None = None
    compactions: int | None = None

    def observe(self, tokens: int | None, window: int | None = None) -> ContextUsage:
        """Keep a reported capacity and peak while replacing the latest call's input count."""
        return ContextUsage(
            tokens=tokens,
            peak_tokens=max(self.peak_tokens or 0, tokens) if tokens is not None else self.peak_tokens,
            window_tokens=window if window is not None else self.window_tokens,
            compactions=self.compactions,
        )

    def compacted(self) -> ContextUsage:
        """Record one completed compaction without treating its summary as a model call."""
        return ContextUsage(
            tokens=self.tokens, peak_tokens=self.peak_tokens, window_tokens=self.window_tokens, compactions=(self.compactions or 0) + 1
        )


def context_input(raw: dict[str, Json], primary: str, *cache: str) -> int | None:
    """Input plus separately reported cache input; absent optional cache counters are zero, malformed counts stay unknown."""
    values = [count(raw.get(primary)), *(count(raw[key]) if key in raw else 0 for key in cache)]
    return sum(value for value in values if value is not None) if all(value is not None for value in values) else None
