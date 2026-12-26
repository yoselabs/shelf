from __future__ import annotations

from dataclasses import dataclass
from typing import TYPE_CHECKING, Protocol

if TYPE_CHECKING:
    from pathlib import Path

    import numpy as np
    from any_stt.ports import Identity
    from numpy.typing import NDArray


@dataclass(frozen=True, slots=True)
class Reference:
    audio: Path
    transcript: str


@dataclass(frozen=True, slots=True)
class Clip:
    samples: NDArray[np.float32]
    sample_rate: int
    peak_memory_gb: float | None = None


class Synthesizer(Protocol):
    identity: Identity

    def synthesize(self, text: str, ref: Reference, *, seed: int | None) -> Clip: ...
