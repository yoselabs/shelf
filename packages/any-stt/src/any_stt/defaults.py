from __future__ import annotations

import contextlib
from pathlib import Path
from typing import TYPE_CHECKING

import app_dirs
from child_env import NotFound, find
from content_digest import digest_file

from any_stt.adapters import FluidAudioCli, FluidAudioDiarizer
from any_stt.errors import AnySpeechError
from any_stt.pipeline import Pipeline
from any_stt.setup import BINARY, COMMIT_SUFFIX, installed_binary
from any_stt.speech import Slots, Speech

if TYPE_CHECKING:
    from collections.abc import Mapping

    from any_stt.format import Transcript
    from any_stt.ports import Diarizer, Transcriber

FLUIDAUDIO_ENV = "ANY_STT_FLUIDAUDIO_BIN"
APP = "any-stt"


class EngineMissingError(AnySpeechError):
    pass


def find_fluidaudio(env: Mapping[str, str], home: Path) -> Path:
    named = env.get(FLUIDAUDIO_ENV)
    candidates = [Path(named)] if named else []
    candidates.append(installed_binary(env, home))
    with contextlib.suppress(NotFound):
        candidates.append(find(BINARY, env).path)
    candidates.append(home / ".local" / "bin" / BINARY)
    for path in candidates:
        if path.is_file():
            return path
    message = (
        "the default engine, FluidAudio's `fluidaudiocli`, was not found. Run `any-stt setup fluidaudio` (it builds "
        "`swift build -c release --product fluidaudiocli` at the pinned commit and needs Xcode's Swift), or build it yourself "
        f"and put it on PATH, in ~/.local/bin, or set {FLUIDAUDIO_ENV} to its path. To use another engine, pass it by name (for example "
        "any_stt.adapters.ParakeetMlx) as `transcriber=`: nothing falls back to it on its own."
    )
    raise EngineMissingError(message)


def runtime_of(binary: Path) -> str:
    marker = binary.with_name(binary.name + COMMIT_SUFFIX)
    commit = marker.read_text(encoding="utf-8").strip()[:8] if marker.is_file() else "unknown"
    return f"fluidaudio-{commit}+{digest_file(binary, length=12)}"


def default_transcriber(*, env: Mapping[str, str], home: Path) -> Transcriber:
    binary = find_fluidaudio(env, home)
    return FluidAudioCli(binary, runtime=runtime_of(binary))


def default_diarizer(*, env: Mapping[str, str], home: Path) -> Diarizer:
    binary = find_fluidaudio(env, home)
    return FluidAudioDiarizer(binary, runtime=runtime_of(binary))


def default_speech(
    *,
    transcriber: Transcriber | None = None,
    diarizer: Diarizer | None = None,
    slots: Slots | None = None,
    leases_root: Path | None = None,
    env: Mapping[str, str],
    home: Path,
) -> Speech:
    chosen = transcriber if transcriber is not None else default_transcriber(env=env, home=home)
    root = leases_root if leases_root is not None else app_dirs.state_dir(APP, env=env, home=home) / "leases"
    root.mkdir(parents=True, exist_ok=True)
    return Speech(Pipeline(chosen, diarizer), root, slots if slots is not None else Slots.auto())


async def transcribe(
    audio: Path,
    out: Path | None = None,
    *,
    transcriber: Transcriber | None = None,
    slots: Slots | None = None,
    leases_root: Path | None = None,
    env: Mapping[str, str],
    home: Path,
) -> Transcript:
    speech = default_speech(transcriber=transcriber, slots=slots, leases_root=leases_root, env=env, home=home)
    return await speech.transcribe(audio, out)


async def transcribe_with_speakers(
    audio: Path,
    out: Path | None = None,
    *,
    transcriber: Transcriber | None = None,
    diarizer: Diarizer | None = None,
    slots: Slots | None = None,
    leases_root: Path | None = None,
    env: Mapping[str, str],
    home: Path,
) -> Transcript:
    voices = diarizer if diarizer is not None else default_diarizer(env=env, home=home)
    speech = default_speech(transcriber=transcriber, diarizer=voices, slots=slots, leases_root=leases_root, env=env, home=home)
    return await speech.transcribe(audio, out)
