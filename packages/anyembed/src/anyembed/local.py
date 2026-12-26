from __future__ import annotations

from typing import TYPE_CHECKING

from anyembed.errors import AnyEmbedError

if TYPE_CHECKING:
    import numpy as np
    from numpy.typing import NDArray
    from transformers import PreTrainedModel, PreTrainedTokenizerBase


class LocalEmbedder:
    def __init__(
        self,
        *,
        model_name: str,
        dim: int,
        query_prefix: str = "",
        batch: int = 64,
        max_tokens: int = 512,
        offline: bool = True,
    ) -> None:
        self.model_id = model_name
        self.dim = dim
        self._query_prefix = query_prefix
        self._batch = batch
        self._max_tokens = max_tokens
        self._offline = offline
        self._tokenizer: PreTrainedTokenizerBase | None = None
        self._model: PreTrainedModel | None = None

    def _ensure_model(self) -> None:
        if self._model is not None:
            return
        try:
            import torch  # noqa: F401, PLC0415
            from transformers import AutoModel, AutoTokenizer  # noqa: PLC0415
        except ImportError as exc:
            msg = f"LocalEmbedder needs torch and transformers, which are not installed: install anyembed[transformers] ({exc})"
            raise AnyEmbedError(msg) from exc
        try:
            self._tokenizer = AutoTokenizer.from_pretrained(self.model_id, local_files_only=self._offline)
            self._model = AutoModel.from_pretrained(self.model_id, local_files_only=self._offline)
            self._model.eval()
        except Exception as exc:
            msg = f"embedding model {self.model_id!r} could not be loaded (offline={self._offline}): {exc}"
            raise AnyEmbedError(msg) from exc

    def _encode(self, texts: list[str]) -> NDArray[np.float32]:
        self._ensure_model()
        import numpy as np  # noqa: PLC0415
        import torch  # noqa: PLC0415

        tok, model = self._tokenizer, self._model
        if tok is None or model is None:  # pragma: no cover
            msg = "tokenizer/model not initialised after _ensure_model()"
            raise AnyEmbedError(msg)
        out: list[NDArray[np.float32]] = []
        with torch.no_grad():
            for i in range(0, len(texts), self._batch):
                batch = texts[i : i + self._batch]
                enc = tok(batch, padding=True, truncation=True, max_length=self._max_tokens, return_tensors="pt")
                hidden = model(**enc).last_hidden_state[:, 0]
                hidden = torch.nn.functional.normalize(hidden, p=2, dim=1)
                out.append(hidden.cpu().numpy().astype("float32"))
        if not out:
            return np.zeros((0, self.dim), dtype="float32")
        return np.vstack(out)

    def embed_documents(self, texts: list[str]) -> list[list[float]]:
        return [[float(value) for value in row] for row in self._encode(texts)]

    def embed_query(self, text: str) -> list[float]:
        return [float(value) for value in self._encode([self._query_prefix + text])[0]]


__all__ = ["LocalEmbedder"]
