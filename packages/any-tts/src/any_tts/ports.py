"""What a speech engine owes: the text-to-speech ports. The shared `Identity` comes from any-stt."""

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
    """The voice to clone: a clip of it and the words said in the clip."""

    audio: Path
    transcript: str


@dataclass(frozen=True, slots=True)
class Clip:
    """What a Synthesizer returns: mono float32 samples at `sample_rate`."""

    samples: NDArray[np.float32]
    sample_rate: int
    peak_memory_gb: float | None = None


class Synthesizer(Protocol):
    """Text in, a voice's speech out. `seed` makes the call repeatable; None leaves the sampling free."""

    identity: Identity

    def synthesize(self, text: str, ref: Reference, *, seed: int | None) -> Clip: ...
