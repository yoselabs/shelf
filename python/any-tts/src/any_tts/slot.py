from __future__ import annotations

import os
from typing import TYPE_CHECKING

from any_lease import Leases
from any_stt.speech import MAX_SLOTS, TOTAL_POOL

if TYPE_CHECKING:
    from contextlib import AbstractContextManager
    from pathlib import Path

    from any_stt import Slots

    from any_tts.ports import Clip, Reference, Synthesizer

POOL = "any-tts-synthesize"
_GB_PER_SYNTH = 24


def auto_synthesize(*, ram_bytes: int | None = None) -> int:
    ram = ram_bytes if ram_bytes is not None else os.sysconf("SC_PHYS_PAGES") * os.sysconf("SC_PAGE_SIZE")
    return min(MAX_SLOTS, max(1, ram // (_GB_PER_SYNTH * 2**30)))


class SynthesisSlots:
    def __init__(self, leases_root: Path, slots: Slots, synthesize: int = 1) -> None:
        self._leases = Leases(leases_root)
        self._wants = {POOL: synthesize, TOTAL_POOL: slots.total}
        for name, limit in self._wants.items():
            self._leases.declare(name, limit)

    def __call__(self) -> AbstractContextManager[object]:
        return self._leases.acquire_all(self._wants, label="any-tts synthesize")


class Gated:
    def __init__(self, synth: Synthesizer, slots: SynthesisSlots) -> None:
        self._synth = synth
        self._slots = slots
        self.identity = synth.identity

    def synthesize(self, text: str, ref: Reference, *, seed: int | None) -> Clip:
        with self._slots():
            return self._synth.synthesize(text, ref, seed=seed)
