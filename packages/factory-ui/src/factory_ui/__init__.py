from __future__ import annotations

import json
from pathlib import Path
from typing import Final

__all__ = ["event_schema", "page_dir", "snapshot_schema"]

_HERE: Final = Path(__file__).parent


def page_dir() -> Path:
    return _HERE / "page"


def snapshot_schema() -> dict[str, object]:
    return json.loads((_HERE / "contract" / "snapshot.schema.json").read_text(encoding="utf-8"))


def event_schema() -> dict[str, object]:
    return json.loads((_HERE / "contract" / "event.schema.json").read_text(encoding="utf-8"))
