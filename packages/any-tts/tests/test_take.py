"""The take logic against scripted synthesizers and transcribers: onset retry, the heard check, seeds, pace, events."""

from __future__ import annotations

from pathlib import Path
from types import SimpleNamespace
from typing import TYPE_CHECKING, cast

import numpy as np
import pytest
from any_stt import Heard, MemoryBudgetError, Slots
from any_stt.format import Word
from any_stt.testing import FakeTranscriber
from any_tts import Clip, Reference
from any_tts.adapters import FishDrama3, WhisperMlx
from any_tts.adapters.fish_drama3 import offline
from any_tts.slot import Gated, SynthesisSlots, auto_synthesize
from any_tts.take import ONSET_RETRIES, SPEECH_RETRIES, PaceBook, cut_onset, onset_level, said_right, seed_of, take
from any_tts.testing import FakeSynthesizer

if TYPE_CHECKING:
    from any_tts.adapters.whisper_mlx import WhisperResult

RATE = 1000
REF = Reference(Path("ref.wav"), "привет")


def _clip(seconds: float = 1.0, *, onset: float = 0.0, peak: float | None = None) -> Clip:
    """A tone of `seconds` whose first 10 ms hold `onset` of the peak (0: a clean fade-in start)."""
    samples = np.full(int(RATE * seconds), 0.5, dtype=np.float32)
    samples[: RATE // 100] = 0.5 * onset
    return Clip(samples, RATE, peak)


def test_onset_level_is_the_first_10ms_against_the_peak() -> None:
    assert onset_level(_clip(onset=0.0).samples, RATE) == 0.0
    assert onset_level(_clip(onset=0.4).samples, RATE) == pytest.approx(0.4)
    assert onset_level(np.zeros(100, dtype=np.float32), RATE) == 0.0


def test_cut_onset_is_over_five_percent() -> None:
    assert not cut_onset(_clip(onset=0.04).samples, RATE)
    assert cut_onset(_clip(onset=0.06).samples, RATE)


def test_seed_is_deterministic_per_voice_and_moves_with_the_retry() -> None:
    assert seed_of("anna", 0) == seed_of("anna", 0)
    assert seed_of("anna", 0) != seed_of("boris", 0)
    assert seed_of("anna", 1) == (seed_of("anna", 0) + 7919) % 2**31
    assert all(0 <= seed_of("anna", r) < 2**31 for r in range(50))


def test_take_returns_a_clean_first_take_with_the_voices_seed() -> None:
    synth = FakeSynthesizer(default=_clip())
    out = take(synth, "line", REF, voice="anna", free_seed=False, retry=0)
    assert out.samples.shape == (RATE,)
    assert synth.calls == [("line", seed_of("anna", 0))]


def test_take_free_seed_passes_none() -> None:
    synth = FakeSynthesizer(default=_clip())
    take(synth, "line", REF, voice="anna", free_seed=True, retry=0)
    assert synth.calls == [("line", None)]


def test_take_retries_a_cut_onset_with_moved_seeds_and_keeps_the_softest() -> None:
    clips = [_clip(onset=0.9), _clip(onset=0.5), _clip(onset=0.2), _clip(onset=0.7)]
    synth = FakeSynthesizer({"line": clips})
    events: list[tuple[str, dict[str, object]]] = []
    out = take(synth, "line", REF, voice="anna", free_seed=False, retry=0, on_event=lambda kind, **f: events.append((kind, f)))
    assert out is clips[2]
    assert len(synth.calls) == 1 + ONSET_RETRIES
    assert [s for _, s in synth.calls] == [seed_of("anna", n) for n in range(1 + ONSET_RETRIES)]
    assert [(k, f["attempt"], f["final"]) for k, f in events] == [
        ("onset_retry", 0, False),
        ("onset_retry", 1, False),
        ("onset_retry", 2, False),
        ("onset_retry", 3, True),
    ]


def test_take_stops_at_the_first_clean_take() -> None:
    clips = [_clip(onset=0.9), _clip(onset=0.0), _clip(onset=0.0)]
    synth = FakeSynthesizer({"line": clips})
    assert take(synth, "line", REF, voice="anna", free_seed=False, retry=0) is clips[1]
    assert len(synth.calls) == 2


def test_take_speech_retry_n_starts_its_seeds_after_the_earlier_attempts() -> None:
    synth = FakeSynthesizer(default=_clip())
    take(synth, "line", REF, voice="anna", free_seed=False, retry=2)
    assert synth.calls[0][1] == seed_of("anna", 2 * (1 + ONSET_RETRIES))


def test_take_over_the_memory_budget_raises() -> None:
    with pytest.raises(MemoryBudgetError):
        take(FakeSynthesizer(default=_clip(peak=9.0)), "line", REF, voice="anna", free_seed=False, retry=0, budget_gb=4.0)
    take(FakeSynthesizer(default=_clip(peak=3.0)), "line", REF, voice="anna", free_seed=False, retry=0, budget_gb=4.0)


def _words(text: str) -> tuple[Word, ...]:
    return tuple(Word(t, float(i), float(i) + 1) for i, t in enumerate(text.split()))


class _Hears:
    """A transcriber that hears, per call, the scripted texts in order."""

    def __init__(self, *heard: str) -> None:
        self._heard = list(heard)
        self.identity = FakeTranscriber(()).identity
        self.calls = 0

    def transcribe(self, audio: Path) -> Heard:
        assert audio.read_bytes()[:4] == b"RIFF"
        self.calls += 1
        return FakeTranscriber(_words(self._heard[min(self.calls, len(self._heard)) - 1])).transcribe(audio)


LINE = "раз два три четыре пять шесть семь"


def test_without_a_transcriber_the_first_take_is_returned() -> None:
    synth = FakeSynthesizer(default=_clip())
    said_right(synth, LINE, REF, voice="anna", free_seed=False)
    assert len(synth.calls) == 1


def test_a_take_at_the_voices_pace_is_not_transcribed() -> None:
    paces = PaceBook()
    for _ in range(2):
        paces.add("anna", 0.1)
    hears = _Hears("совсем другое")
    chars = len(LINE)
    clip = _clip(seconds=0.1 * chars)
    out = said_right(FakeSynthesizer(default=clip), LINE, REF, voice="anna", free_seed=False, transcriber=hears, paces=paces)
    assert out is clip
    assert hears.calls == 0


def test_the_pace_gate_flags_first_takes_and_slow_ones() -> None:
    paces = PaceBook()
    assert paces.suspect("anna", 0.1)  # nothing learned yet
    paces.add("anna", 0.1)
    assert paces.suspect("anna", 0.1)  # one sample is still learning
    paces.add("anna", 0.1)
    assert not paces.suspect("anna", 0.1)
    assert not paces.suspect("anna", 0.1 * 1.15)  # at the limit
    assert paces.suspect("anna", 0.1 * 1.16)
    assert paces.suspect("boris", 0.1)  # per voice, not shared


def test_a_clean_take_is_transcribed_while_the_pace_is_learned_and_kept() -> None:
    clip = _clip()
    hears = _Hears(LINE)
    events: list[str] = []
    paces = PaceBook()
    out = said_right(
        FakeSynthesizer(default=clip),
        LINE,
        REF,
        voice="anna",
        free_seed=False,
        transcriber=hears,
        paces=paces,
        on_event=lambda k, **_: events.append(k),
    )
    assert out is clip
    assert (hears.calls, events) == (1, ["heard"])
    assert paces.suspect("anna", 1.0)  # one sample recorded: still learning


def test_a_repeat_is_retried_with_a_moved_seed_then_the_good_take_is_kept() -> None:
    bad, good = _clip(2.0), _clip(1.0)
    synth = FakeSynthesizer({LINE: [bad, good]})
    hears = _Hears(LINE + " " + LINE, LINE)
    events: list[tuple[str, dict[str, object]]] = []
    out = said_right(
        synth,
        LINE,
        REF,
        voice="anna",
        free_seed=False,
        transcriber=hears,
        on_event=lambda k, **f: events.append((k, f)),
        context={"line": 7},
    )
    assert out is good
    assert [k for k, _ in events] == ["heard", "speech_retry", "heard"]
    assert events[1][1]["final"] is False
    assert events[0][1]["line"] == 7
    assert events[0][1]["voice"] == "anna"
    assert str(events[0][1]["wrong"]).startswith("repeats")
    assert events[2][1]["wrong"] is None
    assert [s for _, s in synth.calls] == [seed_of("anna", 0), seed_of("anna", 1 * (1 + ONSET_RETRIES))]


def test_when_every_take_is_wrong_the_closest_is_kept() -> None:
    clips = [_clip(1.0), _clip(1.1), _clip(1.2)]
    synth = FakeSynthesizer({LINE: clips})
    # word overlap with LINE: 0 (nothing), a repeat of half the line is not it; use "ramble" lines of rising match
    hears = _Hears("a b c d e f g h i j k l m n o p q r", LINE + " " + LINE, "x y z " * 12)
    events: list[tuple[str, dict[str, object]]] = []
    out = said_right(synth, LINE, REF, voice="anna", free_seed=False, transcriber=hears, on_event=lambda k, **f: events.append((k, f)))
    assert len(synth.calls) == 1 + SPEECH_RETRIES
    retries = [f for k, f in events if k == "speech_retry"]
    assert [f["final"] for f in retries] == [False, False, True]
    best = max(range(3), key=lambda i: cast("float", retries[i]["match"]))
    assert out is clips[best]


def test_events_come_in_order_onset_then_heard_then_speech_retry() -> None:
    cut, bad, good = _clip(onset=0.9), _clip(2.0), _clip(1.0)
    synth = FakeSynthesizer({LINE: [cut, bad, good]})
    hears = _Hears(LINE + " " + LINE, LINE)
    order: list[str] = []
    said_right(synth, LINE, REF, voice="anna", free_seed=False, transcriber=hears, on_event=lambda k, **_: order.append(k))
    assert order == ["onset_retry", "heard", "speech_retry", "heard"]


def test_pace_history_is_an_object_not_a_global() -> None:
    a, b = PaceBook(), PaceBook()
    a.add("anna", 0.1)
    a.add("anna", 0.1)
    assert not a.suspect("anna", 0.1)
    assert b.suspect("anna", 0.1)


def test_synthesis_slots_are_sized_from_memory() -> None:
    assert [auto_synthesize(ram_bytes=g * 2**30) for g in (8, 36, 48, 96, 512)] == [1, 1, 2, 4, 4]


def test_a_synthesis_slot_is_taken_and_given_back(tmp_path: Path) -> None:
    slots = SynthesisSlots(tmp_path / "leases", Slots(1, 1, 2))
    with slots():
        pass
    with slots():  # the unit came back, so a second hold does not wait
        pass


def test_fish_drama3_prefixes_the_speaker_tag_seeds_and_reports_the_peak() -> None:
    seen: dict[str, object] = {}
    seeds: list[int] = []
    cap: list[int] = []

    class Model:
        sample_rate = 44100

        def generate(self, *, text: str, ref_audio: object, ref_text: str, max_tokens: int) -> list[SimpleNamespace]:
            seen.update(text=text, ref_audio=ref_audio, ref_text=ref_text, max_tokens=max_tokens)
            return [SimpleNamespace(audio=np.ones((1, 4), dtype=np.float64)), SimpleNamespace(audio=np.zeros(2))]

    class Mem:
        def cap(self, megabytes: int) -> None:
            cap.append(megabytes)

        def reset_peak(self) -> None:
            pass

        def peak_gb(self) -> float:
            return 1.5

        def clear(self) -> None:
            pass

    loads: list[tuple[str, bool]] = []

    def loader(model: str, *, local_only: bool) -> Model:
        loads.append((model, local_only))
        return Model()

    engine = FishDrama3(
        runtime="r",
        env={"HF_HUB_OFFLINE": "1"},
        loader=loader,
        audio_loader=lambda path, rate: (path, rate),
        seeder=seeds.append,
        memory=Mem,
    )
    clip = engine.synthesize("hi", Reference(Path("v.wav"), "привет"), seed=42)
    clip = engine.synthesize("hi", Reference(Path("v.wav"), "<|speaker:0|> привет"), seed=None)
    assert loads == [("mlx-community/fish-audio-drama-3-3bit", True)]  # loaded once, offline
    assert seeds == [42]
    assert seen["ref_text"] == "<|speaker:0|> привет"
    assert (seen["ref_audio"], seen["max_tokens"], seen["text"]) == (("v.wav", 44100), 2048, "hi")
    assert clip.samples.dtype == np.float32
    assert clip.samples.shape == (6,)
    assert (clip.sample_rate, clip.peak_memory_gb, cap) == (44100, 1.5, [512])


def test_offline_reads_hf_hub_offline_like_huggingface_hub() -> None:
    assert offline({"HF_HUB_OFFLINE": "1"})
    assert offline({"HF_HUB_OFFLINE": "TRUE"})
    assert not offline({})
    assert not offline({"HF_HUB_OFFLINE": "0"})


def test_whisper_words_share_each_segments_span() -> None:
    def run(audio: str, model: str, language: str) -> WhisperResult:
        assert (model, language) == ("mlx-community/whisper-large-v3-turbo", "ru")
        return {"segments": [{"text": " привет мир", "start": 0.0, "end": 1.0}, {"text": " ", "start": 1.0, "end": 2.0}]}

    class Mem:
        def cap(self, megabytes: int) -> None: ...
        def reset_peak(self) -> None: ...
        def peak_gb(self) -> float:
            return 0.8

        def clear(self) -> None: ...

    heard = WhisperMlx(runtime="r", transcribe=run, memory=Mem).transcribe(Path("a.wav"))
    assert [(w.text, w.start, w.end) for w in heard.words] == [("привет", 0.0, 0.5), ("мир", 0.5, 1.0)]
    assert heard.peak_memory_gb == 0.8


def test_gated_synthesizer_holds_the_slot_only_while_it_synthesizes(tmp_path: Path) -> None:
    held: list[str] = []

    class Spy:
        def __init__(self) -> None:
            self.identity = FakeSynthesizer().identity

        def __call__(self) -> object:
            return self

        def __enter__(self) -> None:
            held.append("in")

        def __exit__(self, *_: object) -> None:
            held.append("out")

    inner = FakeSynthesizer(default=_clip())
    gated = Gated(inner, Spy())  # type: ignore[arg-type]  # a spy slot
    assert gated.identity == inner.identity
    assert held == []
    assert gated.synthesize("привет", REF, seed=3).sample_rate == RATE
    assert held == ["in", "out"]
    assert inner.calls == [("привет", 3)]
