from __future__ import annotations

import json
import re
from dataclasses import dataclass
from typing import Literal

from selectolax.parser import HTMLParser, Node

from ._ld import ld_entries, microdata_to_ld
from ._shapes import JsonContainer, JsonInput, JsonObject

JsonSource = Literal[
    "next_data",
    "nuxt_data",
    "ld_json",
    "generic",
    "window_var",
    "microdata",
    "opengraph",
]


@dataclass(slots=True, frozen=True)
class JsonPayload:
    source: JsonSource
    data: JsonContainer
    script_id: str | None
    byte_size: int


_PREFERRED_LD_TYPES: frozenset[str] = frozenset(
    {
        "Product",
        "Article",
        "NewsArticle",
        "ItemList",
        "BreadcrumbList",
        "LocalBusiness",
        "Organization",
        "ContactPoint",
        "Event",
        "Recipe",
    }
)
_MIN_LD_FIELDS: int = 3


def extract_json_payloads(html: str) -> list[JsonPayload]:
    if not html:
        return []
    try:
        tree = HTMLParser(html)
    except Exception:  # noqa: BLE001
        return []

    out: list[JsonPayload] = []
    out.extend(_extract_framework_script(tree, "script#__NEXT_DATA__", "next_data", "__NEXT_DATA__"))
    out.extend(_extract_framework_script(tree, "script#__NUXT_DATA__", "nuxt_data", "__NUXT_DATA__"))
    out.extend(_extract_ld_json(tree))
    out.extend(_extract_generic_json(tree))
    out.extend(_extract_microdata_and_og(tree))
    out.extend(_extract_window_vars(tree))
    return out


def _extract_framework_script(tree: HTMLParser, selector: str, source: JsonSource, script_id: str) -> list[JsonPayload]:
    out: list[JsonPayload] = []
    for node in tree.css(selector):
        body = node.text(strip=False) or ""
        payload = _try_parse(body)
        if payload is not None:
            out.append(JsonPayload(source=source, data=payload, script_id=script_id, byte_size=len(body)))
    return out


def _extract_ld_json(tree: HTMLParser) -> list[JsonPayload]:
    out: list[JsonPayload] = []
    for node in tree.css('script[type="application/ld+json"]'):
        body = node.text(strip=False) or ""
        payload = _try_parse(body)
        if payload is not None:
            out.append(JsonPayload(source="ld_json", data=payload, script_id=node.attributes.get("id"), byte_size=len(body)))
    return out


def _extract_generic_json(tree: HTMLParser) -> list[JsonPayload]:
    out: list[JsonPayload] = []
    for node in tree.css('script[type="application/json"]'):
        if node.attributes.get("id") in ("__NEXT_DATA__", "__NUXT_DATA__"):
            continue
        body = node.text(strip=False) or ""
        payload = _try_parse(body)
        if payload is not None:
            out.append(JsonPayload(source="generic", data=payload, script_id=node.attributes.get("id"), byte_size=len(body)))
    return out


def _extract_window_vars(tree: HTMLParser) -> list[JsonPayload]:
    out: list[JsonPayload] = []
    for node in tree.css("script"):
        script_type = (node.attributes.get("type") or "").lower()
        if script_type and script_type not in ("text/javascript", "application/javascript", "module"):
            continue
        body = node.text(strip=False) or ""
        if not body or len(body) < 32:
            continue
        for var_name, expr in _scan_window_var_assignments(body):
            parsed = _try_parse(expr)
            if parsed is not None:
                out.append(JsonPayload(source="window_var", data=parsed, script_id=var_name, byte_size=len(expr)))
    return out


def rank_payloads(payloads: list[JsonPayload]) -> list[JsonPayload]:

    def bucket(p: JsonPayload) -> int:
        if p.source == "ld_json":
            return 0 if _ld_json_strong(p.data) else 4
        if p.source == "microdata":
            return 1 if _microdata_strong(p.data) else 4
        if p.source in ("next_data", "nuxt_data"):
            return 2
        if p.source == "opengraph":
            return 3
        if p.source == "window_var":
            return 5
        return 6

    return sorted(payloads, key=lambda p: (bucket(p), -p.byte_size))


def _ld_json_strong(data: JsonInput) -> bool:
    candidates: list[JsonObject] = []
    if isinstance(data, dict):
        graph = data.get("@graph")
        if isinstance(graph, list):
            candidates.extend(item for item in graph if isinstance(item, dict))
        candidates.append(data)
    elif isinstance(data, list):
        candidates.extend(item for item in data if isinstance(item, dict))

    for entry in candidates:
        entry_type = entry.get("@type")
        types: set[str] = set()
        if isinstance(entry_type, str):
            types.add(entry_type)
        elif isinstance(entry_type, list):
            types.update(t for t in entry_type if isinstance(t, str))
        if not types & _PREFERRED_LD_TYPES:
            continue
        populated = sum(1 for k, v in entry.items() if not k.startswith("@") and v not in (None, "", [], {}))
        if populated >= _MIN_LD_FIELDS:
            return True
    return False


_WINDOW_VAR_NAMES: tuple[str, ...] = (
    "state",
    "__INITIAL_STATE__",
    "__PRELOADED_STATE__",
    "__APP_DATA__",
    "__APP_STATE__",
    "__DATA__",
    "__REDUX_STATE__",
    "__SSR__",
    "__APOLLO_STATE__",
    "__NUXT__",
)
_WINDOW_VAR_PREFIXES: tuple[re.Pattern[str], ...] = tuple(re.compile(rf"\bwindow\.{re.escape(name)}\s*=\s*") for name in _WINDOW_VAR_NAMES)


def _scan_window_var_assignments(js: str) -> list[tuple[str, str]]:
    out: list[tuple[str, str]] = []
    for name, prefix_re in zip(_WINDOW_VAR_NAMES, _WINDOW_VAR_PREFIXES, strict=True):
        for m in prefix_re.finditer(js):
            expr = _balanced_json_expr(js, m.end())
            if expr is not None:
                out.append((name, expr))
    return out


def _balanced_json_expr(js: str, start: int) -> str | None:
    if start >= len(js):
        return None
    opener = js[start]
    if opener not in "{[":
        return None
    closer = "}" if opener == "{" else "]"
    depth = 0
    in_string: str | None = None
    i = start
    n = len(js)
    while i < n:
        ch = js[i]
        if in_string is not None:
            if ch == "\\":
                i += 2
                continue
            if ch == in_string:
                in_string = None
        elif ch in ('"', "'"):
            in_string = ch
        elif ch == opener:
            depth += 1
        elif ch == closer:
            depth -= 1
            if depth == 0:
                return js[start : i + 1]
        i += 1
    return None


def _try_parse(body: str) -> JsonContainer | None:
    if not body or not body.strip():
        return None
    try:
        parsed = json.loads(body)
    except ValueError:
        return None
    if isinstance(parsed, (dict, list)):
        return parsed
    return None


def _extract_microdata_and_og(tree: HTMLParser) -> list[JsonPayload]:
    out: list[JsonPayload] = []

    items = _walk_microdata(tree)
    if items:
        try:
            byte_size = len(json.dumps(items))
        except (TypeError, ValueError):
            byte_size = 0
        out.append(JsonPayload(source="microdata", data=[*items], script_id=None, byte_size=byte_size))

    og = _collect_opengraph(tree)
    if og:
        try:
            byte_size = len(json.dumps(og))
        except (TypeError, ValueError):
            byte_size = 0
        out.append(JsonPayload(source="opengraph", data={**og}, script_id=None, byte_size=byte_size))

    return out


_MICRODATA_VALUE_ATTR: dict[str, str] = {
    "meta": "content",
    "audio": "src",
    "embed": "src",
    "iframe": "src",
    "img": "src",
    "source": "src",
    "track": "src",
    "video": "src",
    "a": "href",
    "area": "href",
    "link": "href",
    "object": "data",
    "data": "value",
    "meter": "value",
    "time": "datetime",
}


def _walk_microdata(tree: HTMLParser) -> list[JsonObject]:
    scopes = tree.css("[itemscope]")
    if not scopes:
        return []
    out: list[JsonObject] = []
    for node in scopes:
        parent = node.parent
        nested = False
        while parent is not None:
            attrs = parent.attributes
            if attrs is not None and "itemscope" in attrs:
                nested = True
                break
            parent = parent.parent
        if nested:
            continue
        out.append(_extract_microdata_item(node))
    return out


def _extract_microdata_item(scope_node: Node) -> JsonObject:
    itemtype = (scope_node.attributes.get("itemtype") or "").strip()
    types = [t for t in itemtype.split() if t]
    properties: JsonObject = {}

    for prop in scope_node.css("[itemprop]"):
        if prop == scope_node:
            continue
        parent = prop.parent
        owner: Node | None = None
        while parent is not None:
            attrs = parent.attributes
            if attrs is not None and "itemscope" in attrs:
                owner = parent
                break
            parent = parent.parent
        if owner != scope_node:
            continue

        names = (prop.attributes.get("itemprop") or "").split()
        if not names:
            continue

        prop_attrs = prop.attributes
        if prop_attrs is not None and "itemscope" in prop_attrs:
            value: JsonObject | str = _extract_microdata_item(prop)
        else:
            value = _microdata_value_of(prop)

        for name in names:
            existing = properties.get(name)
            if existing is None:
                properties[name] = value
            elif isinstance(existing, list):
                existing.append(value)
            else:
                properties[name] = [existing, value]

    return {"type": types, "properties": properties}


def _microdata_value_of(node: Node) -> str:
    tag = (node.tag or "").lower()
    attr = _MICRODATA_VALUE_ATTR.get(tag)
    if attr:
        value: str | None = node.attributes.get(attr)
        if value is not None:
            return value
    text: str = (node.text(strip=True) or "").strip()
    return text


_OG_PROPERTY_PREFIXES: tuple[str, ...] = ("og:", "article:", "product:", "book:", "profile:")


def _collect_opengraph(tree: HTMLParser) -> dict[str, str]:
    out: dict[str, str] = {}
    for node in tree.css("meta[property]"):
        prop = (node.attributes.get("property") or "").strip()
        if not prop.startswith(_OG_PROPERTY_PREFIXES):
            continue
        content = (node.attributes.get("content") or "").strip()
        if not content:
            continue
        out[prop] = content
    return out


def _microdata_strong(data: JsonInput) -> bool:
    items: list[JsonObject] = []
    if isinstance(data, list):
        items = [it for it in data if isinstance(it, dict)]
    elif isinstance(data, dict):
        items = [data]

    for entry in items:
        raw_types = entry.get("type") or entry.get("@type")
        types: set[str] = set()
        if isinstance(raw_types, str):
            types.add(raw_types.rsplit("/", 1)[-1])
        elif isinstance(raw_types, list):
            for t in raw_types:
                if isinstance(t, str):
                    types.add(t.rsplit("/", 1)[-1])
        if not types & _PREFERRED_LD_TYPES:
            continue
        raw_props = entry.get("properties")
        props: JsonObject = raw_props if isinstance(raw_props, dict) else entry
        populated = sum(1 for k, v in props.items() if not k.startswith("@") and v not in (None, "", [], {}))
        if populated >= _MIN_LD_FIELDS:
            return True
    return False


def is_json_content_type(content_type: str | None) -> bool:
    if not content_type:
        return False
    ct = content_type.split(";", 1)[0].strip().lower()
    if ct in ("application/json", "text/json"):
        return True
    return ct.startswith("application/") and ct.endswith("+json")


def sniff_json_body(body: bytes) -> bool:
    if not body:
        return False
    if body[:64].lstrip()[:1] not in (b"{", b"["):
        return False
    return parse_json_response(body.decode("utf-8", errors="replace")) is not None  # lossy-ok: detect


def parse_json_response(text: str) -> JsonPayload | None:
    stripped = text.strip()
    if not stripped:
        return None
    try:
        data = json.loads(stripped)
    except (ValueError, TypeError):
        return None
    if not isinstance(data, (dict, list)):
        return None
    return JsonPayload(source="generic", data=data, script_id=None, byte_size=len(text))


def is_answer_bearing(payload: JsonPayload) -> bool:
    if payload.source == "ld_json":
        return _ld_json_strong(payload.data)
    if payload.source == "microdata":
        return _microdata_strong(payload.data)
    return False


__all__ = [
    "JsonContainer",
    "JsonInput",
    "JsonObject",
    "JsonPayload",
    "JsonSource",
    "extract_json_payloads",
    "is_answer_bearing",
    "is_json_content_type",
    "ld_entries",
    "microdata_to_ld",
    "parse_json_response",
    "rank_payloads",
    "sniff_json_body",
]
