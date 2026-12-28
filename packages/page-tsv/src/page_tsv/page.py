from __future__ import annotations

import json
from typing import TYPE_CHECKING, TypeVar, get_args, get_origin

from lean_wire import derive_columns, encode_tsv

if TYPE_CHECKING:
    from collections.abc import Mapping, Sequence

    from page_tsv.response import Page


T = TypeVar("T")


def _item_columns[T](page: Page[T]) -> list[str]:
    items_field = type(page).model_fields.get("items")
    if items_field is not None:
        ann = items_field.annotation
        if get_origin(ann) is list:
            args = get_args(ann)
            if len(args) == 1 and isinstance(args[0], type):
                item_cls = args[0]
                fields = getattr(item_cls, "model_fields", None)
                if fields is not None:
                    return list(fields.keys())

    return derive_columns(list(page.items))


def assemble_page_envelope(envelope_no_items: Mapping[str, object], rows: Sequence[object], columns: list[str]) -> str:
    envelope: dict[str, object] = dict(envelope_no_items)
    envelope["items"] = encode_tsv(list(rows), columns=columns)
    envelope["_items_format"] = "tsv"
    return json.dumps(envelope, separators=(",", ":"), ensure_ascii=False)


def encode_page_tsv[T](page: Page[T]) -> str:
    return assemble_page_envelope(
        page.model_dump(mode="json", exclude={"items"}),
        list(page.items),
        _item_columns(page),
    )


__all__ = ["assemble_page_envelope", "encode_page_tsv"]
