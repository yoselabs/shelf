from __future__ import annotations

import json
import re
from fnmatch import fnmatchcase
from pathlib import PurePosixPath
from typing import TYPE_CHECKING

from blueprint.engine import ownership
from blueprint.model_walk import as_list, toml_table
from blueprint.stacks.node import vitest_config
from blueprint.stacks.node.design_rules.node_sources import is_config, is_test
from blueprint.stacks.node.part_scope import configured_parts
from blueprint.stacks.node.settings import resolve_settings

if TYPE_CHECKING:
    from collections.abc import Mapping, Sequence
    from pathlib import Path

    from blueprint.comment_ban import Hit
    from blueprint.escape_scan import Key

RULES = ("node-coverage-all-sources",)
_CONFIGS = tuple(f"{name}.config.{suffix}" for name in ("vitest", "vite") for suffix in ("ts", "mts", "cts", "js", "mjs", "cjs"))
_NON_SOURCE = frozenset({"__snapshots__", "testdata", "generated", "__generated__", "dist", "build", "coverage"})


def _source(path: str) -> bool:
    file = PurePosixPath(path)
    return _NON_SOURCE.isdisjoint(file.parts) and not file.stem.endswith(".d") and not is_test(path) and not is_config(path)


def _glob(path: str, pattern: str) -> bool:
    if match := re.search(r"\{([^{}]+)\}", pattern):
        return any(_glob(path, pattern[: match.start()] + item + pattern[match.end() :]) for item in match[1].split(","))
    if not any(c in pattern for c in "*?["):
        return path == pattern.rstrip("/") or path.startswith(pattern.rstrip("/") + "/")
    parts = pattern.removeprefix("./").split("/")
    names = path.split("/")

    def matches(at: int, here: int) -> bool:
        if at == len(parts):
            return here == len(names)
        if parts[at] == "**":
            return any(matches(at + 1, n) for n in range(here, len(names) + 1))
        return here < len(names) and fnmatchcase(names[here], parts[at]) and matches(at + 1, here + 1)

    return matches(0, 0)


def _patterns(value: object) -> list[str] | None:
    if not isinstance(value, list) or any(not isinstance(v, str) for v in as_list(value)):
        return None
    return [v for v in as_list(value) if isinstance(v, str)]


def _coverage_matches(path: str, patterns: list[str]) -> bool:
    return any(_glob(path, p) for p in patterns)


def _requested(folder: Path) -> bool:
    package = folder / "package.json"
    if not package.is_file():
        return False
    text = package.read_text(encoding="utf-8")
    return "vitest" in text and "coverage" in text


def _coverage_settings(folder: Path) -> tuple[dict[str, object] | None, str, bool]:
    config = folder if folder.is_file() else next((folder / name for name in _CONFIGS if (folder / name).is_file()), None)
    folder = config.parent if config else folder
    requested = _requested(folder)
    if config is None:
        return ({}, "no Vitest config with explicit coverage.include", False) if requested else (None, "", False)
    try:
        data = (
            toml_table(json.loads(config.read_text(encoding="utf-8")), "vitest")
            if config.name == "package.json"
            else vitest_config.read(config)
        )
    except vitest_config.StaticConfigError:
        return (
            ({}, f"cannot statically read {config.name}; coverage inclusion is unproven", False)
            if requested or "coverage" in config.read_text(encoding="utf-8")
            else (None, "", False)
        )
    test = toml_table(data, "test")
    coverage = test.get("coverage")
    if not requested and coverage is None:
        return None, "", "projects" in test
    if not isinstance(coverage, dict):
        return {}, f"{config.name} has no explicit coverage.include", "projects" in test
    root = test.get("root", data.get("root", "."))
    if not isinstance(root, str) or root.startswith("/") or ".." in PurePosixPath(root).parts:
        return {}, f"cannot statically resolve root in {config.name}", "projects" in test
    return {**coverage, "root": root}, config.name, "projects" in test


def _reason(path: str, coverage: dict[str, object], config: str) -> str:
    include = _patterns(coverage.get("include"))
    exclude = _patterns(coverage.get("exclude", []))
    if include is None:
        return f"{config}: declare coverage.include; the default counts only files imported by tests"
    if exclude is None:
        return f"cannot statically read coverage.exclude in {config}"
    if any(
        p.startswith("!") or any(c in p for c in "[\\()") or any("," not in group for group in re.findall(r"\{([^{}]*)\}", p))
        for p in (*include, *exclude)
    ):
        return f"cannot statically evaluate coverage glob syntax in {config}"
    provider = coverage.get("provider", "v8")
    if not isinstance(provider, str) or provider not in {"v8", "istanbul"}:
        return f"cannot statically prove coverage with custom provider in {config}"
    if not _coverage_matches(path, include) or _coverage_matches(path, exclude):
        return f"not counted by coverage.include/exclude in {config}"
    return ""


def _coverage_part_settings(repo: Path, files: Sequence[str]) -> dict[str, tuple[str, tuple[PurePosixPath, ...]]]:
    parts = configured_parts(repo)
    indexed = {part.folder: part for part in parts}
    bases = {
        part.folder: (PurePosixPath(config.path),) if (config := resolve_settings(repo, part).configs.get("tests")) else ()
        for part in parts
    }
    return {path: (owner.folder, bases[owner.folder]) for path in files if (owner := ownership.owner_from(path, indexed.get)) is not None}


def scan(repo: Path, files: Sequence[str], _all_files: Sequence[str], _hits: Sequence[Hit]) -> Mapping[Key, tuple[str, ...]]:
    settings: dict[PurePosixPath, tuple[dict[str, object] | None, str, bool]] = {}
    found: dict[Key, tuple[str, ...]] = {}
    origins = _coverage_part_settings(repo, files)
    for path in files:
        origin = origins.get(path)
        if not _source(PurePosixPath(path).relative_to(origin[0]).as_posix() if origin else path):
            continue
        ancestors = list(origin[1]) if origin else list(PurePosixPath(path).parents)
        for parent in ancestors:
            if parent not in settings:
                settings[parent] = _coverage_settings(repo / parent)
        owners = [parent for parent in ancestors if settings[parent][0] is not None]
        if not owners:
            continue
        global_owners = [parent for parent in reversed(owners) if settings[parent][2]]
        owner = global_owners[0] if global_owners else owners[0]
        coverage, config, _ = settings[owner]
        if coverage is None:
            continue
        root = (owner.parent if origin else owner) / str(coverage.get("root", "."))
        relative = PurePosixPath(path)
        reason = (
            _reason(relative.relative_to(root).as_posix(), coverage, config)
            if relative.is_relative_to(root)
            else f"outside coverage root in {config}"
        )
        if reason:
            found[RULES[0], path] = (f"{path}: coverage must count every authored source: {reason}",)
    return found
