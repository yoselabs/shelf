from __future__ import annotations

import re
from collections import defaultdict
from typing import TYPE_CHECKING

from blueprint.stacks.node.design_rules.node_sources import is_test

if TYPE_CHECKING:
    from collections.abc import Iterable, Mapping, Sequence
    from pathlib import Path

    from blueprint.comment_ban import Hit
    from blueprint.escape_scan import Key

RULES = ("node-swallowed-error", "node-boolean-behavior", "node-fixed-test-wait", "node-copied-helper")
_MIN_TOKENS = 25
_MIN_STATEMENTS = 2
_MIN_FILES = 2
_TOKEN = re.compile(r'//[^\n]*|/\*[\s\S]*?\*/|"(?:\\.|[^"\\])*"|\'(?:\\.|[^\'\\])*\'|`(?:\\.|[^`\\])*`|[\w$]+|=>|===|!==|&&|\|\||[^\s]')


def tokens(text: str) -> list[str]:
    return [m.group() for m in _TOKEN.finditer(text) if not m.group().startswith(("//", "/*"))]


def _generated_header(source: bytes) -> bool:
    text = source.decode("utf-8").lstrip("\ufeff \t\r\n")
    for match in _TOKEN.finditer(text):
        comment = match.group()
        if not comment.startswith(("//", "/*")):
            break
        if re.search(r"@generated\b|\bdo not edit\b", comment, re.IGNORECASE):
            return True
    return False


def _test_callback(prefix: bytes) -> bool:
    parts = tokens(prefix.decode("utf-8"))
    stack: list[int] = []
    for at, part in enumerate(parts):
        if part in {"(", "[", "{"}:
            stack.append(at)
        elif part in {")", "]", "}"} and stack:
            stack.pop()
    if not stack or parts[stack[-1]] != "(" or parts[-1] not in {"(", ","}:
        return False
    return _test_callee(parts, stack[-1] - 1)


def _test_callee(parts: list[str], at: int) -> bool:
    while at >= 0:
        if parts[at] == ")":
            depth = 1
            at -= 1
            while at >= 0 and depth:
                depth += (parts[at] == ")") - (parts[at] == "(")
                at -= 1
            if at < 0 or parts[at] != "each":
                return False
        elif parts[at].startswith("`"):
            at -= 1
            if at < 0 or parts[at] != "each":
                return False
        if parts[at] in {"only", "skip", "each"} and at >= 1 and parts[at - 1] == ".":
            at -= 2
        else:
            return parts[at] in {"it", "test"} and (at == 0 or parts[at - 1] != ".")
    return False


def closing(parts: list[str], start: int) -> int:
    depth = 0
    opener = parts[start]
    closer = {"(": ")", "{": "}", "[": "]"}[opener]
    for at in range(start, len(parts)):
        if parts[at] == opener:
            depth += 1
        elif parts[at] == closer:
            depth -= 1
            if depth == 0:
                return at
    return len(parts)


def function(parts: list[str]) -> tuple[list[str], list[str], str] | None:
    if not parts or parts[0] in {"catch", "new", "await"}:
        return None
    if "=>" in parts and ("(" not in parts or parts.index("=>") < parts.index("(")):
        at = parts.index("=>")
        params, rest, name = parts[:at], parts[at:], ""
    elif "(" in parts:
        left = parts.index("(")
        right = closing(parts, left)
        if right >= len(parts):
            return None
        name = parts[left - 1] if left else ""
        rest = parts[right + 1 :]
        params = parts[left + 1 : right]
    else:
        return None
    if rest[:1] == [":"] and "{" in rest:
        prefix = rest[: rest.index("{")]
        if "is" in prefix:
            return None
        rest = rest[rest.index("{") :]
    if rest[:1] == ["=>"]:
        rest = rest[1:]
    elif not rest or rest[0] != "{":
        return None
    if rest and rest[0] == "{":
        rest = rest[1 : closing(rest, 0)]
    return params, rest, name


def swallowed(parts: list[str]) -> bool:
    if parts[:1] == ["catch"]:
        start = parts.index("{") if "{" in parts else len(parts)
        body = parts[start + 1 : -1]
        param = parts[2] if parts[1:2] == ["("] else ""
    else:
        if "catch" not in parts:
            return False
        at = parts.index("catch")
        if at == 0 or parts[at - 1] != "." or parts[at + 1 : at + 2] != ["("]:
            return False
        parsed = function(parts[at + 2 : -1])
        if parsed is None:
            return False
        params, body, _ = parsed
        param = params[0] if params else ""
    if not body or all(p == ";" for p in body):
        return True
    return "throw" not in body and (not param or param not in body) and not any(p == "(" for p in body)


def boolean_behavior(parts: list[str]) -> bool:
    parsed = function(parts)
    if parsed is None:
        return False
    params, body, name = parsed
    if re.fullmatch(r"set[A-Z].*", name) or (name[:1].isupper()) or "is" in parts[: parts.index("{") if "{" in parts else 0]:
        return False
    names = [
        params[i]
        for i in range(len(params) - 2)
        if params[i + 1 : i + 3] in ([":", "boolean"], ["=", "true"], ["=", "false"]) or params[i + 1 : i + 4] == ["?", ":", "boolean"]
    ]
    for name in names:
        for at, part in enumerate(body):
            if part in {"if", "switch", "while"} and body[at + 1 : at + 2] == ["("]:
                end = closing(body, at + 1)
                if name in body[at + 2 : end]:
                    return True
            if part == name and any(p in {"?", "&&", "||"} for p in body[at + 1 : at + 4]):
                return True
    return False


def fixed_wait(parts: list[str], path: str) -> bool:
    if not is_test(path):
        return False
    for at, part in enumerate(parts):
        if (
            at in {0, 2}
            and part in {"sleep", "delay", "waitForTimeout"}
            and parts[at + 1 : at + 2] == ["("]
            and at + 2 < len(parts)
            and re.fullmatch(r"\d[\d_]*", parts[at + 2])
        ):
            return True
        if at == 1 and parts[0] == "new" and part == "Promise" and "setTimeout" in parts[at:]:
            timer = parts.index("setTimeout", at)
            if "," in parts[timer:]:
                comma = parts.index(",", timer)
                if comma + 1 < len(parts) and re.fullmatch(r"\d[\d_]*", parts[comma + 1]):
                    return True
    return False


def scan(_repo: Path, files: Sequence[str], _all_files: Sequence[str], hits: Sequence[Hit]) -> Mapping[Key, tuple[str, ...]]:
    found: dict[Key, tuple[str, ...]] = {}
    copies: dict[tuple[str, ...], list[Hit]] = defaultdict(list)
    sources = {
        path: (_repo / path).read_bytes() for path in {h.path for h in hits if h.rule.removesuffix("-tsx") == "node-behavior-candidate"}
    }
    jsx = [hit for hit in hits if hit.rule.removesuffix("-tsx") == "node-jsx-render"]
    selected = set(files)
    generated = {path for path, source in sources.items() if _generated_header(source)}
    waits: set[tuple[str, int]] = set()
    for hit in hits:
        if hit.rule.removesuffix("-tsx") != "node-behavior-candidate":
            continue
        parts = tokens(sources[hit.path][hit.start : hit.end].decode("utf-8"))
        parsed = function(parts)
        if parsed is not None:
            _, body, name = parsed
            if (
                len(body) >= _MIN_TOKENS
                and body.count(";") >= _MIN_STATEMENTS
                and hit.path not in generated
                and not _test_callback(sources[hit.path][: hit.start])
            ):
                copies[tuple("$self" if name and p == name else p for p in body)].append(hit)
        if hit.path not in selected:
            continue
        rules = []
        if swallowed(parts):
            rules.append((RULES[0], "Handle or propagate the error."))
        if boolean_behavior(parts) and not _renders_jsx(hit, jsx):
            rules.append((RULES[1], "Split behavior selected by a boolean parameter into named operations."))
        if parsed is None and fixed_wait(parts, hit.path) and (hit.path, hit.line) not in waits:
            waits.add((hit.path, hit.line))
            rules.append((RULES[2], "Wait for a condition instead of a fixed duration."))
        for rule, message in rules:
            key = rule, hit.path
            found[key] = (*found.get(key, ()), f"{hit.path}:{hit.line}: {message}")
    _report_copies(copies.values(), selected, found)
    return found


def _report_copies(copies: Iterable[list[Hit]], selected: set[str], found: dict[Key, tuple[str, ...]]) -> None:
    groups = [group for group in copies if len({h.path for h in group}) >= _MIN_FILES]
    for group in groups:
        if any(outer is not group and all(any(_contains(parent, child) for parent in outer) for child in group) for outer in groups):
            continue
        for hit in group:
            if hit.path in selected:
                key = RULES[3], hit.path
                found[key] = (*found.get(key, ()), f"{hit.path}:{hit.line}: Extract the helper copied across files.")


def _contains(parent: Hit, child: Hit) -> bool:
    return parent.path == child.path and parent.start < child.start and child.end <= parent.end


def _renders_jsx(function_hit: Hit, jsx: Sequence[Hit]) -> bool:
    return any(node.path == function_hit.path and function_hit.start <= node.start and node.end <= function_hit.end for node in jsx)
