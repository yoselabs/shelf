"""The code that still imports a module a renamed shelf package moved: each site, and the exact edit that moves it (shelf-nbmm.196).

`shelf_sources.toml` `[renamed_imports]` names the old and the new module of a rename (`settings_base` -> `layered_config.env`). An
import of exactly the old module is moved by changing that module name alone, so every other byte of the file stays:

| site | edit |
|---|---|
| `from old import a, b` | `from new import a, b` |
| `import old` | `import new as old` (every `old.attr` below it still resolves) |
| `import old as x` | `import new as x` |

Every other site is named but never edited, because the map does not say where it lands: a submodule (`old.sub`), a statement
holding several modules, one split over lines, a string that names the module (a patch target, `import_module`), a file that
does not parse. Such a site is for an agent, with the step.
"""

from __future__ import annotations

import ast
import re
from dataclasses import dataclass
from typing import TYPE_CHECKING

if TYPE_CHECKING:
    from collections.abc import Iterable


@dataclass(frozen=True)
class Site:
    """One place the old module is named: `before` and `after` as shown to a reader; `after` is None when only an agent can move it.

    `span` is the (line index, start, end) of the module name inside the text, the part an edit replaces with `inserted`.
    """

    line: int
    before: str
    after: str | None
    why: str = ""
    span: tuple[int, int, int] | None = None
    inserted: str = ""

    @property
    def mechanical(self) -> bool:
        return self.after is not None


_LINE = re.compile(r"[^\r\n]*(?:\r\n|\r|\n)|[^\r\n]+")


def _source_lines(text: str) -> list[str]:
    """The lines of `text` as `ast` counts them (only `\\n`, `\\r\\n` and `\\r` end one), each with its ending."""
    return _LINE.findall(text)


def _byte_to_char(line: str, offset: int) -> int:
    """`ast` counts a column in UTF-8 bytes; a line is indexed in characters."""
    return len(line.encode("utf-8")[:offset].decode("utf-8"))


def _unprovable(node_line: int, shown: str, why: str) -> Site:
    return Site(node_line, shown, None, why)


def _from_site(lines: list[str], node: ast.ImportFrom, old: str, new: str) -> Site | None:
    module = node.module or ""
    if node.level or not (module == old or module.startswith(f"{old}.")):
        return None
    shown = f"from {module} import"
    if module != old:
        return _unprovable(node.lineno, shown, f"`{module}` is a submodule: the rename map does not say where it lands in `{new}`")
    line = lines[node.lineno - 1]
    found = re.compile(rf"from\s+({re.escape(old)})(?![\w.])").match(line, _byte_to_char(line, node.col_offset))
    if found is None:
        return _unprovable(node.lineno, shown, "the statement is split over lines: edit the module name by hand")
    return Site(node.lineno, shown, f"from {new} import", span=(node.lineno - 1, *found.span(1)), inserted=new)


def _import_site(lines: list[str], node: ast.Import, old: str, new: str) -> Site | None:
    named = [alias for alias in node.names if alias.name == old or alias.name.startswith(f"{old}.")]
    if not named:
        return None
    shown = f"import {named[0].name}"
    if len(node.names) > 1:
        return _unprovable(node.lineno, shown, "the statement imports several modules: put the old one in its own statement first")
    if named[0].name != old:
        return _unprovable(node.lineno, shown, f"`{named[0].name}` is a submodule: the rename map does not say where it lands in `{new}`")
    line = lines[node.lineno - 1]
    found = re.compile(rf"import\s+({re.escape(old)})(?![\w.])(\s+as\s+\w+)?").match(line, _byte_to_char(line, node.col_offset))
    if found is None:
        return _unprovable(node.lineno, shown, "the statement is split over lines: edit the module name by hand")
    aliased = bool(found.group(2))
    inserted = new if aliased else f"{new} as {old}"
    after = f"import {new}{found.group(2)}" if aliased else f"import {new} as {old}"
    return Site(node.lineno, shown + (found.group(2) or ""), after, span=(node.lineno - 1, *found.span(1)), inserted=inserted)


def _string_sites(tree: ast.AST, old: str) -> list[Site]:
    named = re.compile(rf"{re.escape(old)}(\.[\w.]+)?")
    return [
        _unprovable(node.lineno, f'"{node.value}"', "a string names the old module (a patch target or a dynamic import): edit it by hand")
        for node in ast.walk(tree)
        if isinstance(node, ast.Constant) and isinstance(node.value, str) and named.fullmatch(node.value)
    ]


def unreadable(old: str, reason: str) -> Site:
    """The site standing for a file that is not UTF-8 and so cannot be read for imports."""
    return _unprovable(1, old, f"the file is not UTF-8 ({reason}): edit its imports by hand")


def find(text: str, old: str, new: str) -> tuple[Site, ...]:
    """Every site of `old` in a python file's `text`, in line order."""
    try:
        tree = ast.parse(text)
    except (SyntaxError, ValueError):
        return (_unprovable(1, old, "the file does not parse: edit its imports by hand"),) if old in text else ()
    lines = _source_lines(text)
    found: list[Site] = []
    for node in ast.walk(tree):
        site = None
        if isinstance(node, ast.ImportFrom):
            site = _from_site(lines, node, old, new)
        elif isinstance(node, ast.Import):
            site = _import_site(lines, node, old, new)
        if site is not None:
            found.append(site)
    found.extend(_string_sites(tree, old))
    return tuple(sorted(found, key=lambda site: (site.line, site.before)))


def rewrite(text: str, sites: Iterable[Site]) -> str:
    """`text` with the mechanical `sites` moved, last first so an earlier span stays where it was."""
    lines = _source_lines(text)
    for site in sorted((s for s in sites if s.span is not None), key=lambda s: s.span or (0, 0, 0), reverse=True):
        index, start, end = site.span or (0, 0, 0)
        lines[index] = lines[index][:start] + site.inserted + lines[index][end:]
    return "".join(lines)
