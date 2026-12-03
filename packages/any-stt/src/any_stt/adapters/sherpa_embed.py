"""A voice embedding from sherpa-onnx's speaker models, on the CPU."""

from __future__ import annotations

import math
from array import array
from typing import TYPE_CHECKING, Protocol

from stream_proc import capture

from any_stt.ports import Identity, Voice

if TYPE_CHECKING:
    from collections.abc import Callable, Iterable
    from pathlib import Path

_RATE = 16000
_DECODE_TIMEOUT = 3600.0


def decode_f32(audio: Path, start: float | None, end: float | None) -> list[float]:
    """The span of `audio` as 16 kHz mono float samples, through ffmpeg."""
    span = [] if start is None else ["-ss", str(start)]
    if end is not None:
        span += ["-t", str(end - (start or 0.0))]
    done = capture(
        ["ffmpeg", "-v", "error", *span, "-i", str(audio), "-f", "f32le", "-ac", "1", "-ar", str(_RATE), "-"], timeout=_DECODE_TIMEOUT
    )
    if done.exit != 0:
        message = f"ffmpeg failed on {audio} (exit {done.exit}): {done.err_text.strip()[-300:]}"
        raise RuntimeError(message)
    samples = array("f")
    samples.frombytes(done.out)
    return list(samples)


class SherpaStream(Protocol):
    """The slice of a sherpa_onnx stream used here."""

    def accept_waveform(self, sample_rate: int, waveform: list[float], /) -> None: ...
    def input_finished(self) -> None: ...


class SherpaExtractor(Protocol):
    """The slice of sherpa_onnx's speaker-embedding extractor used here."""

    def create_stream(self) -> SherpaStream: ...
    def compute(self, stream: SherpaStream, /) -> Iterable[float]: ...


def _extractor(model: Path) -> SherpaExtractor:
    import sherpa_onnx  # noqa: PLC0415  the engine is optional

    config = sherpa_onnx.SpeakerEmbeddingExtractorConfig(model=str(model), num_threads=2)
    return sherpa_onnx.SpeakerEmbeddingExtractor(config)


class SherpaEmbedder:
    def __init__(
        self,
        model: Path,
        *,
        runtime: str,
        extractor: Callable[[Path], SherpaExtractor] = _extractor,
        decode: Callable[[Path, float | None, float | None], list[float]] = decode_f32,
    ) -> None:
        self.identity = Identity("sherpa-onnx", model.stem, runtime)
        self._model = model
        self._extractor_factory, self._decode = extractor, decode
        self._extractor: SherpaExtractor | None = None

    def embed(self, audio: Path, *, start: float | None = None, end: float | None = None) -> Voice:
        if self._extractor is None:
            self._extractor = self._extractor_factory(self._model)
        stream = self._extractor.create_stream()
        stream.accept_waveform(_RATE, self._decode(audio, start, end))
        stream.input_finished()
        vector = [float(x) for x in self._extractor.compute(stream)]
        norm = math.sqrt(sum(x * x for x in vector)) or 1.0
        return Voice(self.identity.model, tuple(x / norm for x in vector))
