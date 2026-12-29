from __future__ import annotations

import types
from dataclasses import dataclass, field
from datetime import date, datetime, time
from decimal import Decimal
from enum import Enum
from typing import Any, Literal, Union, get_args, get_origin
from uuid import UUID

from pydantic import BaseModel

from page_tsv.response import Page

FormatHintInferred = Literal["tsv", "json", "page-tsv"]

_DUMP_SCALAR_TYPES: tuple[type, ...] = (
    str,
    int,
    float,
    bool,
    bytes,
    datetime,
    date,
    time,
    Decimal,
    UUID,
)


def is_basemodel(ann: object) -> type[BaseModel] | None:
    if isinstance(ann, type) and issubclass(ann, BaseModel):
        return ann
    if hasattr(ann, "__metadata__"):
        inner = get_args(ann)[0]
        return is_basemodel(inner)
    origin = get_origin(ann)
    if origin is Union or origin is types.UnionType:
        for a in get_args(ann):
            if a is type(None):
                continue
            found = is_basemodel(a)
            if found is not None:
                return found
    return None


def _is_pep604_union(annotation: object) -> bool:
    return isinstance(annotation, types.UnionType)


def _is_dump_scalar(annotation: object) -> bool:  # noqa: PLR0911
    if annotation is None or annotation is type(None):
        return True

    origin = get_origin(annotation)

    if origin is not None and getattr(annotation, "__metadata__", None) is not None:
        return _is_dump_scalar(get_args(annotation)[0])

    if origin is Literal:
        return True

    if origin is Union or _is_pep604_union(annotation):
        return all(_is_dump_scalar(a) for a in get_args(annotation))

    if isinstance(annotation, type):
        if annotation in _DUMP_SCALAR_TYPES:
            return True
        return issubclass(annotation, Enum)

    return False


def _model_is_scalar_only(cls: type[BaseModel]) -> bool:
    return all(_is_dump_scalar(model_field.annotation) for model_field in cls.model_fields.values())


def infer_format_hint(return_type: object) -> FormatHintInferred:  # noqa: PLR0911
    if return_type is None or return_type is Any:
        return "json"

    origin = get_origin(return_type)

    if origin is None and isinstance(return_type, type) and issubclass(return_type, Page):
        item_type = _page_item_type(return_type)
        item_model = is_basemodel(item_type)
        if item_model is not None and _model_is_scalar_only(item_model):
            return "page-tsv"
        return "json"

    if origin is not None and isinstance(origin, type) and issubclass(origin, Page):
        args = get_args(return_type)
        if len(args) == 1 and is_basemodel(args[0]) and _model_is_scalar_only(args[0]):
            return "page-tsv"
        return "json"

    if origin in (list, tuple):
        args = get_args(return_type)
        if origin is tuple:
            if len(args) == 2 and args[1] is Ellipsis:
                args = (args[0],)
            else:
                return "json"
        if len(args) == 1 and is_basemodel(args[0]) and _model_is_scalar_only(args[0]):
            return "tsv"
        return "json"

    return "json"


@dataclass(frozen=True)
class EncodingPlan:
    kind: Literal["tsv", "page-tsv", "json", "envelope"]
    tsv_fields: tuple[str, ...] = field(default=())


def build_encoding_plan(return_type: object) -> EncodingPlan:
    hint = infer_format_hint(return_type)
    if hint == "tsv":
        return EncodingPlan("tsv")
    if hint == "page-tsv":
        return EncodingPlan("page-tsv")
    model = is_basemodel(return_type)
    if model:
        tsv_fields = tuple(name for name, model_field in model.model_fields.items() if infer_format_hint(model_field.annotation) == "tsv")
        if tsv_fields:
            return EncodingPlan("envelope", tsv_fields=tsv_fields)
    return EncodingPlan("json")


def _page_item_type(cls: type[Page[object]]) -> object | None:
    items_field = cls.model_fields.get("items")
    if items_field is None:
        return None
    items_ann = items_field.annotation
    if get_origin(items_ann) is list:
        args = get_args(items_ann)
        if len(args) == 1 and isinstance(args[0], type):
            return args[0]
    return None


__all__ = [
    "EncodingPlan",
    "FormatHintInferred",
    "build_encoding_plan",
    "infer_format_hint",
    "is_basemodel",
]
