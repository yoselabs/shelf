"""Which values of a sops yaml or json file are plaintext, read without a key and without a yaml parser.

sops encrypts every leaf value into `ENC[AES256_GCM,...]` (ints and bools too) unless the file's own `sops:` metadata
narrows it: `unencrypted_suffix`/`unencrypted_regex` leave a matching key's subtree plain, `encrypted_suffix`/
`encrypted_regex` seal only a matching key's subtree. A file with a `sops:` block and one ENC[ beside a plaintext
password is not sealed, so every leaf is read against those rules.
"""

from __future__ import annotations

import json
import re
from typing import TYPE_CHECKING

if TYPE_CHECKING:
    from collections.abc import Callable, Iterator

_RULE_KEYS = ("unencrypted_suffix", "encrypted_suffix", "unencrypted_regex", "encrypted_regex")
_LINE = re.compile(
    r"^(?P<indent>\s*)(?P<dash>(?:-(?:\s+|$))*)"
    r"(?:(?P<key>\"[^\"]*\"|'[^']*'|[^\s#\"'][^#]*?):(?:\s+|$))?(?P<value>.*)$"
)
# Nothing to seal: sops leaves an empty string, a null and an empty collection as they are.
_EMPTY = {"", '""', "''", "{}", "[]", "null", "~"}


def _rules(meta: dict[str, str]) -> Callable[[str, bool], bool]:
    """(key, sealed above) -> sealed here, per sops's own key rules; the default seals everything."""
    if suffix := meta.get("unencrypted_suffix"):
        return lambda key, above: above and not key.endswith(suffix)
    if regex := meta.get("unencrypted_regex"):
        return lambda key, above: above and not re.search(regex, key)
    if suffix := meta.get("encrypted_suffix"):
        return lambda key, above: above or key.endswith(suffix)
    if regex := meta.get("encrypted_regex"):
        return lambda key, above: above or bool(re.search(regex, key))
    return lambda _key, above: above


def _sealed_by_default(meta: dict[str, str]) -> bool:
    return not any(k in meta for k in ("encrypted_suffix", "encrypted_regex"))


def _is_enc(value: str) -> bool:
    return value.strip("\"'").startswith("ENC[")


def plain_json(text: str) -> list[str]:
    """The json paths holding a plaintext leaf; text that is no json object is not a file sops sealed, so it is named whole."""
    try:
        tree = json.loads(text)
    except ValueError as error:
        return [f"(not json: {error})"]
    if not isinstance(tree, dict):
        return ["(not a json object)"]
    meta = tree.pop("sops", {})
    meta = {k: str(v) for k, v in meta.items() if k in _RULE_KEYS} if isinstance(meta, dict) else {}
    rule = _rules(meta)

    def walk(node: object, path: str, *, sealed: bool) -> Iterator[str]:
        if isinstance(node, dict):
            for k, v in node.items():
                yield from walk(v, f"{path}.{k}" if path else str(k), sealed=rule(str(k), sealed))
        elif isinstance(node, list):
            for i, v in enumerate(node):
                yield from walk(v, f"{path}[{i}]", sealed=sealed)
        elif sealed and node not in (None, "") and not (isinstance(node, str) and _is_enc(node)):
            yield path

    return list(walk(tree, "", sealed=_sealed_by_default(meta)))


def _yaml_meta(lines: list[str]) -> dict[str, str]:
    meta: dict[str, str] = {}
    inside = False
    for ln in lines:
        if ln and not ln[0].isspace():
            inside = ln.startswith("sops:")
        elif inside and (m := re.match(r"^\s+(\w+):\s*(.+?)\s*$", ln)) and m[1] in _RULE_KEYS:
            meta[m[1]] = m[2].strip("\"'")
    return meta


def plain_yaml(text: str) -> list[str]:
    """The yaml keys holding a plaintext leaf, read line by line (sops writes block style, one value per line)."""
    lines = text.splitlines()
    meta = _yaml_meta(lines)
    rule = _rules(meta)
    stack: list[tuple[int, bool]] = []  # (indent of a mapping key, sealed below it)
    plain: list[str] = []
    skip_below: int | None = None  # a block scalar's or the sops block's indent: deeper lines are its text
    for ln in lines:
        if not ln.strip() or ln.lstrip().startswith("#") or ln.strip() == "---":
            continue
        m = _LINE.match(ln)
        if m is None:  # pragma: no cover - the pattern matches any line
            continue
        indent = len(m["indent"])
        if skip_below is not None and indent > skip_below:
            continue
        skip_below = None
        if indent == 0 and ln.startswith("sops:"):
            skip_below = 0
            continue
        key_indent = indent + len(m["dash"] or "")
        while stack and (stack[-1][0] >= key_indent if m["key"] else stack[-1][0] > indent):
            stack.pop()
        above = stack[-1][1] if stack else _sealed_by_default(meta)
        key = (m["key"] or "").strip("\"'")
        sealed = rule(key, above) if key else above
        value = m["value"].split(" #", 1)[0].strip()
        if value in {"|", ">", "|-", ">-", "|+", ">+"}:
            if sealed:
                plain.append(key or ln.strip())
            skip_below = key_indent
            continue
        if key and value in _EMPTY:
            stack.append((key_indent, sealed))
            continue
        if sealed and value not in _EMPTY and not _is_enc(value):
            plain.append(key or value)
    return plain
