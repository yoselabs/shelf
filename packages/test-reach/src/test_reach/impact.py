from __future__ import annotations

from collections import Counter
from dataclasses import dataclass
from pathlib import Path
from typing import TYPE_CHECKING

from test_reach.reach import Reach, _function_names, run
from test_reach.record import _collect

if TYPE_CHECKING:
    from collections.abc import Iterable, Mapping


@dataclass(frozen=True)
class Impact:
    target: str
    reaches: Mapping[str, Reach]
    core: frozenset[tuple[str, str]]
    goes: tuple[str, ...]
    changes: tuple[str, ...]
    unexecuted: tuple[str, ...]
    empty: tuple[str, ...]
    failed: tuple[str, ...]


def _feature(file: str) -> str:
    path = Path(file)
    name = path.stem.removeprefix("real_").removeprefix("fake_").removesuffix("_results")
    return (path.parent / name).as_posix()


def _units(reach: Reach, sources: frozenset[str]) -> frozenset[tuple[str, str]]:
    functions = frozenset((file, name) for file, name in reach.functions if file in sources)
    files = reach.files & sources
    return functions | frozenset((file, "") for file in files - {file for file, _ in functions})


def classify(reaches: Mapping[str, Reach], sources: Iterable[str], target: str) -> Impact:
    inventory = frozenset(sources)
    file, separator, function = target.partition("::")
    feature = _feature(file)
    units = {node: _units(reach, inventory) for node, reach in reaches.items()}
    counts = Counter(unit for hit in units.values() for unit in hit)
    core = frozenset(unit for unit, count in counts.items() if count * 4 > len(reaches))
    goes: list[str] = []
    changes: list[str] = []
    for node, hit in sorted(units.items()):
        touches = (file, function) in hit if separator else any(_feature(path) == feature for path, _ in hit)
        if touches:
            mixed = any(_feature(path) != feature for path, _ in hit - core)
            (changes if mixed else goes).append(node)
    executed = frozenset(file for reach in reaches.values() for file in reach.files)
    return Impact(
        target,
        dict(reaches),
        core,
        tuple(goes),
        tuple(changes),
        tuple(sorted(inventory - executed)),
        tuple(sorted(node for node, hit in units.items() if not hit)),
        tuple(sorted(node for node, reach in reaches.items() if not reach.passed)),
    )


def measure(root: Path, target: str) -> Impact:
    root = root.resolve()
    sources = frozenset(path.relative_to(root).as_posix() for path in sorted((root / "src").rglob("*.py")) if path.is_file())
    file, separator, function = target.partition("::")
    path = (root / file).resolve()
    if not path.is_relative_to(root) or path.relative_to(root).as_posix() not in sources:
        msg = f"target must be a source file under {root / 'src'}: {target}"
        raise ValueError(msg)
    file = path.relative_to(root).as_posix()
    if separator and function not in _function_names(path):
        msg = f"unknown target function: {target}"
        raise ValueError(msg)
    normalized = f"{file}::{function}" if separator else file
    collected = _collect(root, ["tests"], ("src",))
    if collected.exit_code != 0 or not collected.ids:
        msg = f"test collection failed ({collected.exit_code}):\n{collected.output}"
        raise ValueError(msg)
    return classify(run(root, collected.ids), sources, normalized)


def render(report: Impact) -> str:
    groups: dict[str, dict[str, list[str]]] = {}
    categories = (
        ("goes", report.goes),
        ("changes", report.changes),
        ("no in-process reach", report.empty),
        ("failed or not run", report.failed),
    )
    for label, nodes in categories:
        for node in nodes:
            file, _, name = node.partition("::")
            groups.setdefault(file, {}).setdefault(label, []).append(name)
    lines = [f"{report.target}: {len(report.goes)} goes, {len(report.changes)} changes"]
    for file, labels in sorted(groups.items()):
        lines.append(f"{file}:")
        lines.extend(f"  {label}: {', '.join(names)}" for label, names in labels.items())
    lines.append("unexecuted source:")
    lines.extend(f"  {file}" for file in report.unexecuted)
    if not report.unexecuted:
        lines.append("  none")
    return "\n".join(lines) + "\n"
