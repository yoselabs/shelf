"""Whisper large-v3-turbo on MLX (the mlx-whisper package): the check that a spoken line said what it should.

Words come from the segments, not from word timestamps: a segment's words share its span evenly. That is enough for the
heard check (`any_tts.take.said_right`), which compares text; do not use these times for alignment. mlx-whisper reads
the file with ffmpeg, so ffmpeg must be on PATH.
"""

from __future__ import annotations

import threading
import time
from typing import TYPE_CHECKING, TypedDict

from any_stt.adapters.mlx_memory import CACHE_MB, Memory, MlxMemory
from any_stt.format import Word
from any_stt.ports import Heard, Identity

if TYPE_CHECKING:
    from collections.abc import Callable, Sequence
    from pathlib import Path

MODEL = "mlx-community/whisper-large-v3-turbo"


class WhisperSegment(TypedDict):
    """The three fields of mlx-whisper's segment dict that are read."""

    text: str
    start: float
    end: float


class WhisperResult(TypedDict):
    segments: Sequence[WhisperSegment]


def _run_whisper(audio: str, model: str, language: str) -> WhisperResult:
    import mlx_whisper  # noqa: PLC0415  the engine is optional

    return mlx_whisper.transcribe(audio, path_or_hf_repo=model, language=language)


def _words(segments: Sequence[WhisperSegment]) -> tuple[Word, ...]:
    out: list[Word] = []
    for segment in segments:
        tokens = segment["text"].split()
        if not tokens:
            continue
        start, end = segment["start"], segment["end"]
        step = (end - start) / len(tokens)
        out.extend(Word(token, start + i * step, start + (i + 1) * step) for i, token in enumerate(tokens))
    return tuple(out)


class WhisperMlx:
    """One call at a time (the peak counter is process-wide). Language is fixed per instance; the default is Russian."""

    def __init__(
        self,
        model: str = MODEL,
        *,
        runtime: str,
        language: str = "ru",
        transcribe: Callable[[str, str, str], WhisperResult] = _run_whisper,
        memory: Callable[[], Memory] = MlxMemory,
    ) -> None:
        self.identity = Identity("whisper-mlx", model, runtime, {"language": language})
        self._model_id, self._language = model, language
        self._run, self._memory_factory = transcribe, memory
        self._memory: Memory | None = None
        self._lock = threading.Lock()

    def transcribe(self, audio: Path) -> Heard:
        with self._lock:
            if self._memory is None:
                self._memory = self._memory_factory()
                self._memory.cap(CACHE_MB)
            self._memory.reset_peak()
            started = time.monotonic()
            result = self._run(str(audio), self._model_id, self._language)
            seconds, peak = time.monotonic() - started, self._memory.peak_gb()
            self._memory.clear()
            return Heard(_words(result["segments"]), seconds, peak)
