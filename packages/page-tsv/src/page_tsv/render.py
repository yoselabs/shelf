"""The rendering seam, one view per consumer: ``render_llm(value, plan=)`` compresses, ``render_json(value)`` never does.

The caller picks the view; the renderer never sniffs the consumer from ambient call
context. That keeps the whole wire format in one owner: an LLM-facing caller calls
``render_llm``, a code/machine caller calls ``render_json``, and neither can drift
from the other.
"""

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
    """Fall back for ``json.dumps`` — single-pass encoding straight from typed objects.

    A ``BaseModel`` is dumped via pydantic's own ``model_dump`` (one internal pass)
    plus the prune-empty marker if opted in; anything else degrades to ``str``.
    """
    if isinstance(obj, BaseModel):
        return dump_model_for_wire(obj)
    return str(obj)


def _encode_json(value: object) -> str:
    """Compact JSON, single-pass — no normalize-then-encode double walk."""
    return json.dumps(value, separators=(",", ":"), default=_json_default, ensure_ascii=False)


def _to_plain(value: object) -> object:
    """Convert ``value`` to a JSON-able plain structure (the ``structured`` payload).

    ``BaseModel`` instances become ``model_dump(mode="json")`` dicts; dataclass
    instances become ``asdict`` dicts; ``list`` / ``tuple`` / ``dict`` containers
    recurse; scalars and arbitrary objects pass through.
    """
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
    """Can ``rows`` become a table at all? Only model- or dict-shaped rows can.

    ``encode_tsv`` raises ``TypeError`` on anything else — the correct contract
    for a codec, and the reason :func:`encode_envelope` has to ask first.
    """
    return bool(rows) and all(isinstance(row, (BaseModel, dict)) for row in rows)


def encode_envelope(value: object, tsv_fields: tuple[str, ...]) -> str:
    """Encode a ``BaseModel`` envelope as JSON with embedded TSV strings.

    Every field named in ``tsv_fields`` becomes a single TSV string with a
    ``_<field>_format = "tsv"`` discriminator alongside it, mirroring the
    page-tsv shape one level up. Every other field stays JSON.

    Three things the loop must NOT do, each a defect measured in a live consumer
    and pinned by ``tests/test_envelope_guards.py``:

    - **resurrect a pruned field** — the tuple is static, the payload is not;
    - **overwrite an already-encoded string** — a producer may hand over
      finished TSV;
    - **let one untabulatable field void the whole envelope** — ``encode_tsv``
      raises, and unguarded that raise costs every OTHER field its encoding.
    """
    if isinstance(value, BaseModel):
        envelope: dict[str, object] = dump_model_for_wire(value)
    elif isinstance(value, dict):
        envelope = dict(value)
    else:
        # Plan said envelope but the value is not a model/dict — JSON it.
        return _encode_json(value)

    for name in tsv_fields:
        if name not in envelope:
            # PRESENCE GUARD. A conditional the model omitted stays omitted.
            # Encoding it anyway hands back the bare "\n" marker plus a dead
            # sidecar key, turning "there is nothing here" into two keys of
            # noise — once per pruned field, on every healthy response.
            continue
        raw = envelope[name]
        if isinstance(raw, str):
            # ALREADY-A-STRING GUARD. A producer whose own serializer renders
            # this field to TSV hands over a finished string, not rows. Falling
            # through to `[]` replaces populated content with the empty marker,
            # so the caller is told "we looked and found nothing" about
            # something that WAS found and encoded one layer down.
            envelope[f"_{name}_format"] = "tsv"
            continue
        rows: list[object] = list(raw) if isinstance(raw, (list, tuple)) else []
        if rows and not _is_tsv_shaped(rows):
            # SHAPE GUARD. Leaving a non-tabular field as JSON is the honest
            # outcome — a list of `[level, text]` pairs is already lean and a
            # table would need invented positional column names. The point is
            # that it no longer takes the rest of the envelope down with it.
            continue
        envelope[name] = encode_tsv(rows)
        envelope[f"_{name}_format"] = "tsv"

    return _encode_json(envelope)


def encode_page_tsv_dict(payload: Mapping[str, object]) -> str:
    """Page-tsv from an already-plain page dict (``{items, next_cursor, ...}``).

    The dict-input counterpart of :func:`page_tsv.page.encode_page_tsv` — used by a
    result middleware that sees the result only after it has been converted to
    plain JSON. Columns are row-derived (the generic-T model class is gone by this
    point).
    """
    items = payload.get("items")
    rows = list(items) if isinstance(items, (list, tuple)) else []
    envelope_no_items = {k: v for k, v in payload.items() if k != "items"}
    return assemble_page_envelope(envelope_no_items, rows, derive_columns(rows))


def render_plain(payload: object, plan: EncodingPlan) -> str:
    """Re-derive the compressed wire string from an already-plain payload.

    Follows a static :class:`EncodingPlan` — used by a result middleware that runs
    after the result is converted to plain dicts. Never called for ``kind="json"``.
    """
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
    """A tool result encoded for one consumer.

    Carries ``text`` (the wire string), ``format`` (``"json"`` / ``"tsv"``), and the
    lazily-computed ``structured`` JSON-able payload (the structured-content channel).
    """

    __slots__ = ("_structured", "_value", "format", "text")

    def __init__(self, text: str, fmt: FormatName, value: object, *, structured: object = _UNSET) -> None:
        self.text = text
        self.format = fmt
        self._value = value
        self._structured: object = structured

    @property
    def structured(self) -> object:
        """The JSON-able plain payload (the structured-content channel), computed once."""
        if self._structured is _UNSET:
            self._structured = _to_plain(self._value)
        return self._structured

    def __repr__(self) -> str:
        return f"Rendered(format={self.format!r}, text=<{len(self.text)} chars>)"


def render_json(value: object) -> Rendered:
    """Render ``value`` for a code or machine consumer: plain JSON and the structured payload, never compressed."""
    return Rendered(_encode_json(value), "json", value)


def render_llm(value: object, *, plan: EncodingPlan | None = None) -> Rendered:
    """Render ``value`` for an LLM consumer, compressed per ``plan`` (an :class:`EncodingPlan`).

    When no plan is supplied it is derived from the runtime type, which only detects a
    top-level tabular shape.
    """
    if plan is None:
        plan = build_encoding_plan(type(value))

    if plan.kind == "tsv":
        rows = list(value) if isinstance(value, (list, tuple)) else []
        return Rendered(encode_tsv(rows), "tsv", value)

    if plan.kind == "page-tsv":
        if not isinstance(value, Page):
            # Plan said page-tsv but the value is not a Page — JSON fallback.
            return Rendered(_encode_json(value), "json", value)
        return Rendered(encode_page_tsv(value), "json", value)

    if plan.kind == "envelope":
        return Rendered(encode_envelope(value, plan.tsv_fields), "json", value)

    return Rendered(_encode_json(value), "json", value)


def _is_flat_record(item: object) -> bool:
    """True when ``item`` is a dict whose values are all scalars (a TSV-able row).

    Only the dict's own values are inspected (head sample).
    """
    if not isinstance(item, dict):
        return False
    return all(not isinstance(v, (list, dict)) for v in item.values())


def _tsv_or_none(rows: Sequence[object]) -> str | None:
    """The TSV of ``rows``, or None when a row past the head is neither a model nor a dict (the caller falls back to JSON)."""
    try:
        return encode_tsv(list(rows))
    except TypeError:
        return None


def render_execute(value: object) -> Rendered:
    """Render a dynamically-typed output for the ``llm`` consumer by value inference.

    A head-uniform flat list encodes as TSV; anything else (or a TSV failure) falls
    back to JSON.
    """
    structured = _to_plain(value)

    if isinstance(structured, (list, tuple)) and structured and _is_flat_record(structured[0]):
        text = _tsv_or_none(list(structured))
        if text is not None:
            return Rendered(text, "tsv", value, structured=structured)

    return Rendered(_encode_json(structured), "json", value, structured=structured)


def encode_fields(record: Mapping[str, object]) -> str:
    """An explicit-TSV view of a nested record: a ``field``/``value`` table, one row per top-level field (nested values as compact JSON)."""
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
