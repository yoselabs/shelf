"""The machine-wide slot a text-to-speech call waits for: its own pool, plus one unit of any-stt's `total`.

A speech model is far larger than a transcriber (Fish Drama 3 holds about 20 GB resident), so synthesis has its own, smaller
pool; it also takes one `total` unit so a synthesis and the transcriptions never exceed what the machine can carry together.
Every process on the machine that names the same `leases_root` shares the same units.
"""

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
    """Text-to-speech calls this machine can hold at once: one per 24 GB of memory, at least 1, at most 4."""
    ram = ram_bytes if ram_bytes is not None else os.sysconf("SC_PHYS_PAGES") * os.sysconf("SC_PAGE_SIZE")
    return min(MAX_SLOTS, max(1, ram // (_GB_PER_SYNTH * 2**30)))


class SynthesisSlots:
    """`SynthesisSlots(leases_root, slots)()` holds one synthesis unit (and one `total` unit) for a `with` block."""

    def __init__(self, leases_root: Path, slots: Slots, synthesize: int = 1) -> None:
        self._leases = Leases(leases_root)
        self._wants = {POOL: synthesize, TOTAL_POOL: slots.total}
        for name, limit in self._wants.items():
            self._leases.declare(name, limit)

    def __call__(self) -> AbstractContextManager[object]:
        return self._leases.acquire_all(self._wants, label="any-tts synthesize")


class Gated:
    """A :class:`Synthesizer` whose every `synthesize` runs inside the machine-wide synthesis slot.

    `Gated(FishDrama3(...), SynthesisSlots(leases, Slots.auto()))`: a consumer gets the shared pool (and the `total` unit it
    shares with any-stt transcriptions) without touching the lease API. Everything else is the wrapped engine's.
    """

    def __init__(self, synth: Synthesizer, slots: SynthesisSlots) -> None:
        self._synth = synth
        self._slots = slots
        self.identity = synth.identity

    def synthesize(self, text: str, ref: Reference, *, seed: int | None) -> Clip:
        with self._slots():
            return self._synth.synthesize(text, ref, seed=seed)
