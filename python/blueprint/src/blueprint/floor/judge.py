from __future__ import annotations

import posixpath
import subprocess
import tomllib
from typing import TYPE_CHECKING

from blueprint import approvals, listing, sample_data, setting_record
from blueprint.exemption import DETECTION
from blueprint.model import as_list, toml_table
from blueprint.model_walk import listed_once
from blueprint.profile import load_state
from blueprint.projects import fixture_roots
from blueprint.tools import floor_biome, floor_python, floor_ruff, setting_ignores

if TYPE_CHECKING:
    from collections.abc import Callable, Iterator
    from datetime import date
    from pathlib import Path

    Allowed = Callable[[str, object], str | None]

Settings = dict[str, object]
_GLOB = ("*", "?", "[", "{", "!")
_TIMEOUT = 120


def one_file(repo: Path, folder: str, pattern: str) -> str | None:
    target = posixpath.normpath(posixpath.join(folder, pattern))
    return target if not any(mark in pattern for mark in _GLOB) and (repo / target).is_file() else None


def _flat(table: Settings, prefix: str = "") -> Iterator[tuple[str, object]]:
    for key, value in table.items():
        dotted = f"{prefix}{key}"
        if isinstance(value, dict) and not dotted.endswith("per-file-ignores") and prefix != f"{floor_ruff.BANNED_API}.":
            yield from _flat(value, f"{dotted}.")
        else:
            yield dotted, value


def _floor_file_listing(repo: Path) -> listing.FileListing:
    done = subprocess.run(
        ["git", *listing.LS_FILES], cwd=repo, capture_output=True, text=True, errors="surrogateescape", check=False, timeout=_TIMEOUT
    )
    if done.returncode != 0:
        message = f"git cannot list the files: {done.stderr.strip()}"
        raise ValueError(message)
    return listing.parse(done.stdout)


def paths(repo: Path) -> list[str]:
    found = listed_once(repo, lambda: _floor_file_listing(repo))
    if found is None:
        message = "git cannot list the files of this repository"
        raise ValueError(message)
    return sorted(set(found.visible))


def toml_file(repo: Path, rel: str) -> Settings | None:
    path = repo / rel
    if not path.is_file():
        return None
    return tomllib.loads(path.read_text(encoding="utf-8"))


class Judge:
    def __init__(self, repo: Path, today: date) -> None:
        self.repo = repo
        self.granted = approvals.granted(repo, today)
        self.found: list[str] = []
        self.seen: set[str] = set()
        self.chains: dict[str, bool] = {}
        self.held = setting_record.held(repo)
        self.unreached: list[tuple[str, str]] = []
        self.refused: list[tuple[str, str]] = []

    def frozen(self, key: str, value: str, file: str) -> bool:
        return (setting_ignores.rule(key, value), file) in self.held

    def refuse(self, file: str, key: str, why: str) -> None:
        if (f"floor:{key}", file) not in self.granted:
            self.refused.append((file, key))
            self.found.append(f'{file}: `{key}` {why}. Delete it, or the owner approves rule = "floor:{key}" for this file')

    def per_file_ignores(self, file: str, key: str, value: object) -> None:
        folder = posixpath.dirname(file)
        for pattern, codes in toml_table(value).items():
            target = one_file(self.repo, folder, pattern)
            for code in map(str, as_list(codes)):
                if not self.frozen(setting_ignores.RUFF_PER_FILE, f"{pattern}:{code}", file):
                    self.ignored(file, key, code, pattern, target)

    def ignored(self, file: str, key: str, code: str, pattern: str, target: str | None) -> None:
        if target is None or (f"ignore:{code}", target) not in self.granted:
            if key == "overrides":
                self.refused.append((file, f"{floor_biome.NAME}.overrides.linter.rules.{code.replace('/', '.')}"))
            self.found.append(
                f'{file}: `{key}` switches {code} off for "{pattern}". Fix the finding; only the owner can allow it, one rule in '
                f'one file: rule = "ignore:{code}", file = one path'
            )

    def settings(self, file: str, tool: str, settings: Settings, weakens: Allowed) -> None:
        if lowered := floor_python.weakness(self.repo, file, tool, settings):
            self.refuse(file, *lowered)
        for key, value in _flat(settings):
            if key.endswith("per-file-ignores") and tool == floor_ruff.NAME:
                self.per_file_ignores(file, f"{tool}.{key}", value)
            elif key.startswith("errors.") and self.frozen(setting_ignores.PYREFLY_ERRORS, f"{key[7:]}:{value}", file):
                continue
            elif why := weakens(key, value):
                self.refuse(file, f"{tool}.{key}", why)


def fixtures(repo: Path, today: date) -> tuple[str, ...]:
    roots = fixture_roots(repo)
    samples = {folder for rel in paths(repo) if (folder := sample_data.position(rel, roots)) is not None}
    recorded = (
        o.scope.rstrip("/")
        for o in load_state(repo, today).overrides
        if o.id == DETECTION and o.scope and o.decided_by == "owner" and o.confirmed_on and o.problem(today) is None
    )
    return (*sorted(samples), *recorded)


def under(path: str, folders: tuple[str, ...]) -> bool:
    return any(path == folder or path.startswith(f"{folder}/") for folder in folders)
