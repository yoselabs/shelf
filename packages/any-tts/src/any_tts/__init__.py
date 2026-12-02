"""Text in, a cloned voice's speech out, from swappable engines behind one small port.

- :class:`Synthesizer`: ``synthesize(text, Reference(audio, transcript), seed=...)`` returns a :class:`Clip` (mono float32 samples).
- :mod:`any_tts.take`: ``take`` (onset-cut retry) and ``said_right`` (transcribes a take with an any-stt ``Transcriber`` and
  generates again when the line was read twice or skipped words), ``PaceBook`` and the ``on_event`` callback.
- :mod:`any_tts.heard`: the word comparison ``said_right`` uses.
- :mod:`any_tts.adapters`: ``FishDrama3`` (mlx-audio), loaded on first use.
- :mod:`any_tts.testing`: ``FakeSynthesizer``.

The machine-wide slot a synthesis waits for is any-stt's: ``Speech.synthesis_slot()`` (one lease pool beside transcription).
"""

from __future__ import annotations

from any_tts.ports import Clip, Reference, Synthesizer

__all__ = ["Clip", "Reference", "Synthesizer"]
