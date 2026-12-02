"""One line of speech with a clean start and the right words: the take logic of the perform voicebox, as pure functions.

`take` generates again while the clip starts mid-sound; `said_right` transcribes a suspiciously long take with a
`Transcriber` and generates again with a moved seed when it read the line twice or skipped words. Both report what
they did through `on_event(kind, **fields)` (kinds in :data:`EVENTS`) instead of logging or counting.
Needs numpy: it is a dependency of any-tts.
"""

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

ONSET_RETRIES = 3  # extra generations when the first sound is cut
SPEECH_RETRIES = 2  # extra takes when the words are wrong (a repeat, skipped words)
SUSPECT = 1.15  # a take this much longer than the voice's usual pace per character gets transcribed
PACE_SAMPLES = 2  # takes per voice transcribed anyway, to learn its pace
ONSET_LOUD = 0.05  # first 10 ms over this share of the peak: no lead-in, a clipped first sound
_SEED_STEP = 7919
_SEED_MOD = 2**31
_PCM16 = 32767

EVENTS = ("onset_retry", "heard", "speech_retry")
"""`onset_retry`(attempt, final): the first sound was cut; `final` means the softest start was kept.
`heard`(seconds, wrong, match, text): a take was transcribed; `wrong` is None when it said the line.
`speech_retry`(attempt, wrong, match, text, final): the words were wrong; `final` means the closest take was kept.
Every event also carries `voice` and the caller's `context` fields."""


class OnEvent(Protocol):
    def __call__(self, kind: str, /, **fields: object) -> None: ...


def seed_of(voice: str, retry: int) -> int:
    """The voice's own random seed, moved for each retry.

    The model samples every frame, so each call rolls a slightly different person from the same reference. Every
    turn of a voice starting from the same seed keeps its lines closer (ECAPA 0.71 free, 0.74 seeded). A retry with
    the same seed would repeat the same bad take, so it moves the seed.
    """
    return (zlib.crc32(voice.encode()) + _SEED_STEP * retry) % _SEED_MOD


def onset_level(samples: NDArray[np.float32], sample_rate: int) -> float:
    """The loudest sample of the first 10 ms, relative to the peak."""
    peak = np.abs(samples).max()
    return float(np.abs(samples[: sample_rate // 100]).max() / peak) if peak > 0 else 0.0


def cut_onset(samples: NDArray[np.float32], sample_rate: int) -> bool:
    """True when the first 10 ms are already loud (over 5% of the peak): a clipped first sound."""
    return onset_level(samples, sample_rate) > ONSET_LOUD


class PaceBook:
    """Seconds per spoken character of each voice's accepted takes: what a normal take of that voice sounds like."""

    def __init__(self) -> None:
        self._seen: defaultdict[str, list[float]] = defaultdict(list)

    def add(self, voice: str, pace: float) -> None:
        self._seen[voice].append(pace)

    def suspect(self, voice: str, pace: float) -> bool:
        """Worth transcribing: one of the voice's first takes, or slower per character than its usual pace.

        A repeat (the model reading a line or its tail twice) makes the take long for its text, so a take at the
        voice's usual pace is not transcribed; the first few are, to learn that pace.
        """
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
    """One generation of a line with a clean start; `retry` counts the caller's earlier attempts.

    The model sometimes drops a line's first sound: the clip starts mid-word. Sampling differs per call, so generate
    again, and keep the softest start if none is clean. `free_seed` leaves the sampling unseeded. A clip whose
    `peak_memory_gb` is over `budget_gb` raises MemoryBudgetError.
    """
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
    """A take that says the line's words: the model sometimes reads a line, or its tail, twice.

    With a `transcriber`, a take slower per character than the voice's usual pace (`paces`) is transcribed and
    compared with `text`; a wrong one is generated again with a moved seed, up to SPEECH_RETRIES times, then the
    closest take is kept. Without one, the first take is returned. `paces` learns from every accepted take.
    """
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
    """The words the transcriber hears in the clip, written to a throwaway 16-bit WAV (stdlib only)."""
    pcm = (np.clip(clip.samples, -1.0, 1.0) * _PCM16).astype("<i2")
    with tempfile.TemporaryDirectory() as tmp:
        path = Path(tmp) / "take.wav"
        with wave.open(str(path), "wb") as out:
            out.setnchannels(1)
            out.setsampwidth(2)
            out.setframerate(clip.sample_rate)
            out.writeframes(pcm.tobytes())
        return " ".join(w.text for w in transcriber.transcribe(path).words)
