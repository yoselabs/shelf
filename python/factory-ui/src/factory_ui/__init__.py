from __future__ import annotations

import atexit
import gzip
import json
import shutil
import tempfile
from functools import cache
from pathlib import Path
from typing import Final

__all__ = ["event_schema", "page_dir", "snapshot_schema"]

_HERE: Final = Path(__file__).parent


@cache
def page_dir() -> Path:
    folder = Path(tempfile.mkdtemp(prefix="factory-ui-"))
    (folder / "index.html").write_bytes(gzip.decompress((_HERE / "page" / "index.html.gz").read_bytes()))
    atexit.register(shutil.rmtree, folder, ignore_errors=True)
    return folder


def _schema(name: str) -> dict[str, object]:
    value: object = json.loads((_HERE / "contract" / name).read_text(encoding="utf-8"))
    if not isinstance(value, dict):
        raise TypeError(name)
    table: dict[object, object] = value
    return {str(key): item for key, item in table.items()}


def snapshot_schema() -> dict[str, object]:
    return _schema("snapshot.schema.json")


def event_schema() -> dict[str, object]:
    return _schema("event.schema.json")
