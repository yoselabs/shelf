"""The JSON shapes the extractor reads and returns."""

from __future__ import annotations

from collections.abc import Mapping, Sequence
from typing import TypeAlias

JsonObject: TypeAlias = dict[str, object]
"""A parsed JSON object. Values are read by `isinstance` narrowing: the data is foreign."""

JsonContainer: TypeAlias = JsonObject | list[object]
"""The root of an extracted payload: LD-JSON ``@graph`` can be a list at the root, so both shapes occur."""

JsonInput: TypeAlias = Mapping[str, object] | Sequence[object]
"""What the readers accept: read-only, so a caller's `dict[str, str]` or `list[dict[...]]` fits (`dict` and `list` are invariant)."""
