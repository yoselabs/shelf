from __future__ import annotations

from dataclasses import dataclass
from datetime import date
from typing import TYPE_CHECKING

from any_arch.source import sources

if TYPE_CHECKING:
    from collections.abc import Callable, Iterable, Mapping
    from pathlib import Path

    from any_arch.source import Source

Hit = tuple[str, int]


@dataclass(frozen=True)
class Row:
    reason: str
    count: int | None = None
    until: date | None = None


@dataclass(frozen=True)
class Rule:
    name: str
    fix: str
    find: Callable[[Source], Iterable[Hit]]
    rows: Mapping[str, Row]
    kinds: tuple[str, ...] = ()
    scope: tuple[str, ...] = ("{member}/src/**/*.py",)
    debt_until: date | None = None


def rows(reason: str, *keys: str | tuple[str, int], until: date | None = None) -> dict[str, Row]:
    return {k if isinstance(k, str) else k[0]: Row(reason, None if isinstance(k, str) else k[1], until) for k in keys}


def findings(rule: Rule, root: Path) -> dict[str, list[int]]:
    found: dict[str, list[int]] = {}
    for source in sources(root, rule.scope):
        for key, line in rule.find(source):
            found.setdefault(key, []).append(line)
    return {key: sorted(lines) for key, lines in found.items()}


def _bad_reason(reason: str, kinds: tuple[str, ...]) -> bool:
    if not reason.strip():
        return True
    return bool(kinds) and not reason.startswith(tuple(f"{kind}: " for kind in kinds))


def _deadline_problem(key: str, row: Row, rule: Rule, today: date) -> str | None:
    until = row.until or (rule.debt_until if row.reason.startswith("debt:") else None)
    if until is None and row.reason.startswith("debt:"):
        return f"undated: {key} is debt with no `until`; give the row (or the rule's `debt_until`) a date, or make it `outcome:`"
    if until is not None and today > until:
        return f"expired: {key} was covered until {until}; fix the hit, or renew the row with a new date and the reason it still stands"
    return None


def check(rule: Rule, root: Path, today: date | None = None) -> None:
    today = today or date.today()  # noqa: DTZ011
    found = findings(rule, root)
    problems: list[str] = []
    for key, lines in found.items():
        row = rule.rows.get(key)
        if row is None:
            problems.append(f"new: {key} at lines {lines}")
        elif row.count is not None and len(lines) > row.count:
            problems.append(f"over: {key} has {len(lines)} hits, its row allows {row.count}")
    for key, row in rule.rows.items():
        hits = len(found.get(key, ()))
        if hits == 0:
            problems.append(f"stale: {key} has no hit; delete its row")
        elif row.count is not None and hits < row.count:
            problems.append(f"stale: {key} has {hits} hits, its row says {row.count}")
        if (late := _deadline_problem(key, row, rule, today)) is not None:
            problems.append(late)
        if _bad_reason(row.reason, rule.kinds):
            problems.append(f"reason: {key} needs a non-blank reason starting with one of {list(rule.kinds) or 'any text'}")
    if problems:
        raise AssertionError(f"{rule.name}: {rule.fix}\n" + "\n".join(problems))


def plant(rule: Rule, tmp_path: Path, source: str, path: str = "packages/pkg/src/pkg/mod.py") -> dict[str, list[int]]:
    module = tmp_path / path
    module.parent.mkdir(parents=True, exist_ok=True)
    module.write_text(source, encoding="utf-8")
    directory = next((p.parent for p in module.parents if p.name in {"src", "tests", "bench"}), None)
    if directory is not None and directory != tmp_path:
        manifest = tmp_path / "pyproject.toml"
        text = manifest.read_text(encoding="utf-8") if manifest.is_file() else ""
        if "[tool.uv.workspace]" not in text:
            parent = directory.parent.relative_to(tmp_path).as_posix()
            manifest.write_text(text + f'\n[tool.uv.workspace]\nmembers = ["{parent}/*"]\n', encoding="utf-8")
        project = directory / "pyproject.toml"
        try:
            with project.open("x", encoding="utf-8") as stream:
                stream.write(f'[project]\nname = "{directory.name}"\n')
        except FileExistsError:
            return findings(rule, tmp_path)
    return findings(rule, tmp_path)
