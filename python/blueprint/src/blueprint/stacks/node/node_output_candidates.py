from __future__ import annotations

import json
import posixpath
import re
import shlex
from dataclasses import dataclass
from typing import TYPE_CHECKING, assert_never

from blueprint import config, sample_data
from blueprint.config_at import files_under
from blueprint.stacks.node.part_scope import configured_parts
from blueprint.stacks.node.tools import node_commands

if TYPE_CHECKING:
    from pathlib import Path

_TOKEN = re.compile(r"""//[^\n]*|/\*.*?\*/|"(?:\\.|[^"\\])*"|'(?:\\.|[^'\\])*'|[\w$]+|[^\s]""", re.DOTALL)
_CONFIG = re.compile(node_commands.BUILD_CONFIG)
_VITE_ARGUMENTS = 8
_DIFF_ARGUMENTS = 4


@dataclass(frozen=True)
class Candidate:
    producer: str
    output: str
    evidence: str


@dataclass(frozen=True)
class InvalidCommand:
    reason: str


def _literal_output(text: str) -> str | None:
    tokens = [t for t in _TOKEN.findall(text) if not t.startswith(("//", "/*"))]
    tokens = _exported(tokens)
    starts = _build_starts(tokens)
    if len(starts) != 1:
        return None
    depth = 1
    outputs: list[str] = []
    for i in range(starts[0], len(tokens) - 3):
        word = tokens[i]
        if word == "}" and depth == 1:
            break
        if depth == 1 and tokens[i : i + 2] == ["outDir", ":"]:
            value = tokens[i + 2]
            if not re.fullmatch(r"""["'][\w./-]+["']""", value) or tokens[i + 3] not in {",", "}"}:
                return None
            outputs.append(value[1:-1])
        if depth == 1 and tokens[i : i + 3] == [".", ".", "."]:
            return None
        depth += int(word in {"{", "[", "("}) - int(word in {"}", "]", ")"})
    return outputs[0] if len(outputs) == 1 else None


def _exported(tokens: list[str]) -> list[str]:
    exports = [i + 2 for i in range(len(tokens) - 2) if tokens[i : i + 2] == ["export", "default"]]
    if len(exports) != 1:
        return []
    body = tokens[exports[0] :]
    if body[:2] == ["defineConfig", "("]:
        body = body[2:]
    if body[:1] != ["{"]:
        return []
    return body


def _build_starts(tokens: list[str]) -> list[int]:
    starts: list[int] = []
    depth = 0
    for i in range(len(tokens) - 3):
        token = tokens[i]
        if tokens[i : i + 3] == [".", ".", "."]:
            return []
        if depth == 1 and tokens[i + 1] == ":" and token.strip("\"'") == "root" and tokens[i + 2] not in {'"."', "'.'"}:
            return []
        if depth == 1 and tokens[i : i + 2] == ["build", ":"] and tokens[i + 2] != "{":
            return []
        if depth == 1 and tokens[i : i + 3] == ["build", ":", "{"]:
            starts.append(i + 3)
        depth += int(token in {"{", "[", "("}) - int(token in {"}", "]", ")"})
        if depth == 0:
            break
    return starts


def _gate_candidate(command: str, packages: dict[str, str]) -> Candidate | InvalidCommand | None:
    try:
        words = shlex.split(command)
    except ValueError as error:
        return InvalidCommand(str(error))
    if words.count("&&") != 1:
        return None
    split = words.index("&&")
    return _compared_bundle(words[:split], words[split + 1 :], packages, command)


def _compared_bundle(build: list[str], diff: list[str], packages: dict[str, str], command: str) -> Candidate | None:
    if not _vite_command(build):
        return None
    if len(diff) != _DIFF_ARGUMENTS or diff[0] != "diff" or diff[1] not in {"-r", "-rq", "-qr", "--recursive"}:
        return None
    producer = packages.get(build[2])
    if producer is None:
        return None
    temporary = posixpath.normpath(posixpath.join(producer, build[7]))
    sides = [posixpath.normpath(p) for p in diff[2:]]
    if sides.count(temporary) != 1:
        return None
    return Candidate(producer, sides[1 - sides.index(temporary)], f"gate rebuild and diff: {command}")


def _vite_command(words: list[str]) -> bool:
    return (
        len(words) >= _VITE_ARGUMENTS
        and words[:2] == list(node_commands.FILTER)
        and words[3:7] == list(node_commands.BUNDLE)
        and all(w in {"--emptyOutDir", "--logLevel", "error"} for w in words[8:])
    )


def discover(repo: Path) -> tuple[Candidate, ...]:
    files = files_under(repo, ".", (".ts", ".js", ".mts", ".mjs", ".cts", ".cjs", node_commands.PROJECT))
    found: list[Candidate] = []
    packages: dict[str, set[str]] = {}
    members = {part.folder for part in configured_parts(repo)}
    for name in files:
        path = repo / name
        if path.resolve() != repo.resolve() / name or sample_data.position(name, (".",)) is not None:
            continue
        producer = posixpath.dirname(name) or "."
        if path.name == node_commands.PROJECT and producer in members:
            package = json.loads(path.read_text(encoding="utf-8"))
            if isinstance(package.get("name"), str):
                packages.setdefault(package["name"], set()).add(producer)
        elif _CONFIG.fullmatch(path.name) and (output := _literal_output(path.read_text(encoding="utf-8"))):
            found.append(Candidate(producer, posixpath.normpath(posixpath.join(producer, output)), f"Vite config {name}: build.outDir"))
    unique = {name: next(iter(folders)) for name, folders in packages.items() if len(folders) == 1}
    for step in config.tool(repo)[0].gate.declared:
        for command in step.run:
            outcome = _gate_candidate(command, unique)
            match outcome:
                case Candidate() as candidate:
                    found.append(candidate)
                case InvalidCommand() | None:
                    continue
                case _:
                    assert_never(outcome)
    return tuple(found)
