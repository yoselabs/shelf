from __future__ import annotations

import json
from dataclasses import asdict, dataclass
from typing import TYPE_CHECKING, Literal, TypedDict, cast

from any_frontmatter import Document
from any_versioned import Versioned
from atomic_io import atomic_write_json
from content_digest import digest

if TYPE_CHECKING:
    from collections.abc import Mapping
    from pathlib import Path

Source = Literal["local", "captions"]
_SOURCES = ("local", "captions")


class _WordRow(TypedDict):
    text: str
    start: float
    end: float
    probability: float | None
    speaker: str | None


class _SegmentRow(TypedDict):
    start: float
    end: float
    text: str
    speaker: str | None


class _SpeakerRow(TypedDict):
    name: str
    seconds: float
    words: int


class _ProvenanceRow(TypedDict):
    engine: str
    model: str
    runtime: str
    settings: dict[str, object]
    audio_sha256: str
    audio_seconds: float
    seconds: float
    peak_memory_gb: float | None
    diarizer: dict[str, str]
    made_at: str
    source: Source


class _StoredTranscript(TypedDict):
    words: list[_WordRow]
    segments: list[_SegmentRow]
    speakers: dict[str, _SpeakerRow]
    provenance: _ProvenanceRow


@dataclass(frozen=True, slots=True)
class Word:
    text: str
    start: float
    end: float
    probability: float | None = None
    speaker: str | None = None


@dataclass(frozen=True, slots=True)
class Speaker:
    name: str
    seconds: float
    words: int


def _talk(v: Speaker) -> str:
    spoken = f"{v.seconds / 60:.1f} min" if v.seconds >= 60 else f"{v.seconds:.0f} s"
    return f"{spoken}, {v.words} words"


def _clock(seconds: float) -> str:
    s = int(seconds)
    return f"{s // 3600:02d}:{s % 3600 // 60:02d}:{s % 60:02d}" if s >= 3600 else f"{s // 60:02d}:{s % 60:02d}"


def _blocks(words: tuple[Word, ...], minute: float) -> list[list[Word]]:
    out: list[list[Word]] = []
    for word in words:
        if out and out[-1][-1].speaker == word.speaker and int(out[-1][0].start // minute) == int(word.start // minute):
            out[-1].append(word)
        else:
            out.append([word])
    return out


def _agent_line(block: list[Word]) -> str:
    who = f"{block[0].speaker}: " if block[0].speaker else ""
    return f"[{_clock(block[0].start)}] {who}{' '.join(w.text for w in block)}"


def speakers_of(words: tuple[Word, ...], names: Mapping[str, str]) -> dict[str, Speaker]:
    spoken: dict[str, list[Word]] = {label: [] for label in names}
    for word in words:
        if word.speaker in spoken:
            spoken[word.speaker].append(word)
    return {
        label: Speaker(name, round(sum(w.end - w.start for w in spoken[label]), 3), len(spoken[label])) for label, name in names.items()
    }


@dataclass(frozen=True, slots=True)
class Segment:
    start: float
    end: float
    text: str
    speaker: str | None = None


def job_key(audio_sha256: str, engine: str, model: str, settings: Mapping[str, object]) -> str:
    return digest({"audio": audio_sha256, "engine": engine, "model": model, "settings": dict(settings)}, length=16)


@dataclass(frozen=True, slots=True)
class Provenance:
    engine: str
    model: str
    runtime: str
    settings: dict[str, object]
    audio_sha256: str
    audio_seconds: float
    seconds: float
    peak_memory_gb: float | None
    diarizer: dict[str, str]
    made_at: str
    source: Source = "local"

    @property
    def key(self) -> str:
        return job_key(self.audio_sha256, self.engine, self.model, self.settings)


@dataclass(frozen=True, slots=True)
class Transcript:
    words: tuple[Word, ...]
    segments: tuple[Segment, ...]
    speakers: dict[str, Speaker]
    provenance: Provenance

    @property
    def text(self) -> str:
        return " ".join(w.text for w in self.words)

    def to_text(self) -> str:
        lines = []
        for seg in self.segments:
            seconds = int(seg.start)
            clock = (
                f"{seconds // 3600:02d}:{seconds % 3600 // 60:02d}:{seconds % 60:02d}"
                if seconds >= 3600
                else f"{seconds // 60:02d}:{seconds % 60:02d}"
            )
            who = f"{seg.speaker}: " if seg.speaker else ""
            lines.append(f"[{clock}] {who}{seg.text}\n")
        return "".join(lines)

    def to_agent_text(self, *, minute: float = 60.0) -> str:
        p = self.provenance
        diarized = p.diarizer.get("status") == "ok"
        head = [
            "---",
            f"audio_seconds: {round(p.audio_seconds, 1)}",
            f"speakers: {len(self.speakers)}" if diarized else "speakers: not_run",
            f"transcriber: {p.model}",
            "---",
        ]
        return "\n".join([*head, *(_agent_line(block) for block in _blocks(self.words, minute))]) + "\n"

    def to_markdown(self) -> Document:
        p, d = self.provenance, self.provenance.diarizer
        header: dict[str, object] = {
            "audio_seconds": round(p.audio_seconds, 1),
            "speakers": {label: v.name for label, v in self.speakers.items()},
            "speaker_talk": {label: _talk(v) for label, v in self.speakers.items()},
            "diarizer": d["model"] if d.get("status") == "ok" else d.get("status", "not_run"),
            "transcribed_at": p.made_at,
            "transcriber": p.model,
            "transcriber_runtime": p.runtime,
        }
        return Document(frontmatter=header, body="\n".join(f"{line}\n" for line in self.to_text().splitlines()))

    def to_json(self) -> dict[str, object]:
        body = asdict(self)
        for item in (*body["words"], *body["segments"]):
            item["start"], item["end"] = round(item["start"], 3), round(item["end"], 3)
        body["provenance"]["key"] = self.provenance.key
        return _STORED.stamp(body)

    @classmethod
    def from_json(cls, raw: Mapping[str, object]) -> Transcript:
        stored = cast("_StoredTranscript", _STORED.read(raw))
        p = stored["provenance"]
        if p["source"] not in _SOURCES:
            message = f"source {p['source']!r} is not one of {_SOURCES}"
            raise ValueError(message)
        provenance = Provenance(
            engine=p["engine"],
            model=p["model"],
            runtime=p["runtime"],
            settings=dict(p["settings"]),
            audio_sha256=p["audio_sha256"],
            audio_seconds=p["audio_seconds"],
            seconds=p["seconds"],
            peak_memory_gb=p["peak_memory_gb"],
            diarizer=dict(p["diarizer"]),
            made_at=p["made_at"],
            source=p["source"],
        )
        words = tuple(Word(w["text"], w["start"], w["end"], w["probability"], w["speaker"]) for w in stored["words"])
        return cls(
            words=words,
            segments=tuple(Segment(s["start"], s["end"], s["text"], s["speaker"]) for s in stored["segments"]),
            speakers={label: Speaker(v["name"], v["seconds"], v["words"]) for label, v in stored["speakers"].items()},
            provenance=provenance,
        )

    def save(self, path: Path) -> None:
        atomic_write_json(path, self.to_json())

    @classmethod
    def load(cls, path: Path) -> Transcript:
        return cls.from_json(json.loads(path.read_text(encoding="utf-8")))


def _v1_to_v2(body: dict[str, object]) -> dict[str, object]:
    rows = cast("list[_WordRow]", body["words"])
    words = tuple(Word(w["text"], w["start"], w["end"], w["probability"], w["speaker"]) for w in rows)
    names = cast("dict[str, str]", body["speakers"])
    return {**body, "speakers": {label: asdict(s) for label, s in speakers_of(words, names).items()}}


_STORED = Versioned(current=2, migrations={1: _v1_to_v2})
