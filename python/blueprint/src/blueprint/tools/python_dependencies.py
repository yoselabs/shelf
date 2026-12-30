from __future__ import annotations

import json
import re
import tomllib
from pathlib import Path
from typing import TYPE_CHECKING

from blueprint import toml_spans
from blueprint.model_walk import as_list, toml_table
from blueprint.names import canonical_name

if TYPE_CHECKING:
    from collections.abc import Mapping, Sequence

STACKS = frozenset({"python", "python-uv"})
SUPPORTED = STACKS | {"node", "node-tooling"}
PROJECT = "pyproject.toml"

_SHELF = ("blueprint", "gate-runner", "gate-runner-python")
_NAME = re.compile(r"[A-Za-z0-9][A-Za-z0-9._-]*")


def adopted(data: dict[str, object], requirements: Sequence[tuple[str, str]]) -> bool:
    names = {canonical_name(str(toml_table(data, "project").get("name", "")))}
    names.update(canonical_name(match.group()) for _, requirement in requirements if (match := _NAME.match(requirement.lstrip())))
    sources = toml_table(data, "tool", "uv", "sources")
    names.update(
        canonical_name(name) for name, source in sources.items() if toml_table(source).get("git") and toml_table(source).get("tag")
    )
    return bool(names & {"blueprint", "gate-runner"})


def repo_plan(
    repo: Path, folders: set[str], fallback: str, wanted: Mapping[str, str], sources: Mapping[str, Mapping[str, str]]
) -> dict[str, str]:
    mise = next((repo / name for name in (".config/mise.toml", "mise.toml") if (repo / name).is_file()), None)
    held = toml_table(tomllib.loads(mise.read_text()), "tools") if mise else {}
    provided = frozenset({"rust-just"}) if "just" in held else frozenset()
    changed: dict[str, str] = {}
    for folder in sorted(folders or {fallback}):
        path = repo / folder / "pyproject.toml"
        before = path.read_text() if path.is_file() else "[tool.uv]\npackage = false\n"
        after = planned(before, provided, wanted, sources)
        if not path.is_file() or after != before:
            changed[path.relative_to(repo).as_posix()] = after
    return changed


def commands(repo: Path, owners: Sequence[str]) -> list[tuple[tuple[str, ...], Path]]:
    return [(argv, repo / folder) for folder in owners for argv in (("uv", "lock"), ("uv", "sync", "--locked"))]


def requirements(packaged: Mapping[str, str]) -> dict[str, str]:
    tools = tomllib.loads((Path(__file__).parent.parent / "tool_versions.toml").read_text())["tool"]
    versions = {str(tool["name"]): str(tool["version"]) for tool in tools}
    versions.update({name: packaged[name] for name in _SHELF})
    return {name: f"{name}{'[pytest]' if name == 'gate-runner-python' else ''}=={version}" for name, version in versions.items()}


def shelf_packages(packages: Mapping[str, Sequence[str]]) -> tuple[str, ...]:
    found = set(_SHELF)
    pending = list(_SHELF)
    while pending:
        for requirement in packages[pending.pop()]:
            match = _NAME.match(requirement)
            name = canonical_name(match.group()) if match else ""
            if name in packages and name not in found:
                found.add(name)
                pending.append(name)
    return tuple(sorted(found))


def _held_names(data: dict[str, object]) -> set[str]:
    project = toml_table(data, "project")
    groups = toml_table(data, "dependency-groups")
    pending = ["dev"]
    visited: set[str] = set()
    arrays = [project.get("dependencies", [])]
    while pending:
        group = pending.pop()
        if group in visited:
            continue
        visited.add(group)
        values = as_list(groups.get(group, []))
        arrays.append(values)
        pending.extend(included for value in values if isinstance(included := toml_table(value).get("include-group"), str))
    return {
        canonical_name(match.group())
        for array in arrays
        for value in as_list(array)
        if isinstance(value, str) and (match := _NAME.match(value))
    }


def planned(text: str, provided: frozenset[str], wanted: Mapping[str, str], wanted_sources: Mapping[str, Mapping[str, str]]) -> str:
    data = tomllib.loads(text)
    names = _held_names(data) | provided
    missing = [requirement for name, requirement in wanted.items() if canonical_name(name) not in names]
    if missing:
        dev = toml_table(data, "dependency-groups").get("dev")
        if isinstance(dev, list):
            start, _ = toml_spans.Spans(text).ranges["dependency-groups", "dev"][0]
            text = f"{text[: start + 1]}{', '.join(json.dumps(dep) for dep in missing)}{', ' if dev else ''}{text[start + 1 :]}"
        else:
            text = toml_spans.add(text, ("dependency-groups", "dev"), json.dumps(missing))
    sources = toml_table(data, "tool", "uv", "sources")
    for name, source in wanted_sources.items():
        if name not in sources:
            value = "{ " + ", ".join(f"{key} = {json.dumps(value)}" for key, value in source.items()) + " }"
            text = toml_spans.add(text, ("tool", "uv", "sources", name), value)
    tomllib.loads(text)
    return text
