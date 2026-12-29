from __future__ import annotations

import dataclasses
import json
from typing import TYPE_CHECKING

from lean_wire import derive_columns, dump_model_for_wire, encode_tsv
from pydantic import BaseModel

from page_tsv.inference import EncodingPlan, build_encoding_plan
from page_tsv.page import assemble_page_envelope, encode_page_tsv
from page_tsv.response import Page

if TYPE_CHECKING:
    from collections.abc import Mapping, Sequence

    from page_tsv.formats import FormatName

_UNSET: object = object()


def _json_default(obj: object) -> object:
    if isinstance(obj, BaseModel):
        return dump_model_for_wire(obj)
    return str(obj)


def _encode_json(value: object) -> str:
    return json.dumps(value, separators=(",", ":"), default=_json_default, ensure_ascii=False)


def _to_plain(value: object) -> object:
    if isinstance(value, BaseModel):
        return dump_model_for_wire(value)
    if dataclasses.is_dataclass(value) and not isinstance(value, type):
        return dataclasses.asdict(value)
    if isinstance(value, dict):
        return {k: _to_plain(v) for k, v in value.items()}
    if isinstance(value, (list, tuple)):
        return [_to_plain(v) for v in value]
    return value


def _is_tsv_shaped(rows: Sequence[object]) -> bool:
    return bool(rows) and all(isinstance(row, (BaseModel, dict)) for row in rows)


def encode_envelope(value: object, tsv_fields: tuple[str, ...]) -> str:
    if isinstance(value, BaseModel):
        envelope: dict[str, object] = dump_model_for_wire(value)
    elif isinstance(value, dict):
        envelope = dict(value)
    else:
        return _encode_json(value)

    for name in tsv_fields:
        if name not in envelope:
            continue
        raw = envelope[name]
        if isinstance(raw, str):
            envelope[f"_{name}_format"] = "tsv"
            continue
        rows: list[object] = list(raw) if isinstance(raw, (list, tuple)) else []
        if rows and not _is_tsv_shaped(rows):
            continue
        envelope[name] = encode_tsv(rows)
        envelope[f"_{name}_format"] = "tsv"

    return _encode_json(envelope)


def encode_page_tsv_dict(payload: Mapping[str, object]) -> str:
    items = payload.get("items")
    rows = list(items) if isinstance(items, (list, tuple)) else []
    envelope_no_items = {k: v for k, v in payload.items() if k != "items"}
    return assemble_page_envelope(envelope_no_items, rows, derive_columns(rows))


def render_plain(payload: object, plan: EncodingPlan) -> str:
    if plan.kind == "tsv":
        rows = list(payload) if isinstance(payload, (list, tuple)) else []
        return encode_tsv(rows)
    if plan.kind == "page-tsv":
        if isinstance(payload, dict):
            return encode_page_tsv_dict(payload)
        return _encode_json(payload)
    if plan.kind == "envelope":
        return encode_envelope(payload, plan.tsv_fields)
    return _encode_json(payload)


class Rendered:
    __slots__ = ("_structured", "_value", "format", "text")

    def __init__(self, text: str, fmt: FormatName, value: object, *, structured: object = _UNSET) -> None:
        self.text = text
        self.format = fmt
        self._value = value
        self._structured: object = structured

    @property
    def structured(self) -> object:
        if self._structured is _UNSET:
            self._structured = _to_plain(self._value)
        return self._structured

    def __repr__(self) -> str:
        return f"Rendered(format={self.format!r}, text=<{len(self.text)} chars>)"


def render_json(value: object) -> Rendered:
    return Rendered(_encode_json(value), "json", value)


def render_llm(value: object, *, plan: EncodingPlan | None = None) -> Rendered:
    if plan is None:
        plan = build_encoding_plan(type(value))

    if plan.kind == "tsv":
        rows = list(value) if isinstance(value, (list, tuple)) else []
        return Rendered(encode_tsv(rows), "tsv", value)

    if plan.kind == "page-tsv":
        if not isinstance(value, Page):
            return Rendered(_encode_json(value), "json", value)
        return Rendered(encode_page_tsv(value), "json", value)

    if plan.kind == "envelope":
        return Rendered(encode_envelope(value, plan.tsv_fields), "json", value)

    return Rendered(_encode_json(value), "json", value)


def _is_flat_record(item: object) -> bool:
    if not isinstance(item, dict):
        return False
    return all(not isinstance(v, (list, dict)) for v in item.values())


def _tsv_or_none(rows: Sequence[object]) -> str | None:
    try:
        return encode_tsv(list(rows))
    except TypeError:
        return None


def render_execute(value: object) -> Rendered:
    structured = _to_plain(value)

    if isinstance(structured, (list, tuple)) and structured and _is_flat_record(structured[0]):
        text = _tsv_or_none(list(structured))
        if text is not None:
            return Rendered(text, "tsv", value, structured=structured)

    return Rendered(_encode_json(structured), "json", value, structured=structured)


def encode_fields(record: Mapping[str, object]) -> str:
    return encode_tsv([{"field": key, "value": value} for key, value in record.items()], columns=["field", "value"])


__all__ = [
    "Rendered",
    "encode_envelope",
    "encode_fields",
    "encode_page_tsv_dict",
    "render_execute",
    "render_json",
    "render_llm",
    "render_plain",
]
