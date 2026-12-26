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
SPEAKER_TAG = "<|speaker:0|> "
MAX_TOKENS = 2048
_OFFLINE = frozenset({"1", "true", "yes", "on"})


def offline(env: Mapping[str, str]) -> bool:
    return env.get("HF_HUB_OFFLINE", "").strip().lower() in _OFFLINE


class FishResult(Protocol):
    audio: ArrayLike


class FishModel(Protocol):
    sample_rate: int

    def generate(self, *, text: str, ref_audio: object, ref_text: str, max_tokens: int) -> Iterable[FishResult]: ...


class FishLoader(Protocol):
    def __call__(self, model: str, *, local_only: bool) -> FishModel: ...


def _load_fish(model: str, *, local_only: bool) -> FishModel:
    from mlx_audio.tts.utils import load_model  # noqa: PLC0415

    if local_only:
        from huggingface_hub import snapshot_download  # noqa: PLC0415

        return load_model(snapshot_download(model, local_files_only=True))
    return load_model(model)


def _load_audio(path: str, sample_rate: int) -> object:
    from mlx_audio.utils import load_audio  # noqa: PLC0415

    return load_audio(path, sample_rate=sample_rate)


def _seed(value: int) -> None:
    import mlx.core as mx  # noqa: PLC0415

    mx.random.seed(value)


class FishDrama3:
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
        import numpy as np  # noqa: PLC0415

        if self._model is None:
            self._memory = self._memory_factory()
            self._memory.cap(CACHE_MB)
            self._model = self._loader(self._model_id, local_only=self._local_only)
        assert self._memory is not None  # noqa: S101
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
