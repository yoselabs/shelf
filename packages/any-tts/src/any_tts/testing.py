"""Scripted speech engines for a consumer's own tests; no model, no process."""

from __future__ import annotations

from typing import TYPE_CHECKING

from any_stt.ports import Identity

if TYPE_CHECKING:
    from collections.abc import Callable, Sequence

    from any_tts.ports import Clip, Reference


class FakeSynthesizer:
    """Returns the scripted clips for a text, in order (the last one repeats); records every call as (text, seed).

    `script` maps a text to its clips; a text not in it gets `default`. `on_call` runs before each answer, for a test
    that checks the order of events.
    """

    def __init__(
        self,
        script: dict[str, Sequence[Clip]] | None = None,
        *,
        default: Clip | None = None,
        on_call: Callable[[str, int | None], None] | None = None,
    ) -> None:
        self.identity = Identity("fake", "fake-synthesizer", "fake-runtime")
        self._script = {text: tuple(clips) for text, clips in (script or {}).items()}
        self._default = default
        self._on_call = on_call
        self.calls: list[tuple[str, int | None]] = []

    def synthesize(self, text: str, ref: Reference, *, seed: int | None) -> Clip:  # noqa: ARG002  scripted, ignores the reference
        index = sum(1 for t, _ in self.calls if t == text)
        self.calls.append((text, seed))
        if self._on_call is not None:
            self._on_call(text, seed)
        clips = self._script.get(text)
        if clips:
            return clips[min(index, len(clips) - 1)]
        if self._default is None:
            message = f"no scripted clip for {text!r}"
            raise KeyError(message)
        return self._default
