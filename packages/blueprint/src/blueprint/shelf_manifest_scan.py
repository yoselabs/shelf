"""Bounded filesystem and TOML provenance queries for shelf discovery."""

from __future__ import annotations

import os
import re
import stat
import tomllib
from contextlib import ExitStack
from fnmatch import fnmatchcase
from pathlib import Path
from typing import TYPE_CHECKING

from blueprint.model import SKIP_DIRS, as_list, toml_table
from blueprint.names import canonical_name
from blueprint.tools import uv as uv_tool

if TYPE_CHECKING:
    from collections.abc import Iterator

MAX_DEPTH = 32
MAX_MANIFEST_BYTES = 2 * 1024 * 1024
SHELF_SIGNAL_PATTERNS = (
    re.compile(r"(?:^|[/:'\"])shelf(?:\.git)?(?:[^\w.-]|$)", re.IGNORECASE),
    re.compile("yoselabs", re.IGNORECASE),
)
_TABLE_TOKENS = re.compile(
    r'"""(?:\\.|(?!""").)*"""'
    r"|'''(?:(?!''').)*'''"
    r'|"(?:\\.|[^"\\])*"'
    r"|'[^']*'"
    r"|#[^\r\n]*|[{}]",
    re.DOTALL,
)


def repository(value: object) -> str:
    """Normalize Git URL spellings to a host and repository path."""
    if not isinstance(value, str):
        return ""
    url = value.strip().lower().removeprefix("git+").split("#", 1)[0].split("?", 1)[0]
    if url.startswith("github:"):
        host, path = "github.com", url.removeprefix("github:")
    elif "://" in url:
        host, _, path = url.split("://", 1)[1].partition("/")
        host = host.rsplit("@", 1)[-1].split(":", 1)[0]
    else:
        host, _, path = url.partition(":")
        host = host.rsplit("@", 1)[-1]
    path = path.lstrip("/").split("@", 1)[0]
    path = re.split(r"/(?:tree|archive|blob)/", path, maxsplit=1)[0].rstrip("/").removesuffix(".git")
    return f"{host.removeprefix('www.')}/{path}"


def raw_shelf_signal(raw: bytes, known_names: set[str], *, repository: str) -> bool:
    """Conservatively identify shelf tokens even in malformed or non-UTF-8 TOML."""
    texts = [raw.decode("utf-8", errors="ignore").lower(), raw.decode("utf-16", errors="ignore").lower()]
    for text in texts:
        # The regex strips TOML quotes/brackets; retain dotted names as well as their key components.
        tokens = {
            canonical_name(candidate) for token in re.findall(r"[a-z0-9][a-z0-9._-]*", text) for candidate in (token, *token.split("."))
        }
        if repository in text or any(pattern.search(text) for pattern in SHELF_SIGNAL_PATTERNS):
            return True
        if tokens & known_names or any(token.startswith("any-") for token in tokens):
            return True
    return False


def source_signal(value: object) -> bool:
    """Identify shelf source values with the same path pattern used on raw bytes."""
    if isinstance(value, dict):
        return any(source_signal(item) for item in value.values())
    if isinstance(value, list):
        return any(source_signal(item) for item in value)
    return isinstance(value, str) and bool(SHELF_SIGNAL_PATTERNS[0].search(value) or repository(value).endswith("/shelf"))


def direct_signal(url: str) -> bool:
    """Identify direct shelf requirements using the raw scanner's signal patterns."""
    return source_signal(url) or any(pattern.search(url) for pattern in SHELF_SIGNAL_PATTERNS)


def scan_children(folder: Path) -> list[tuple[Path, bool]]:
    """Paths and directory flags from one non-following stat per relevant entry."""
    children = []
    with ExitStack() as stack:
        for entry in sorted(stack.enter_context(os.scandir(folder)), key=lambda entry: entry.name):
            if entry.name == "pyproject.toml":
                children.append((Path(entry.path), False))
            elif entry.name not in SKIP_DIRS and not entry.name.startswith("."):
                info = entry.stat(follow_symlinks=False)
                children.append((Path(entry.path), stat.S_ISDIR(info.st_mode)))
    return children


def manifest_paths(repo: Path) -> tuple[list[Path], list[tuple[Path, str]]]:
    """Find manifests with one diagnostic per potentially populated cutoff subtree."""
    paths: list[Path] = []
    errors: list[tuple[Path, str]] = []

    def unavailable(exc: OSError) -> None:
        path = Path(exc.filename) if exc.filename else repo
        errors.append((path, f"cannot enumerate manifests: {exc}"))

    pending = [(repo, 0)]
    while pending:
        here, depth = pending.pop()
        try:
            children = scan_children(here)
        except OSError as exc:
            unavailable(exc)
            continue
        truncated = False
        for path, directory in children:
            if path.name == "pyproject.toml":
                paths.append(path)
            elif directory and depth < MAX_DEPTH:
                pending.append((path, depth + 1))
            elif directory:
                try:
                    truncated |= any(is_dir or child.name == "pyproject.toml" for child, is_dir in scan_children(path))
                except OSError as exc:
                    unavailable(exc)
        if truncated:
            errors.append((here, f"manifest walk depth limit {MAX_DEPTH} reached; unscanned subtree: {here}"))
    return sorted(paths), errors


def lock_owner(repo: Path, folder: Path) -> str:
    """The nearest on-disk lock boundary, defaulting to the repository root."""
    for parent in (folder, *folder.parents):
        if (parent / uv_tool.LOCK).is_file() or parent == repo:
            return parent.relative_to(repo).as_posix()
    message = f"manifest is outside repository: {folder}"
    raise ValueError(message)


def _glob_directories(root: Path, pattern: str) -> set[Path]:
    parts = Path(pattern).parts
    if Path(pattern).is_absolute() or ".." in parts:
        message = f"workspace glob must stay inside its root: {pattern!r}"
        raise ValueError(message)
    found: set[Path] = set()
    pending = [(root, 0, 0)]
    visited: set[tuple[Path, int]] = set()
    while pending:
        folder, index, depth = pending.pop()
        if (folder, index) in visited:
            continue
        visited.add((folder, index))
        if index == len(parts):
            found.add(folder)
            continue
        part = parts[index]
        if part == "**":
            pending.append((folder, index + 1, depth))
        if depth < MAX_DEPTH:
            pending.extend(_glob_descendants(folder, parts, index, depth))
    return found


def _glob_descendants(folder: Path, parts: tuple[str, ...], index: int, depth: int) -> list[tuple[Path, int, int]]:
    part = parts[index]
    if part in SKIP_DIRS or part.startswith("."):
        return []
    # Literal prefixes are followed directly, never by scanning siblings or the repository root.
    if not any(char in part for char in "*?["):
        child = folder / part
        try:
            info = child.lstat()
        except FileNotFoundError:
            info = None
        children = [(child, info is not None and stat.S_ISDIR(info.st_mode))]
    else:
        children = scan_children(folder)
    return [
        (child, index if part == "**" else index + 1, depth + 1)
        for child, directory in children
        if directory and (part == "**" or fnmatchcase(child.name, part))
    ]


def workspace_members(root: Path, workspace: dict[str, object]) -> frozenset[Path]:
    """Expand root-relative directory globs, with exclusions winning and recursion bounded."""
    matches: dict[str, set[Path]] = {"members": set(), "exclude": set()}
    for key, paths in matches.items():
        patterns = workspace.get(key, [])
        if not isinstance(patterns, list):
            message = f"workspace {key} must be an array of string patterns: {patterns!r}"
            raise TypeError(message)
        for pattern in patterns:
            if not isinstance(pattern, str):
                message = f"workspace {key} patterns must be strings: {pattern!r}"
                raise TypeError(message)
            paths.update(_glob_directories(root, pattern))
    return frozenset(matches["members"] - matches["exclude"])


def _inline_tables(text: str) -> Iterator[tuple[int, int]]:
    starts: list[int] = []
    for token in _TABLE_TOKENS.finditer(text):
        if token.group() == "{":
            starts.append(token.start())
        elif token.group() == "}":
            yield starts.pop(), token.end()


def source_literal(text: str, key: str, value: dict[str, object]) -> str:
    """The inline table belonging to this exact source key, preserving its spelling."""
    for start, end in _inline_tables(text):
        # Replacing a candidate with a scalar proves its own path, even for dotted/inline parents.
        replaced = tomllib.loads(text[:start] + '"shelf-source-provenance"' + text[end:])
        if toml_table(replaced, "tool", "uv", "sources").get(key) == "shelf-source-provenance":
            return text[start:end]
    return str(value)


def requirement_values(data: dict[str, object]) -> list[tuple[str, str]]:
    """Dependency requirement strings and their selectors in a parsed manifest."""
    project = toml_table(data, "project")
    uv = toml_table(data, "tool", "uv")
    arrays = [
        ("project.dependencies", project.get("dependencies")),
        ("build-system.requires", toml_table(data, "build-system").get("requires")),
    ]
    arrays.extend(
        (f"tool.uv.{key}", uv.get(key))
        for key in ("override-dependencies", "dev-dependencies", "constraint-dependencies", "build-constraint-dependencies")
    )
    for table, groups in (
        ("project.optional-dependencies", toml_table(project, "optional-dependencies")),
        ("dependency-groups", toml_table(data, "dependency-groups")),
        ("tool.uv.extra-build-dependencies", toml_table(uv, "extra-build-dependencies")),
    ):
        arrays.extend((f"{table}.{name}", value) for name, value in sorted(groups.items()))
    requirements: list[tuple[str, str]] = []
    for selector, items in arrays:
        for index, value in enumerate(as_list(items)):
            field = f"{selector}[{index}]"
            requirement = value.get("requirement") if isinstance(value, dict) else value
            if isinstance(value, dict):
                field += ".requirement"
            if isinstance(requirement, str):
                requirements.append((field, requirement))
    return requirements
