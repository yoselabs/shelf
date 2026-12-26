from __future__ import annotations

from dataclasses import dataclass
from typing import TYPE_CHECKING, Generic, TypeVar

from pydantic import BaseModel, Field

if TYPE_CHECKING:
    from page_tsv.formats import FormatName


@dataclass(frozen=True)
class Response:
    data: str
    format: FormatName


T = TypeVar("T")


class Page(BaseModel, Generic[T]):
    """Typed paginated result — the contract a tool returns when it owns pagination.

    The renderer reads ``next_cursor`` (an opaque agent-only string — never parsed
    or interpreted; tools mint it, agents echo it back) and threads it through to
    the next call. ``items`` is the page payload.

    Annotate paginated tools as ``-> Page[Task]`` to opt the items into the hybrid
    ``page-tsv`` encoding (JSON envelope, embedded TSV string for ``items``) when
    ``Task``'s fields are all scalar after ``model_dump``. Bare ``Page`` (no
    parameter) routes to JSON.
    """

    items: list[T] = Field(default_factory=list)
    next_cursor: str | None = None


__all__ = [
    "Page",
    "Response",
]
