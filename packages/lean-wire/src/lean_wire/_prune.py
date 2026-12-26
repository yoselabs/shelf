from __future__ import annotations

from typing import TYPE_CHECKING

from pydantic import BaseModel, SerializerFunctionWrapHandler, model_serializer

if TYPE_CHECKING:
    from collections.abc import Mapping


def is_empty(value: object) -> bool:
    if value is None:
        return True
    return isinstance(value, (str, list, dict)) and len(value) == 0


def prune_dict(payload: Mapping[str, object]) -> dict[str, object]:
    return {k: v for k, v in payload.items() if not is_empty(v)}


class PruneEmpty(BaseModel):
    """Base for wire-facing pydantic models that should drop empty fields.

    Inherit instead of ``BaseModel``::

        from lean_wire import PruneEmpty

        class AskExtraction(PruneEmpty):
            truncated: bool
            model: str | None = None
            cost_usd: float | None = None

    When dumped (directly or nested under a non-pruning parent), the empty fields
    (``None`` / ``""`` / ``[]`` / ``{}``) are omitted. Required-but-falsy fields
    (``truncated: False``, ``count: 0``) are KEPT — empty-container semantics only.

    Subclasses that define their own ``@model_serializer`` override this one
    (pydantic supports only one model_serializer per class). In that case the
    subclass is responsible for any pruning it wants.
    """

    @model_serializer(mode="wrap")
    def _prune(self, handler: SerializerFunctionWrapHandler) -> dict[str, object]:
        return prune_dict(handler(self))


def dump_model_for_wire(model: BaseModel) -> dict[str, object]:
    return model.model_dump(mode="json")


__all__ = ["PruneEmpty", "dump_model_for_wire", "is_empty", "prune_dict"]
