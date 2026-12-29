from __future__ import annotations

from collections.abc import Mapping, Sequence

JsonObject = dict[str, object]

JsonContainer = JsonObject | list[object]

JsonInput = Mapping[str, object] | Sequence[object]
