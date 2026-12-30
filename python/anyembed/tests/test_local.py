from __future__ import annotations

import os
import sys
from types import SimpleNamespace

import pytest

from anyembed import AnyEmbedError, Embedder, LocalEmbedder


def test_surfaces_model_id_and_dim() -> None:
    emb = LocalEmbedder(model_name="BAAI/bge-small-en-v1.5", dim=384)
    assert emb.model_id == "BAAI/bge-small-en-v1.5"
    assert emb.dim == 384
    assert isinstance(emb, Embedder)


@pytest.mark.slow
def test_missing_model_fails_loud_offline() -> None:
    emb = LocalEmbedder(model_name="definitely-not/a-real-model-xyz", dim=8, offline=True)
    with pytest.raises(AnyEmbedError):
        emb.embed_query("hello")


@pytest.mark.slow
def test_offline_loading_leaves_the_process_environment_alone(monkeypatch: pytest.MonkeyPatch) -> None:
    seen: dict[str, object] = {}

    def refuse(_name: str, **kwargs: object) -> None:
        seen.update(kwargs)
        msg = "no files"
        raise OSError(msg)

    monkeypatch.delenv("HF_HUB_OFFLINE", raising=False)
    monkeypatch.delenv("TRANSFORMERS_OFFLINE", raising=False)
    loader = SimpleNamespace(from_pretrained=refuse)
    monkeypatch.setitem(sys.modules, "torch", SimpleNamespace())
    monkeypatch.setitem(sys.modules, "transformers", SimpleNamespace(AutoTokenizer=loader, AutoModel=loader))
    with pytest.raises(AnyEmbedError):
        LocalEmbedder(model_name="m", dim=8, offline=True).embed_query("x")
    assert seen == {"local_files_only": True}
    assert "HF_HUB_OFFLINE" not in os.environ
    assert "TRANSFORMERS_OFFLINE" not in os.environ
