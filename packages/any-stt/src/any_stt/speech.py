from __future__ import annotations

import asyncio
import os
from dataclasses import dataclass, replace
from typing import TYPE_CHECKING

from any_lease import Leases
from process_lock import ProcessLock

from any_stt.format import Transcript

if TYPE_CHECKING:
    from contextlib import AbstractContextManager
    from pathlib import Path

    from any_stt.pipeline import Pipeline


_GB_PER_CALL = 12
MAX_SLOTS = 4
TOTAL_POOL = "any-stt-total"


@dataclass(frozen=True, slots=True)
class Slots:
    transcribe: int
    diarize: int
    total: int

    @classmethod
    def auto(cls, *, ram_bytes: int | None = None) -> Slots:
        ram = ram_bytes if ram_bytes is not None else os.sysconf("SC_PHYS_PAGES") * os.sysconf("SC_PAGE_SIZE")
        total = min(MAX_SLOTS, max(1, ram // (_GB_PER_CALL * 2**30)))
        return cls(transcribe=total, diarize=max(1, total // 2), total=total)


def default_out(audio: Path) -> Path:
    return audio.with_name(audio.stem + ".stt.json")


async def _acquire_claim(target: Path) -> ProcessLock:
    acquiring = asyncio.ensure_future(asyncio.to_thread(ProcessLock.acquire_exclusive, claim_path(target), timeout=None))
    try:
        return await asyncio.shield(acquiring)
    except asyncio.CancelledError:
        acquiring.add_done_callback(lambda done: done.cancelled() or done.exception() or done.result().release())
        raise


def claim_path(out: Path) -> Path:
    return out.with_name(out.name + ".claim")


MAX_DIARIZER_TRIES = 3


async def is_current(out: Path, pipeline: Pipeline, audio: Path) -> bool:
    try:
        stored = await asyncio.to_thread(Transcript.load, out)
        if stored.provenance.key != await asyncio.to_thread(pipeline.key_for, audio):
            return False
    except (OSError, ValueError, KeyError):
        return False
    return not (pipeline.diarizer is not None and _tries_left(stored))


def _failed_tries(transcript: Transcript) -> int:
    d = transcript.provenance.diarizer
    return int(d.get("tries", "1")) if d.get("status") == "failed" else 0


def _tries_left(transcript: Transcript) -> bool:
    return 0 < _failed_tries(transcript) < MAX_DIARIZER_TRIES


class Speech:
    def __init__(self, pipeline: Pipeline, leases_root: Path, slots: Slots) -> None:
        self._leases = Leases(leases_root)
        self.slots = slots
        self.pipeline = pipeline.gated(self._slot)
        for name, limit in self._pools().items():
            self._leases.declare(name, limit)

    def _pools(self) -> dict[str, int]:
        s = self.slots
        return {
            "any-stt-transcribe": s.transcribe,
            "any-stt-diarize": s.diarize,
            TOTAL_POOL: s.total,
        }

    def _slot(self, kind: str) -> AbstractContextManager[object]:
        pools = self._pools()
        wants = {f"any-stt-{kind}": pools[f"any-stt-{kind}"], TOTAL_POOL: pools[TOTAL_POOL]}
        return self._leases.acquire_all(wants, label=f"any-stt {kind}")

    async def run(self, audio: Path) -> Transcript:
        return await self.pipeline.run(audio)

    async def transcribe(self, audio: Path, out: Path | None = None) -> Transcript:
        target = out if out is not None else default_out(audio)
        lock = await _acquire_claim(target)
        try:
            return await self.fulfil(audio, target)
        finally:
            lock.release()

    async def fulfil(self, audio: Path, out: Path) -> Transcript:
        if await is_current(out, self.pipeline, audio):
            return await asyncio.to_thread(Transcript.load, out)
        transcript = self._counted(await self.pipeline.run(audio), await self._tries_so_far(out, audio))
        await asyncio.to_thread(transcript.save, out)
        return transcript

    async def _tries_so_far(self, out: Path, audio: Path) -> int:
        try:
            stored = await asyncio.to_thread(Transcript.load, out)
            same = stored.provenance.key == await asyncio.to_thread(self.pipeline.key_for, audio)
        except (OSError, ValueError, KeyError):
            return 0
        return _failed_tries(stored) if same else 0

    @staticmethod
    def _counted(transcript: Transcript, before: int) -> Transcript:
        diarizer = transcript.provenance.diarizer
        if diarizer.get("status") != "failed":
            return transcript
        counted = {**diarizer, "tries": str(before + 1)}
        return replace(transcript, provenance=replace(transcript.provenance, diarizer=counted))
