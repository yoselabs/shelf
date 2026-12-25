"""The `any-stt` command: the composition root that turns flags into engines.

Verbs: ``transcribe`` one file, ``text`` print one as markdown, ``drain`` a folder (N workers, inside the machine slots),
``embed`` a voice, ``match`` a clip to it.
"""

from __future__ import annotations

import asyncio
import json
import math
import os
import re
import sys
from dataclasses import dataclass
from importlib.metadata import version
from pathlib import Path
from typing import TYPE_CHECKING, Annotated, Literal

import app_dirs
from verb_cli import POSITIONAL, VerbCli

from any_stt.defaults import find_fluidaudio, runtime_of
from any_stt.drain import Drain, Job
from any_stt.format import Transcript
from any_stt.guard import DEFAULT_BUDGET_GB
from any_stt.pipeline import Pipeline
from any_stt.ports import Voice
from any_stt.setup import SetupError, install_fluidaudio
from any_stt.speech import Slots, Speech, default_out

if TYPE_CHECKING:
    from collections.abc import Callable, Sequence

    from any_stt.ports import Diarizer, Transcriber, VoiceEmbedder

EngineName = Literal["fluidaudio", "parakeet-mlx"]
APP = "any-stt"


@dataclass(frozen=True)
class Help:
    """A flag's help line, in the shape verb-cli reads from `Annotated` metadata (duck-typed, so no pydantic here)."""

    description: str
    alias: str | None = None


@dataclass(frozen=True)
class Settings:
    """Shared by every verb."""

    engine: Annotated[EngineName, Help("speech engine; another one is used only when named, never as a fallback (default: fluidaudio)")] = (
        "fluidaudio"
    )
    diarize: Annotated[bool, Help("also label who speaks (default: off); a failure keeps the words, says why on stderr, exits 0")] = False
    diarize_threshold: Annotated[
        float | None,
        Help("diarizer speaker activity threshold (default: the model's 0.5); the model has 8 speaker slots and no speaker-count option"),
    ] = None
    model_version: Annotated[Literal["v3", "ultra"], Help("fluidaudio ASR model version (default: v3)")] = "v3"
    fluidaudio_bin: Annotated[Path | None, Help("path of fluidaudiocli (default: env, `any-stt setup fluidaudio`, PATH)")] = None
    voice_model: Annotated[Path | None, Help("sherpa-onnx speaker model (.onnx); needed by embed and match")] = None
    budget_gb: Annotated[
        float,
        Help(
            f"a child process (transcriber or diarizer) is killed above this much memory (default: {DEFAULT_BUDGET_GB:g}); "
            "the diarizer needed over 5.1 GB for 3 h of audio, so give long files more"
        ),
    ] = DEFAULT_BUDGET_GB
    transcribe_slots: Annotated[int | None, Help("machine-wide transcribe units (default: sized from the machine)")] = None
    diarize_slots: Annotated[int | None, Help("machine-wide diarize units (default: sized from the machine)")] = None
    total_slots: Annotated[int | None, Help("machine-wide units across both (default: sized from the machine)")] = None
    workers: Annotated[int, Help("drain only: files worked at once (default: 2)")] = 2


def make_transcriber(s: Settings) -> Transcriber:
    if s.engine == "fluidaudio":
        from any_stt.adapters import FluidAudioCli  # noqa: PLC0415  only the chosen engine is imported

        binary = _fluidaudio_bin(s)
        return FluidAudioCli(binary, runtime=runtime_of(binary), model_version=s.model_version, budget_gb=s.budget_gb)
    from any_stt.adapters import ParakeetMlx  # noqa: PLC0415

    return ParakeetMlx(runtime=f"parakeet-mlx-{version('parakeet-mlx')}")


def make_diarizer(s: Settings) -> Diarizer | None:
    if not s.diarize:
        return None
    from any_stt.adapters import FluidAudioDiarizer  # noqa: PLC0415

    binary = _fluidaudio_bin(s)
    return FluidAudioDiarizer(binary, runtime=runtime_of(binary), budget_gb=s.budget_gb, threshold=s.diarize_threshold)


def make_embedder(s: Settings) -> VoiceEmbedder:
    from any_stt.adapters import SherpaEmbedder  # noqa: PLC0415

    if s.voice_model is None:
        message = "--voice-model is needed: the path of a sherpa-onnx speaker model (.onnx)"
        raise SystemExit(message)
    return SherpaEmbedder(s.voice_model, runtime=f"sherpa-onnx-{version('sherpa-onnx')}")


def _fluidaudio_bin(s: Settings) -> Path:
    return s.fluidaudio_bin or find_fluidaudio(os.environ, Path.home())


def _warn_if_diarizer_failed(transcript: Transcript) -> None:
    """The transcript is kept without speakers (exit code 0); the reason and the fix go to stderr so the caller can see it."""
    d = transcript.provenance.diarizer
    if d.get("status") != "failed":
        return
    detail = d.get("detail", "")
    used = re.search(r"using ([\d.]+) GB, over the ([\d.]+) GB budget", detail)
    if used:
        fix = f"rerun with --budget-gb {math.ceil(float(used[1]) * 1.25)}"
        sys.stderr.write(f"diarizer failed: {used[1]} GB used, budget {used[2]} GB; {fix} (the transcript has no speakers)\n")
    else:
        sys.stderr.write(f"diarizer failed: {detail or 'unknown reason'} (the transcript has no speakers)\n")


def make_pipeline(s: Settings) -> Pipeline:
    return Pipeline(make_transcriber(s), make_diarizer(s), budget_gb=s.budget_gb)


def _slots(s: Settings) -> Slots:
    auto = Slots.auto()
    return Slots(s.transcribe_slots or auto.transcribe, s.diarize_slots or auto.diarize, s.total_slots or auto.total)


_DOCS = {
    "setup": "Build FluidAudio's command line at the pinned commit and install it, so no path flag is ever needed.",
    "transcribe": "Transcribe one audio file into one JSON file (default: beside the audio, `<stem>.stt.json`); --diarize adds speakers.",
    "text": "Print a stored transcript as markdown: a front-matter header, then one `[MM:SS] S1: text` turn per paragraph.",
    "drain": "Transcribe every audio file under ROOT without a current transcript, one model per machine.",
    "embed": "Embed a voice (a clip, or START to END seconds of it) and save it to OUT.",
    "match": "Print how alike a clip's voice is to a saved voice (1 is identical); compare against a threshold you calibrated.",
}


def _speech(build: Callable[[Settings], Pipeline], leases_root: Callable[[], Path], s: Settings) -> Speech:
    return Speech(build(s), leases_root(), _slots(s))


def _verbs(
    build: Callable[[Settings], Pipeline], embedder: Callable[[Settings], VoiceEmbedder], leases_root: Callable[[], Path]
) -> dict[str, Callable[..., int]]:
    def transcribe(
        audio: Annotated[Path, POSITIONAL, Help("the audio file")],
        settings: Settings,
        out: Annotated[Path | None, Help("where to write the JSON (default: beside the audio, `<stem>.stt.json`)")] = None,
        *,
        agent: Annotated[bool, Help("print the agent text (`[MM:SS] S1: text` per speaker per minute) instead of the JSON's path")] = False,
    ) -> int:
        """Transcribe one audio file into one JSON file (default: beside the audio, `<stem>.stt.json`); --diarize adds speakers."""
        transcript = asyncio.run(_speech(build, leases_root, settings).transcribe(audio, out))
        if settings.diarize:
            _warn_if_diarizer_failed(transcript)
        sys.stdout.write(transcript.to_agent_text() if agent else f"{out or default_out(audio)}\n")
        return 0

    def drain(root: Annotated[Path, POSITIONAL], settings: Settings, pattern: str = "**/audio.*", out_name: str = "stt.json") -> int:
        """Transcribe every audio file under ROOT without a current transcript, one model per machine."""

        def scan() -> list[Job]:
            return [Job(a, a.with_name(out_name)) for a in sorted(root.glob(pattern)) if a.is_file()]

        report = asyncio.run(Drain(scan=scan, speech=_speech(build, leases_root, settings), workers=settings.workers).run())
        sys.stdout.write(json.dumps({"done": len(report.done), "failed": len(report.failed), "skipped": len(report.skipped)}) + "\n")
        return 1 if report.failed else 0

    def embed(
        audio: Annotated[Path, POSITIONAL], settings: Settings, out: Path, start: float | None = None, end: float | None = None
    ) -> int:
        """Embed a voice (a clip, or START to END seconds of it) and save it to OUT."""
        voice = embedder(settings).embed(audio, start=start, end=end)
        out.write_text(json.dumps({"model": voice.model, "vector": list(voice.vector)}), encoding="utf-8")
        return 0

    def match(
        audio: Annotated[Path, POSITIONAL], settings: Settings, voice: Path, start: float | None = None, end: float | None = None
    ) -> int:
        """Print how alike a clip's voice is to a saved voice (1 is identical); compare against a threshold you calibrated."""
        saved = json.loads(voice.read_text(encoding="utf-8"))
        known = Voice(saved["model"], tuple(saved["vector"]))
        sys.stdout.write(f"{embedder(settings).embed(audio, start=start, end=end).similarity(known):.4f}\n")
        return 0

    def text(
        file: Annotated[Path, POSITIONAL],
        *,
        agent: Annotated[bool, Help("the compact agent text: speaker lines joined, a new line every minute")] = False,
    ) -> int:
        """Print a stored transcript as markdown: a front-matter header, then one `[MM:SS] S1: text` turn per paragraph."""
        transcript = Transcript.load(file)
        sys.stdout.write(transcript.to_agent_text() if agent else str(transcript.to_markdown()))
        return 0

    def setup(what: Annotated[Literal["fluidaudio"], POSITIONAL]) -> int:
        """Build FluidAudio's command line at the pinned commit and install it, so no path flag is ever needed."""
        try:
            target = install_fluidaudio(os.environ, Path.home())
        except SetupError as error:
            sys.stderr.write(f"{error}\n")
            return 1
        sys.stdout.write(f"{what}: {target}\n")
        return 0

    return {"setup": setup, "transcribe": transcribe, "text": text, "drain": drain, "embed": embed, "match": match}


def main(
    argv: Sequence[str] | None = None,
    *,
    build: Callable[[Settings], Pipeline] = make_pipeline,
    embedder: Callable[[Settings], VoiceEmbedder] = make_embedder,
    leases_root: Callable[[], Path] = lambda: app_dirs.state_dir(APP) / "leases",
) -> int:
    cli = VerbCli(_verbs(build, embedder, leases_root), shared=Settings, docs=_DOCS)
    return cli.parse(argv, prog=APP).exit_code()


def run() -> None:
    sys.exit(main())


__all__ = ["Settings", "main", "make_pipeline"]
