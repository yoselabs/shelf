"""The speech engines and the transcriber that checks a take; each adapter imports its engine lazily."""

from any_tts.adapters.fish_drama3 import FishDrama3
from any_tts.adapters.whisper_mlx import WhisperMlx

__all__ = ["FishDrama3", "WhisperMlx"]
