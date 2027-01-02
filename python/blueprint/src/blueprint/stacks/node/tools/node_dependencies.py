from __future__ import annotations

import json
import tomllib
from pathlib import Path
from typing import TYPE_CHECKING

from blueprint import toml_spans
from blueprint.model_walk import toml_table
from blueprint.stacks.node.tools import floor_biome, node_commands

if TYPE_CHECKING:
    from collections.abc import Mapping


def repo_plan(repo: Path, stacks: tuple[str, ...], stack_folders: tuple[tuple[str, str], ...]) -> dict[str, str]:
    changed: dict[str, str] = {}
    for stack, folder in stack_folders:
        if stack not in {"node", "node-tooling"}:
            continue
        path = repo / folder / "package.json"
        before = path.read_text()
        needed = tooling_requirements if stack == "node-tooling" else requirements
        after = planned(before, needed(repo / folder))
        if before != after or not (path.parent / "pnpm-lock.yaml").is_file():
            changed[path.relative_to(repo).as_posix()] = after
    if set(stacks) & {"node", "node-tooling"}:
        mise = next((name for name in (".config/mise.toml", "mise.toml") if (repo / name).is_file()), ".config/mise.toml")
        before = (repo / mise).read_text() if (repo / mise).is_file() else ""
        held = toml_table(tomllib.loads(before), "tools")
        after = before
        for tool, version in pins().items():
            if tool not in held:
                after = toml_spans.add(after, ("tools", tool), json.dumps(version))
        if before != after:
            changed[mise] = after
    return changed


def commands(repo: Path, changes: Mapping[str, str]) -> list[tuple[tuple[str, ...], Path]]:
    found: list[tuple[tuple[str, ...], Path]] = [
        (argv, (repo / name).parent)
        for name in changes
        if name.endswith("package.json")
        for argv in (node_commands.LOCK_ONLY, node_commands.INSTALL)
    ]
    missing_lock = any(
        (repo / name).is_file() and not (repo / name).with_suffix(".lock").is_file() for name in (".config/mise.toml", "mise.toml")
    )
    if any(name.endswith("mise.toml") for name in changes) or (changes and missing_lock):
        found.append((("mise", "lock"), repo))
    return found


def pins() -> dict[str, str]:
    data = tomllib.loads(Path(__file__).with_suffix(".toml").read_text())
    return {str(name): str(version) for name, version in data["tools"].items()}


def requirements(root: Path) -> dict[str, str]:
    versions = tomllib.loads(Path(__file__).with_suffix(".toml").read_text())["dependencies"]
    if not sorted(root.glob("vite.config.*")):
        del versions["vite"]
    return {floor_biome.PACKAGE: floor_biome.VERSION, **{str(name): str(version) for name, version in versions.items()}}


def tooling_requirements(root: Path) -> dict[str, str]:
    selected = {floor_biome.PACKAGE}
    if sorted(root.glob("knip.json*")):
        selected.add("knip")
    if sorted(root.glob(".dependency-cruiser.*")):
        selected.add("dependency-cruiser")
    return {name: version for name, version in requirements(root).items() if name in selected}


def _object(text: str, key: str) -> int:
    decoder = json.JSONDecoder()
    cursor = text.index("{") + 1
    while cursor < len(text):
        cursor += len(text[cursor:]) - len(text[cursor:].lstrip())
        if text[cursor] == "}":
            break
        name, end = decoder.raw_decode(text, cursor)
        cursor = text.index(":", end) + 1
        cursor += len(text[cursor:]) - len(text[cursor:].lstrip())
        if name == key:
            return cursor
        _, cursor = decoder.raw_decode(text, cursor)
        cursor += len(text[cursor:]) - len(text[cursor:].lstrip())
        if text[cursor] == ",":
            cursor += 1
    message = f"missing package.json object: {key}"
    raise ValueError(message)


def _insert(text: str, start: int, added: Mapping[str, object]) -> str:
    if not added:
        return text
    body = json.dumps(added)[1:-1]
    comma = "," if text[start + 1 :].lstrip()[0] != "}" else ""
    return f"{text[: start + 1]}{body}{comma}{text[start + 1 :]}"


def planned(text: str, versions: Mapping[str, str]) -> str:
    data = json.loads(text)
    held = {name for group in floor_biome.DEPENDENCIES for name in toml_table(data, group)}
    missing = {name: version for name, version in versions.items() if name not in held}
    additions: dict[str, object] = {}
    if "devDependencies" in data:
        text = _insert(text, _object(text, "devDependencies"), missing)
    elif missing:
        additions["devDependencies"] = missing
    tools = pins()
    if "packageManager" not in data:
        additions["packageManager"] = f"pnpm@{tools['pnpm']}"
    if "node" not in toml_table(data, "engines"):
        node = {"node": f">={tools['node']}"}
        if "engines" in data:
            text = _insert(text, _object(text, "engines"), node)
        else:
            additions["engines"] = node
    return _insert(text, text.index("{"), additions)
