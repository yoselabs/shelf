"""The engines. Each adapter imports its engine lazily, so installing one never requires another."""

from any_stt.adapters.fluidaudio import FluidAudioCli, FluidAudioDiarizer
from any_stt.adapters.parakeet_mlx import ParakeetMlx
from any_stt.adapters.sherpa_embed import SherpaEmbedder
from any_stt.adapters.whisper_mlx import WhisperMlx

__all__ = ["FluidAudioCli", "FluidAudioDiarizer", "ParakeetMlx", "SherpaEmbedder", "WhisperMlx"]
