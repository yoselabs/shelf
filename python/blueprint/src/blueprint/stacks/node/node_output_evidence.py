from __future__ import annotations

import json
import posixpath
import re
import tomllib
from dataclasses import dataclass, replace
from pathlib import PurePosixPath
from typing import TYPE_CHECKING

from blueprint import config, toml_spans
from blueprint.config_at import git_lines
from blueprint.engine import ownership
from blueprint.profile import load_state
from blueprint.stacks.node import node_output_candidates
from blueprint.stacks.node.part_scope import configured_parts
from blueprint.stacks.node.tools import node_commands

if TYPE_CHECKING:
    from pathlib import Path

_HASHED = re.compile(r".+-[A-Za-z0-9_-]{8,}\.(?:js|css)$")
_COMPACT_LINE = 200
_ENTRY = re.compile(r"""<script\b(?=[^>]*\btype=["']module["'])[^>]*\bsrc=["']([^"']+)["']""", re.IGNORECASE)
_ASSETS = frozenset({".png", ".jpg", ".jpeg", ".gif", ".svg", ".ico", ".webp", ".avif", ".woff", ".woff2", ".ttf", ".eot", ".map", ".txt"})


@dataclass(frozen=True)
class Evidence:
    module: str
    producer: str
    output: str
    reason: str
    problem: str = ""


def _bundle_owner(repo: Path, producer: str) -> str | None:
    if holding := ownership.owner(producer, configured_parts(repo)):
        return holding.folder
    folder = PurePosixPath(producer)
    return next((p.as_posix() for p in (folder, *folder.parents) if (repo / p / node_commands.LOCKFILE).is_file()), None)


def _location_problem(repo: Path, output: str, producer: str) -> str:
    target = repo / output
    if output in {".", ".."} or output.startswith(("/", "../")) or target.resolve() != repo.resolve() / output:
        return "output escapes the repo or has symlinked ancestors"
    folders = {
        producer,
        *(part.folder for part in configured_parts(repo)),
        *(m.path for m in load_state(repo).modules if m.stack != "node"),
    }
    for folder in sorted(folders):
        if folder == output or folder.startswith(f"{output}/"):
            return f"overlaps module {folder}"
        for name in ("src", "test", "tests"):
            source = posixpath.normpath(posixpath.join(folder, name))
            if _overlap(output, source):
                return f"overlaps source directory {source}"
    return ""


def _overlap(one: str, other: str) -> bool:
    return PurePosixPath(one).is_relative_to(other) or PurePosixPath(other).is_relative_to(one)


def _file_problem(repo: Path, path: Path, tracked: set[str]) -> str:
    name = path.relative_to(repo).as_posix()
    if path.is_symlink():
        return f"output contains a symlink {name}"
    if name not in tracked:
        return f"contains untracked file {name}"
    if path.suffix in {".js", ".css"}:
        text = path.read_text(encoding="utf-8")
        if not _HASHED.fullmatch(path.name) or max(map(len, text.splitlines()), default=0) < _COMPACT_LINE:
            return f"contains handwritten or unproved code {name}"
    elif path.suffix == ".html":
        return _html_problem(path.read_text(encoding="utf-8"))
    elif path.suffix not in _ASSETS or path.stat().st_mode & 0o111:
        return f"contains source file {name}"
    return ""


def _html_problem(text: str) -> str:
    text = re.sub(r"<!--.*?-->", "", text, flags=re.DOTALL)
    if not _ENTRY.search(text):
        return "contains HTML without a bundled module entry"
    bodies = re.findall(r"<script\b[^>]*>(.*?)</script\s*>", text, flags=re.IGNORECASE | re.DOTALL)
    return "contains inline script sources" if any(body.strip() for body in bodies) else ""


def _bundle_problem(repo: Path, output: str) -> str:
    tracked = set(git_lines(repo, "ls-files", "-z", "--", output))
    if not tracked:
        return "no committed bundle"
    files = sorted((repo / output).rglob("*"))
    scripts: list[str] = []
    entries: set[str] = set()
    for path in files:
        if path.is_dir() and not path.is_symlink():
            continue
        if problem := _file_problem(repo, path, tracked):
            return problem
        if path.suffix == ".js":
            scripts.append(path.name)
        elif path.suffix == ".html":
            text = re.sub(r"<!--.*?-->", "", path.read_text(encoding="utf-8"), flags=re.DOTALL)
            entries.update(posixpath.basename(src) for src in _ENTRY.findall(text))
    if not entries.intersection(scripts):
        return "no HTML entry referencing hashed bundled JavaScript"
    return ""


def discover(repo: Path) -> tuple[Evidence, ...]:
    found: list[Evidence] = []
    for candidate in node_output_candidates.discover(repo):
        owner = _bundle_owner(repo, candidate.producer)
        if owner is None:
            continue
        problem = _location_problem(repo, candidate.output, candidate.producer) or _bundle_problem(repo, candidate.output)
        if problem == "no committed bundle":
            continue
        found.append(Evidence(owner, candidate.producer, candidate.output, candidate.evidence, problem))
    return tuple(_unambiguous(evidence, found) for evidence in found)


def _unambiguous(evidence: Evidence, found: list[Evidence]) -> Evidence:
    outputs = {e.output for e in found if e.module == evidence.module and not e.problem}
    if len(outputs) > 1:
        return replace(
            evidence,
            problem=f"{node_commands.LANGUAGE} module {evidence.module} has multiple candidate outputs; cannot declare one build folder",
        )
    return evidence


def proved(repo: Path) -> tuple[str, ...]:
    return tuple(sorted({e.output for e in discover(repo) if not e.problem}))


def pending(repo: Path) -> tuple[Evidence, ...]:
    held = {m.path: m.build for m in load_state(repo).modules if m.stack == node_commands.LANGUAGE}
    candidates = [e for e in discover(repo) if not e.problem and not held.get(e.module) and e.output not in held.values()]
    unique = {e.module: e for e in candidates if len({c.output for c in candidates if c.module == e.module}) == 1}
    return tuple(unique.values())


def plan(repo: Path) -> list[str]:
    declarations = [
        f'declare build = "{e.output}" on {node_commands.LANGUAGE} module {e.module}; '
        f"preserve committed hashed bundle linked from HTML ({e.reason})"
        for e in pending(repo)
    ]
    refused = [f"refuse build declaration {e.output}: {e.problem} ({e.reason})" for e in discover(repo) if e.problem]
    return [*declarations, *refused]


def _declare_output(text: str, evidence: Evidence) -> str:
    tokens = toml_spans.lex(text)
    headers = toml_spans.headers(tokens)
    for i, (at, table, array) in enumerate(headers):
        if table != ("module",) or not array:
            continue
        start = tokens[at].start
        end = tokens[headers[i + 1][0]].start if i + 1 < len(headers) else len(text)
        module = tomllib.loads(text[start:end])["module"][0]
        if module.get("path") == evidence.module and module.get("stack") == node_commands.LANGUAGE:
            line = text.index("\n", start) + 1
            return f"{text[:line]}build = {json.dumps(evidence.output)}\n{text[line:]}"
    return _inline_declaration(text, evidence)


def _inline_declaration(text: str, evidence: Evidence) -> str:
    for i, module in enumerate(tomllib.loads(text).get("module", [])):
        if module.get("path") == evidence.module and module.get("stack") == node_commands.LANGUAGE:
            _, end = toml_spans.Spans(text).ranges["module", i][0]
            return f"{text[: end - 1]}, build = {json.dumps(evidence.output)}{text[end - 1 :]}"
    spans = toml_spans.Spans(text)
    if ranges := spans.ranges.get(("module",)):
        start, end = ranges[0]
        entries = [token for token in spans.tokens if start < token.start < end - 1 and token.kind != "\n"]
        separator = " " if not entries or entries[-1].kind == "," else ", "
        entry = (
            f"{{ path = {json.dumps(evidence.module)}, stack = {json.dumps(node_commands.LANGUAGE)}, "
            f"build = {json.dumps(evidence.output)} }}"
        )
        return f"{text[: end - 1]}{separator}{entry}{text[end - 1 :]}"
    return (
        f"{text}\n[[module]]\npath = {json.dumps(evidence.module)}\n"
        f"stack = {json.dumps(node_commands.LANGUAGE)}\nbuild = {json.dumps(evidence.output)}\n"
    )


def write(repo: Path) -> list[str]:
    changes = pending(repo)
    if not changes:
        return []
    name = next(iter(config.state_files(repo)), config.STATE_FILE)
    path = repo / name
    text = path.read_text(encoding="utf-8") if path.is_file() else ""
    for evidence in changes:
        text = _declare_output(text, evidence)
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(text, encoding="utf-8")
    return [name]
