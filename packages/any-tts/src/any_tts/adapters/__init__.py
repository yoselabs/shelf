"""The speech engines. Each adapter imports its engine lazily, so installing one never requires another."""

from any_tts.adapters.fish_drama3 import FishDrama3

__all__ = ["FishDrama3"]
