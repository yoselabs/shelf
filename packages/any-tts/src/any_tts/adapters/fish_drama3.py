"""Fish Audio Drama 3 (3-bit) on MLX, via mlx-audio: one voice cloned from a reference clip, in this process, cache-capped."""

from __future__ import annotations

import threading
from typing import TYPE_CHECKING, Protocol

from any_stt.adapters.mlx_memory import CACHE_MB, Memory, MlxMemory
from any_stt.ports import Identity

from any_tts.ports import Clip

if TYPE_CHECKING:
    from collections.abc import Callable, Iterable, Mapping

    from numpy.typing import ArrayLike

    from any_tts.ports import Reference

MODEL = "mlx-community/fish-audio-drama-3-3bit"
SPEAKER_TAG = "<|speaker:0|> "  # Drama 3 reference transcripts carry a speaker tag; one voice per call is speaker 0
MAX_TOKENS = 2048
_OFFLINE = frozenset({"1", "true", "yes", "on"})


def offline(env: Mapping[str, str]) -> bool:
    """Whether the environment forbids the network (HF_HUB_OFFLINE), as huggingface_hub reads it."""
    return env.get("HF_HUB_OFFLINE", "").strip().lower() in _OFFLINE


class FishResult(Protocol):
    audio: ArrayLike


class FishModel(Protocol):
    """The slice of mlx-audio's model used here. `ref_audio` is an mlx array this package only passes along."""

    sample_rate: int

    def generate(self, *, text: str, ref_audio: object, ref_text: str, max_tokens: int) -> Iterable[FishResult]: ...


class FishLoader(Protocol):
    def __call__(self, model: str, *, local_only: bool) -> FishModel: ...


def _load_fish(model: str, *, local_only: bool) -> FishModel:
    from mlx_audio.tts.utils import load_model  # noqa: PLC0415  the engine is optional

    if local_only:
        from huggingface_hub import snapshot_download  # noqa: PLC0415  the engine is optional

        # mlx-audio fetches only some of a repo's files, so ask the cache for the snapshot and never the network.
        return load_model(snapshot_download(model, local_files_only=True))
    return load_model(model)


def _load_audio(path: str, sample_rate: int) -> object:  # an mlx array, only passed along
    from mlx_audio.utils import load_audio  # noqa: PLC0415  the engine is optional

    return load_audio(path, sample_rate=sample_rate)


def _seed(value: int) -> None:
    import mlx.core as mx  # noqa: PLC0415  the engine is optional

    mx.random.seed(value)


class FishDrama3:
    """One model, one call at a time: MLX thread safety is unverified, and the seed and the peak counter are process-wide.

    `env` decides the network: with HF_HUB_OFFLINE set the model loads from the Hugging Face cache or fails, and never
    downloads. A first load downloads about 20 GB. Its memory guard is after the fact: the peak is on each Clip.
    """

    def __init__(
        self,
        model: str = MODEL,
        *,
        runtime: str,
        env: Mapping[str, str],
        loader: FishLoader = _load_fish,
        audio_loader: Callable[[str, int], object] = _load_audio,
        seeder: Callable[[int], None] = _seed,
        memory: Callable[[], Memory] = MlxMemory,
    ) -> None:
        self.identity = Identity("fish-drama3", model, runtime, {"max_tokens": MAX_TOKENS})
        self._model_id, self._local_only = model, offline(env)
        self._loader, self._audio_loader, self._seeder, self._memory_factory = loader, audio_loader, seeder, memory
        self._model: FishModel | None = None
        self._memory: Memory | None = None
        self._lock = threading.Lock()

    def synthesize(self, text: str, ref: Reference, *, seed: int | None) -> Clip:
        with self._lock:
            return self._synthesize(text, ref, seed)

    def _synthesize(self, text: str, ref: Reference, seed: int | None) -> Clip:
        import numpy as np  # noqa: PLC0415  the tts extra is optional; transcription installs have no numpy

        if self._model is None:
            self._memory = self._memory_factory()
            self._memory.cap(CACHE_MB)
            self._model = self._loader(self._model_id, local_only=self._local_only)
        assert self._memory is not None  # noqa: S101  set with the model
        rate = self._model.sample_rate
        transcript = ref.transcript if ref.transcript.startswith(SPEAKER_TAG) else SPEAKER_TAG + ref.transcript
        ref_audio = self._audio_loader(str(ref.audio), rate)
        self._memory.reset_peak()
        if seed is not None:
            self._seeder(seed)
        results = self._model.generate(text=text, ref_audio=ref_audio, ref_text=transcript, max_tokens=MAX_TOKENS)
        samples = np.concatenate([np.asarray(r.audio, dtype=np.float32).reshape(-1) for r in results])
        peak = self._memory.peak_gb()
        self._memory.clear()
        return Clip(samples, rate, peak)
