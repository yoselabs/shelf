from __future__ import annotations

import json
from typing import TYPE_CHECKING

from pydantic import BaseModel

if TYPE_CHECKING:
    from collections.abc import Mapping, Sequence

_ROW = "\n"
_COL = "\t"


def _escape(text: str) -> str:
    return text.replace("\\", "\\\\").replace("\t", "\\t").replace("\n", "\\n").replace("\r", "\\r")


def _cell(value: object) -> str:
    if value is None:
        return ""
    if isinstance(value, (list, dict)):
        return _escape(json.dumps(value, separators=(",", ":"), ensure_ascii=False))
    return _escape(value if isinstance(value, str) else str(value))


def _row_cells(row: object, columns: list[str]) -> list[str]:
    if isinstance(row, BaseModel):
        dumped: Mapping[str, object] = row.model_dump(mode="json")
    elif isinstance(row, dict):
        dumped = row
    else:
        msg = f"encode_tsv expected BaseModel or dict rows, got {type(row).__name__}"
        raise TypeError(msg)
    return [_cell(dumped.get(col)) for col in columns]


def derive_columns(rows: Sequence[object]) -> list[str]:
    columns: dict[str, None] = {}
    for row in rows:
        if isinstance(row, BaseModel):
            columns.update(dict.fromkeys(type(row).model_fields))
        elif isinstance(row, dict):
            columns.update(dict.fromkeys(str(k) for k in row))
    return list(columns)


def encode_tsv(rows: Sequence[object], *, columns: list[str] | None = None) -> str:
    header = derive_columns(rows) if columns is None else columns
    lines = [_COL.join(_escape(c) for c in header)]
    lines += [_COL.join(_row_cells(row, header)) for row in rows]
    return _ROW.join(lines) + _ROW


__all__ = ["derive_columns", "encode_tsv"]
