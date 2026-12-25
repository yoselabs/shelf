from __future__ import annotations

import threading
import time
from typing import TYPE_CHECKING, Protocol

from any_stt.adapters.mlx_memory import CACHE_MB, Memory, MlxMemory
from any_stt.ports import Heard, Identity
from any_stt.words import Piece, words_from_pieces

if TYPE_CHECKING:
    from collections.abc import Callable, Sequence
    from pathlib import Path

MODEL = "mlx-community/parakeet-tdt-0.6b-v3"


class ParakeetToken(Protocol):
    text: str
    start: float
    end: float


class ParakeetSentence(Protocol):
    tokens: Sequence[ParakeetToken]


class ParakeetResult(Protocol):
    sentences: Sequence[ParakeetSentence]


class ParakeetModel(Protocol):
    def transcribe(self, path: str, *, chunk_duration: float, overlap_duration: float) -> ParakeetResult: ...


def _load(model: str) -> ParakeetModel:
    from parakeet_mlx import from_pretrained  # noqa: PLC0415

    return from_pretrained(model)


class ParakeetMlx:
    def __init__(
        self,
        model: str = MODEL,
        *,
        runtime: str,
        chunk_seconds: float = 120.0,
        overlap_seconds: float = 15.0,
        loader: Callable[[str], ParakeetModel] = _load,
        memory: Callable[[], Memory] = MlxMemory,
    ) -> None:
        self.identity = Identity("parakeet-mlx", model, runtime, {"chunk_seconds": chunk_seconds, "overlap_seconds": overlap_seconds})
        self._model_id, self._chunk, self._overlap = model, chunk_seconds, overlap_seconds
        self._loader, self._memory_factory = loader, memory
        self._model: ParakeetModel | None = None
        self._memory: Memory | None = None
        self._lock = threading.Lock()

    def transcribe(self, audio: Path) -> Heard:
        with self._lock:
            return self._transcribe(audio)

    def _transcribe(self, audio: Path) -> Heard:
        if self._model is None:
            self._memory = self._memory_factory()
            self._memory.cap(CACHE_MB)
            self._model = self._loader(self._model_id)
        assert self._memory is not None  # noqa: S101
        self._memory.reset_peak()
        started = time.monotonic()
        result = self._model.transcribe(str(audio), chunk_duration=self._chunk, overlap_duration=self._overlap)
        pieces = [Piece(t.text, t.start, t.end) for s in result.sentences for t in s.tokens]
        seconds, peak = time.monotonic() - started, self._memory.peak_gb()
        self._memory.clear()
        return Heard(words_from_pieces(pieces), seconds, peak)
