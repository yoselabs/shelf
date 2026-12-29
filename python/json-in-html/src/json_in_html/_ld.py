from __future__ import annotations

from typing import TYPE_CHECKING

if TYPE_CHECKING:
    from ._shapes import JsonInput, JsonObject


def microdata_to_ld(data: JsonInput) -> list[JsonObject]:
    items: list[JsonObject] = []
    if isinstance(data, list):
        items = [it for it in data if isinstance(it, dict)]
    elif isinstance(data, dict):
        items = [data]

    out: list[JsonObject] = []
    for item in items:
        raw_types = item.get("type") or item.get("@type")
        type_value: str | list[str] | None = None
        if isinstance(raw_types, str):
            type_value = raw_types.rsplit("/", 1)[-1]
        elif isinstance(raw_types, list):
            type_value = [t.rsplit("/", 1)[-1] for t in raw_types if isinstance(t, str)]
        raw_props = item.get("properties")
        props: JsonObject = raw_props if isinstance(raw_props, dict) else {}
        entry: JsonObject = {"@type": type_value} if type_value is not None else {}
        entry.update(props)
        out.append(entry)
    return out


def ld_entries(data: JsonInput) -> list[JsonObject]:
    out: list[JsonObject] = []
    if isinstance(data, dict):
        graph = data.get("@graph")
        if isinstance(graph, list):
            out.extend(item for item in graph if isinstance(item, dict))
        else:
            out.append(data)
    elif isinstance(data, list):
        out.extend(item for item in data if isinstance(item, dict))
    return out
