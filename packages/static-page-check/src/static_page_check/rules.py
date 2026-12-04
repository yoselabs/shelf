"""Browser-free page rules: unsafe DOM sinks, served equals shipped, ids and ARIA, reduced motion. Each returns problem strings."""

from __future__ import annotations

import re
from html.parser import HTMLParser
from typing import TYPE_CHECKING

if TYPE_CHECKING:
    from collections.abc import Iterable
    from pathlib import Path

DEFAULT_SINKS = ("innerHTML", "outerHTML", "insertAdjacentHTML", "document.write", "eval(", "new Function")
_SHIPPED = {".html", ".js", ".css"}
_REDUCED_MOTION = re.compile(r"@media\s*\(prefers-reduced-motion:\s*reduce\)\s*\{\s*([^{}]+)\{([^{}]+)\}\s*\}")
_MOTION_SELECTORS = {"*", ":before", ":after"}
_MOTION_DECLARATIONS = {"animation:none!important", "transition:none!important"}


def _missing_dir(static_dir: Path) -> list[str]:
    return [] if static_dir.is_dir() else [f"{static_dir}: not a directory"]


def _rel(static_dir: Path, path: Path) -> str:
    return path.relative_to(static_dir).as_posix()


def _shipped(static_dir: Path) -> set[str]:
    return {_rel(static_dir, p) for p in static_dir.rglob("*") if p.is_file() and p.suffix in _SHIPPED}


def unsafe_sink_problems(static_dir: Path, sinks: Iterable[str] = DEFAULT_SINKS, *, vendored: Iterable[str] = ()) -> list[str]:
    """Problems with DOM sinks that turn data into markup or code, written in any `.js` file (``vendored`` files are not scanned).

    A page that builds its DOM with `textContent` and element creation never needs one. The scan is plain substring search over
    the source, so a sink named in a comment is a problem too.
    """
    if bad := _missing_dir(static_dir):
        return bad
    skipped = {(static_dir / v).resolve() for v in vendored}
    problems: list[str] = []
    for path in sorted(static_dir.rglob("*.js")):
        if path.resolve() in skipped:
            continue
        text = path.read_text(encoding="utf-8")
        problems += [f"{_rel(static_dir, path)}: unsafe sink '{sink}'" for sink in sinks if sink in text]
    return problems


def served_problems(static_dir: Path, served: Iterable[str], *, ignore: Iterable[str] = ()) -> list[str]:
    """Problems when the `.html`, `.js` and `.css` files shipped under ``static_dir`` differ from the paths the server ``served``.

    A shipped file the server does not answer is a 404 behind some import; a served path with no file is dead. ``ignore`` names
    shipped files that are sources only (a stylesheet before its build), relative to ``static_dir``.
    """
    if bad := _missing_dir(static_dir):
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
        if attributes.get("role") == "tab" and (panel := parser.by_id.get(attributes.get("aria-controls") or "")):
            if panel.get("role") != "tabpanel" or panel.get("aria-labelledby") != attributes.get("id"):
                problems.append(f"tab '{attributes.get('id')}' and its panel '{attributes.get('aria-controls')}' do not name each other")
    return problems


def html_problems(static_dir: Path) -> list[str]:
    """Problems with ids and ARIA in every `.html` file: ids unique, `aria-controls` and `aria-labelledby` resolve to an id,
    a `role="dialog"` is named, a `role="tab"` and the `tabpanel` it controls name each other.

    Only the markup is read: an id that script creates later does not exist for this check.
    """
    if bad := _missing_dir(static_dir):
        return bad
    problems: list[str] = []
    for page in sorted(static_dir.rglob("*.html")):
        parser = _Ids()
        parser.feed(page.read_text(encoding="utf-8"))
        problems += [f"{_rel(static_dir, page)}: {p}" for p in _page_problems(parser)]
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
    """Problems with the `prefers-reduced-motion` rule of each of ``css_files`` (source and built alike).

    Each needs exactly one block, outside any cascade layer, that turns animation and transition off with `!important` on every
    element and pseudo-element, so final visibility and position are kept.
    """
    if bad := _missing_dir(static_dir):
        return bad
    problems: list[str] = []
    for name in css_files:
        path = static_dir / name
        if not path.is_file():
            problems.append(f"{name}: no such file")
        elif problem := _motion_problem(path.read_text(encoding="utf-8")):
            problems.append(f"{name}: {problem}")
    return problems
