from __future__ import annotations

import statistics
import tempfile
import time
import wave
import zlib
from collections import defaultdict
from pathlib import Path
from typing import TYPE_CHECKING, Protocol

import numpy as np
from any_stt.guard import check_peak

from any_tts import heard

if TYPE_CHECKING:
    from collections.abc import Mapping

    from any_stt.ports import Transcriber
    from numpy.typing import NDArray

    from any_tts.ports import Clip, Reference, Synthesizer

ONSET_RETRIES = 3
SPEECH_RETRIES = 2
SUSPECT = 1.15
PACE_SAMPLES = 2
ONSET_LOUD = 0.05
_SEED_STEP = 7919
_SEED_MOD = 2**31
_PCM16 = 32767

EVENTS = ("onset_retry", "heard", "speech_retry")


class OnEvent(Protocol):
    def __call__(self, kind: str, /, **fields: object) -> None: ...


def seed_of(voice: str, retry: int) -> int:
    return (zlib.crc32(voice.encode()) + _SEED_STEP * retry) % _SEED_MOD


def onset_level(samples: NDArray[np.float32], sample_rate: int) -> float:
    peak = np.abs(samples).max()
    return float(np.abs(samples[: sample_rate // 100]).max() / peak) if peak > 0 else 0.0


def cut_onset(samples: NDArray[np.float32], sample_rate: int) -> bool:
    return onset_level(samples, sample_rate) > ONSET_LOUD


class PaceBook:
    def __init__(self) -> None:
        self._seen: defaultdict[str, list[float]] = defaultdict(list)

    def add(self, voice: str, pace: float) -> None:
        self._seen[voice].append(pace)

    def suspect(self, voice: str, pace: float) -> bool:
        seen = self._seen.get(voice, [])
        return len(seen) < PACE_SAMPLES or pace > SUSPECT * statistics.median(seen)


def _emit(on_event: OnEvent | None, kind: str, voice: str, context: Mapping[str, object] | None, **fields: object) -> None:
    if on_event is not None:
        on_event(kind, voice=voice, **{**(context or {}), **fields})


def take(
    synth: Synthesizer,
    text: str,
    ref: Reference,
    *,
    voice: str,
    retry: int,
    free_seed: bool,
    on_event: OnEvent | None = None,
    context: Mapping[str, object] | None = None,
    budget_gb: float | None = None,
) -> Clip:
    takes: list[Clip] = []
    for attempt in range(1 + ONSET_RETRIES):
        seed = None if free_seed else seed_of(voice, retry * (1 + ONSET_RETRIES) + attempt)
        clip = synth.synthesize(text, ref, seed=seed)
        if budget_gb is not None:
            check_peak(clip.peak_memory_gb, budget_gb)
        takes.append(clip)
        if not cut_onset(clip.samples, clip.sample_rate):
            break
        _emit(on_event, "onset_retry", voice, context, attempt=attempt, final=attempt >= ONSET_RETRIES)
    return min(takes, key=lambda c: onset_level(c.samples, c.sample_rate))


def said_right(
    synth: Synthesizer,
    text: str,
    ref: Reference,
    *,
    voice: str,
    transcriber: Transcriber | None = None,
    free_seed: bool,
    paces: PaceBook | None = None,
    on_event: OnEvent | None = None,
    context: Mapping[str, object] | None = None,
    budget_gb: float | None = None,
) -> Clip:
    paces = paces if paces is not None else PaceBook()
    tries = 1 + (SPEECH_RETRIES if transcriber is not None else 0)
    chars = max(1, len(heard.spoken(text)))
    tried: list[tuple[float, Clip]] = []
    for attempt in range(tries):
        clip = take(
            synth, text, ref, voice=voice, retry=attempt, free_seed=free_seed, on_event=on_event, context=context, budget_gb=budget_gb
        )
        pace = len(clip.samples) / clip.sample_rate / chars
        if transcriber is None or not paces.suspect(voice, pace):
            paces.add(voice, pace)
            return clip
        started = time.monotonic()
        said = _words_heard(transcriber, clip)
        wrong, match = heard.problem(text, said)
        _emit(on_event, "heard", voice, context, seconds=time.monotonic() - started, wrong=wrong, match=match, text=said)
        if not wrong:
            paces.add(voice, pace)
            return clip
        tried.append((match, clip))
        _emit(on_event, "speech_retry", voice, context, attempt=attempt, wrong=wrong, match=match, text=said, final=attempt >= tries - 1)
    return max(tried, key=lambda t: t[0])[1]


def _words_heard(transcriber: Transcriber, clip: Clip) -> str:
    pcm = (np.clip(clip.samples, -1.0, 1.0) * _PCM16).astype("<i2")
    with tempfile.TemporaryDirectory() as tmp:
        path = Path(tmp) / "take.wav"
        with wave.open(str(path), "wb") as out:
            out.setnchannels(1)
            out.setsampwidth(2)
            out.setframerate(clip.sample_rate)
            out.writeframes(pcm.tobytes())
        return " ".join(w.text for w in transcriber.transcribe(path).words)
