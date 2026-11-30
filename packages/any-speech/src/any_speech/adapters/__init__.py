"""The engines. Each adapter imports its engine lazily, so installing one never requires another."""

from any_speech.adapters.fish_drama3 import FishDrama3
from any_speech.adapters.fluidaudio import FluidAudioCli, FluidAudioDiarizer
from any_speech.adapters.parakeet_mlx import ParakeetMlx
from any_speech.adapters.sherpa_embed import SherpaEmbedder
from any_speech.adapters.whisper_mlx import WhisperMlx

__all__ = ["FishDrama3", "FluidAudioCli", "FluidAudioDiarizer", "ParakeetMlx", "SherpaEmbedder", "WhisperMlx"]
