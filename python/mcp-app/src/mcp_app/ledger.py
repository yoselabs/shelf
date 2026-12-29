from __future__ import annotations

import json
from pathlib import Path
from typing import cast


def ledger() -> dict[str, dict[str, object]]:
    return cast("dict[str, dict[str, object]]", json.loads((Path(__file__).parent / "ledger.json").read_text()))


def supports(surface: str, capability: str) -> bool | int | None:
    facts = cast("dict[str, object]", ledger().get(surface, {}).get("facts", {}))
    return cast("bool | int | None", facts.get(capability))
