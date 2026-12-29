from __future__ import annotations

import re
from html.parser import HTMLParser
from typing import TYPE_CHECKING, override

from static_page_check._common import missing_dir, rel

if TYPE_CHECKING:
    from collections.abc import Iterable
    from pathlib import Path

DEFAULT_SINKS = ("innerHTML", "outerHTML", "insertAdjacentHTML", "document.write", "eval(", "new Function")
_SHIPPED = {".html", ".js", ".css"}
_REDUCED_MOTION = re.compile(r"@media\s*\(prefers-reduced-motion:\s*reduce\)\s*\{\s*([^{}]+)\{([^{}]+)\}\s*\}")
_MOTION_SELECTORS = {"*", ":before", ":after"}
_MOTION_DECLARATIONS = {"animation:none!important", "transition:none!important"}


def _shipped(static_dir: Path) -> set[str]:
    return {rel(static_dir, p) for p in sorted(static_dir.rglob("*")) if p.is_file() and p.suffix in _SHIPPED}


def unsafe_sink_problems(static_dir: Path, sinks: Iterable[str] = DEFAULT_SINKS, *, vendored: Iterable[str] = ()) -> list[str]:
    if bad := missing_dir(static_dir):
        return bad
    skipped = {(static_dir / v).resolve() for v in vendored}
    problems: list[str] = []
    for path in sorted(static_dir.rglob("*.js")):
        if path.resolve() in skipped:
            continue
        text = path.read_text(encoding="utf-8")
        problems += [f"{rel(static_dir, path)}: unsafe sink '{sink}'" for sink in sinks if sink in text]
    return problems


def served_problems(static_dir: Path, served: Iterable[str], *, ignore: Iterable[str] = ()) -> list[str]:
    if bad := missing_dir(static_dir):
        return bad
    shipped = _shipped(static_dir) - set(ignore)
    offered = set(served)
    return [f"{name}: shipped but not served" for name in sorted(shipped - offered)] + [
        f"{name}: served but not shipped" for name in sorted(offered - shipped)
    ]


class _Ids(HTMLParser):
    def __init__(self) -> None:
        super().__init__()
        self.by_id: dict[str, dict[str, str | None]] = {}
        self.problems: list[str] = []
        self.elements: list[dict[str, str | None]] = []

    @override
    def handle_starttag(self, tag: str, attrs: list[tuple[str, str | None]]) -> None:
        attributes = dict(attrs)
        self.elements.append(attributes)
        if identity := attributes.get("id"):
            if identity in self.by_id:
                self.problems.append(f"duplicate id '{identity}'")
            self.by_id[identity] = attributes


def _page_problems(parser: _Ids) -> list[str]:
    problems = list(parser.problems)
    for attributes in parser.elements:
        for name in ("aria-controls", "aria-labelledby"):
            problems += [f"{name} '{ref}' matches no id" for ref in (attributes.get(name) or "").split() if ref not in parser.by_id]
        if attributes.get("role") == "dialog" and not (attributes.get("aria-label") or attributes.get("aria-labelledby")):
            problems.append(f"dialog '{attributes.get('id') or '?'}' has no accessible name")
        panel = parser.by_id.get(attributes.get("aria-controls") or "") if attributes.get("role") == "tab" else None
        if panel is not None and (panel.get("role") != "tabpanel" or panel.get("aria-labelledby") != attributes.get("id")):
            problems.append(f"tab '{attributes.get('id')}' and its panel '{attributes.get('aria-controls')}' do not name each other")
    return problems


def html_problems(static_dir: Path) -> list[str]:
    if bad := missing_dir(static_dir):
        return bad
    problems: list[str] = []
    for page in sorted(static_dir.rglob("*.html")):
        parser = _Ids()
        parser.feed(page.read_text(encoding="utf-8"))
        problems += [f"{rel(static_dir, page)}: {p}" for p in _page_problems(parser)]
    return problems


def _motion_problem(css: str) -> str | None:
    rules = list(_REDUCED_MOTION.finditer(css))
    if len(rules) != 1:
        return f"{len(rules)} reduced-motion blocks, need exactly 1"
    rule = rules[0]
    before = css[: rule.start()]
    if before.count("{") != before.count("}"):
        return "the reduced-motion block sits inside another block (a cascade layer), outside which it must stand"
    selectors = {s.strip().replace("::", ":") for s in rule[1].split(",")}
    declarations = {re.sub(r"\s+", "", d) for d in rule[2].split(";") if d.strip()}
    if selectors != _MOTION_SELECTORS or declarations != _MOTION_DECLARATIONS:
        return "the reduced-motion block must be `*, ::before, ::after { animation: none !important; transition: none !important }`"
    return None


def motion_problems(static_dir: Path, css_files: Iterable[str]) -> list[str]:
    if bad := missing_dir(static_dir):
        return bad
    problems: list[str] = []
    for name in css_files:
        path = static_dir / name
        if not path.is_file():
            problems.append(f"{name}: no such file")
        elif problem := _motion_problem(path.read_text(encoding="utf-8")):
            problems.append(f"{name}: {problem}")
    return problems
