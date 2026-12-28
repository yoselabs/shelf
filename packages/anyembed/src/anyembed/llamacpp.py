from __future__ import annotations

import atexit
import threading
import weakref
from pathlib import Path
from typing import TYPE_CHECKING, Literal, Protocol

from anyembed.errors import AnyEmbedError

if TYPE_CHECKING:
    from collections.abc import Callable, Sequence

Pooling = Literal["cls", "mean", "last"]


class LlamaModel(Protocol):
    def tokenize(self, text: bytes, /, *, add_bos: bool) -> list[int]: ...

    def detokenize(self, tokens: list[int], /) -> bytes: ...

    def embed(self, texts: list[str], /, *, normalize: bool) -> Sequence[Sequence[float]]: ...


_POOLING: dict[str, int] = {"mean": 1, "cls": 2, "last": 3}


class LlamaCppEmbedder:
    def __init__(
        self,
        *,
        model_id: str,
        dim: int,
        path: str | Path | None = None,
        repo_id: str | None = None,
        filename: str | None = None,
        pooling: Pooling = "cls",
        query_prefix: str = "",
        document_prefix: str = "",
        max_tokens: int = 512,
        gpu: bool = True,
        offline: bool = True,
        loader: Callable[..., LlamaModel] | None = None,
    ) -> None:
        if path is None and (repo_id is None or filename is None):
            msg = "LlamaCppEmbedder needs `path`, or `repo_id` and `filename`"
            raise ValueError(msg)
        if pooling not in _POOLING:
            msg = f"pooling must be one of {sorted(_POOLING)}, not {pooling!r}"
            raise ValueError(msg)
        self.model_id = model_id
        self.dim = dim
        self._path = Path(path) if path is not None else None
        self._repo = (repo_id, filename)
        self._pooling = pooling
        self._query_prefix = query_prefix
        self._document_prefix = document_prefix
        self._max_tokens = max_tokens
        self._gpu = gpu
        self._offline = offline
        self._loader = loader
        self._lock = threading.Lock()
        self._llm: LlamaModel | None = None
        self._vocab: LlamaModel | None = None

    @property
    def max_tokens(self) -> int:
        return self._max_tokens

    def resolve(self) -> Path:
        if self._path is not None:
            if not self._path.is_file():
                msg = f"GGUF model {self.model_id!r} not found at {self._path}"
                raise AnyEmbedError(msg)
            return self._path
        repo_id, filename = self._repo
        try:
            from huggingface_hub import hf_hub_download  # noqa: PLC0415

            return Path(hf_hub_download(repo_id=str(repo_id), filename=str(filename), local_files_only=self._offline))
        except Exception as exc:
            msg = f"GGUF model {self.model_id!r} ({repo_id}/{filename}) could not be found (offline={self._offline}): {exc}"
            raise AnyEmbedError(msg) from exc

    def _ensure(self) -> LlamaModel:
        if self._llm is not None:
            return self._llm
        path = self.resolve()
        try:
            loader = self._loader
            if loader is None:
                from llama_cpp import Llama  # noqa: PLC0415

                loader = Llama
            llm = loader(
                model_path=str(path),
                embedding=True,
                pooling_type=_POOLING[self._pooling],
                n_gpu_layers=-1 if self._gpu else 0,
                n_ctx=self._max_tokens,
                n_batch=self._max_tokens,
                n_ubatch=self._max_tokens,
                verbose=False,
            )
        except Exception as exc:
            msg = f"GGUF model {self.model_id!r} could not be loaded from {path}: {exc}"
            raise AnyEmbedError(msg) from exc
        self._llm = llm
        atexit.register(_close_at_exit, weakref.ref(self))
        return llm

    def _tokenizer(self) -> LlamaModel:
        if self._llm is not None:
            return self._llm
        if self._vocab is None:
            path = self.resolve()
            try:
                loader = self._loader
                if loader is None:
                    from llama_cpp import Llama  # noqa: PLC0415

                    loader = Llama
                vocab = loader(model_path=str(path), vocab_only=True, verbose=False)
            except Exception as exc:
                msg = f"GGUF model {self.model_id!r} vocabulary could not be loaded from {path}: {exc}"
                raise AnyEmbedError(msg) from exc
            self._vocab = vocab
            atexit.register(_close_at_exit, weakref.ref(self))
        return self._vocab

    def count_tokens(self, texts: list[str]) -> list[int]:
        with self._lock:
            tok = self._tokenizer()
            return [len(tok.tokenize((self._document_prefix + t).encode("utf-8"), add_bos=True)) for t in texts]

    def close(self) -> None:
        with self._lock:
            llm, self._llm = self._llm, None
            vocab, self._vocab = self._vocab, None
        for handle in (llm, vocab):
            closer = getattr(handle, "close", None)
            if callable(closer):
                closer()

    def _truncate(self, llm: LlamaModel, text: str) -> str:
        tokens: list[int] = llm.tokenize(text.encode("utf-8"), add_bos=True)
        if len(tokens) <= self._max_tokens:
            return text
        kept: bytes = llm.detokenize(tokens[1 : self._max_tokens - 1])
        return kept.decode("utf-8", errors="ignore")

    def _vectors(self, texts: list[str]) -> list[list[float]]:
        if not texts:
            return []
        with self._lock:
            llm = self._ensure()
            try:
                vectors = llm.embed([self._truncate(llm, t) for t in texts], normalize=True)
            except Exception as exc:
                msg = f"GGUF model {self.model_id!r} failed to embed: {exc}"
                raise AnyEmbedError(msg) from exc
        out = [list(map(float, v)) for v in vectors]
        if any(len(v) != self.dim for v in out):
            msg = f"GGUF model {self.model_id!r} returned vectors of {len(out[0])} dims, not {self.dim}"
            raise AnyEmbedError(msg)
        return out

    def embed_documents(self, texts: list[str]) -> list[list[float]]:
        return self._vectors([self._document_prefix + t for t in texts])

    def embed_query(self, text: str) -> list[float]:
        return self._vectors([self._query_prefix + text])[0]


def _close_at_exit(ref: weakref.ref[LlamaCppEmbedder]) -> None:
    embedder = ref()
    if embedder is not None:
        embedder.close()


__all__ = ["LlamaCppEmbedder", "Pooling"]
