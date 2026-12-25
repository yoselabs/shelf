from __future__ import annotations

from collections.abc import Mapping, Sequence
from typing import TypeAlias

JsonObject: TypeAlias = dict[str, object]

JsonContainer: TypeAlias = JsonObject | list[object]

JsonInput: TypeAlias = Mapping[str, object] | Sequence[object]
