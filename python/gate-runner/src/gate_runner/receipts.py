from __future__ import annotations

import fcntl
import json
import os
import platform
import re
import shlex
import sys
from contextlib import contextmanager
from importlib.metadata import distributions
from pathlib import Path
from typing import TYPE_CHECKING

from atomic_io import atomic_write_json
from content_digest import digest

from gate_runner.suite_results import json_object, test_ids

if TYPE_CHECKING:
    from collections.abc import Callable, Generator, Mapping, Sequence

VERSION = 1
KEY_LENGTH = 32
TOOLCHAIN_FILES = (
    "mise.toml",
    "mise.lock",
    ".mise.toml",
    ".mise.lock",
    ".config/mise.toml",
    ".config/mise.lock",
    ".tool-versions",
    ".python-version",
)
RESULT_SETTINGS = frozenset(
    {
        "LANG",
        "LC_ALL",
        "LC_CTYPE",
        "TZ",
    }
)


_WORKERS = re.compile(r"(-n|--numprocesses=)(\d+|auto|logical)")


def key(**parts: object) -> str:
    return digest(parts, length=KEY_LENGTH)


def _without_worker_count(options: list[str]) -> list[str]:
    words = iter(options)
    kept: list[str] = []
    for word in words:
        if word in {"-n", "--numprocesses"}:
            next(words, None)
        elif not _WORKERS.fullmatch(word):
            kept.append(word)
    return kept


def execution_key(repo: Path, env: Mapping[str, str]) -> str:
    display = {"-q", "-qq", "--quiet", "-v", "-vv", "--verbose", "-s", "--disable-warnings", "--no-header", "--no-summary"}
    settings = {
        name: value for name, value in env.items() if name.startswith(("PYTHON", "PYTEST_", "COVERAGE_")) or name in RESULT_SETTINGS
    }
    for name in (
        "PYTEST_ADDOPTS",
        "PYTEST_CURRENT_TEST",
        "PYTEST_DEBUG_TEMPROOT",
        "PYTEST_XDIST_AUTO_NUM_WORKERS",
        "COVERAGE_FILE",
        "PYTHONDONTWRITEBYTECODE",
        "PYTHONUNBUFFERED",
        "PYTHONPYCACHEPREFIX",
    ):
        settings.pop(name, None)
    if settings.get("LC_ALL"):
        settings.pop("LANG", None)
        settings.pop("LC_CTYPE", None)
    if log := env.get("GATE_OPENS_LOG"):
        paths = [part for part in settings.get("PYTHONPATH", "").split(os.pathsep) if part != str(Path(log).parent)]
        if any(paths):
            settings["PYTHONPATH"] = os.pathsep.join(paths)
        else:
            settings.pop("PYTHONPATH", None)
    options = _without_worker_count(shlex.split(env.get("PYTEST_ADDOPTS", "")))
    if any(word not in display for word in options):
        settings["PYTEST_ADDOPTS"] = shlex.join(options)
    roots = [repo.resolve()]
    boundary = next((parent for parent in roots[0].parents if (parent / ".git").exists()), None)
    if boundary is not None and not (roots[0] / ".git").exists():
        roots.extend(parent for parent in roots[0].parents if parent == boundary or boundary in parent.parents)
    pins = {
        f"{depth}:{name}": (root / name).read_text()
        for depth, root in enumerate(roots)
        for name in TOOLCHAIN_FILES
        if (root / name).is_file()
    }
    tools = [dist.metadata for dist in distributions()]
    return key(
        interpreter=[sys.version, sys.implementation.name, sys.implementation.cache_tag, platform.system(), platform.machine()],
        tools=sorted((metadata["Name"], metadata["Version"]) for metadata in tools),
        environment=settings,
        pins=pins,
    )


class Receipts:
    def __init__(self, path: Path, *, keep: int = 50, run: str = "") -> None:
        self._path = path
        self._keep = keep
        self._run = run

    def source(self, name: str, key: str) -> str:
        value = json_object(json_object(self._read().get("sources")).get(name)).get(key)
        return value if isinstance(value, str) else "unknown run"

    def report_reused(self, plan: Sequence[tuple[str, str]], todo: Sequence[tuple[str, str]], tell: Callable[[str], None]) -> None:
        for path, key in plan:
            if (path, key) not in todo:
                tell(f"reused {path} from run {self.source(path, key)}")

    def has(self, name: str, key: str) -> bool:
        return key in self._recorded_passes().get(name, [])

    def remembers(self, name: str) -> bool:
        return bool(self._recorded_passes().get(name))

    def discard(self, key: str) -> None:
        self._path.parent.mkdir(parents=True, exist_ok=True)
        with self._locked():
            recorded = self._recorded_passes()
            receipts = {name: [found for found in keys if found != key] for name, keys in recorded.items()}
            if receipts != recorded:
                self._write(receipts, self._failures())

    def record(self, name: str, key: str) -> tuple[str, ...]:
        self._path.parent.mkdir(parents=True, exist_ok=True)
        with self._locked():
            receipts = self._recorded_passes()
            receipts[name] = [key, *(k for k in receipts.get(name, []) if k != key)][: self._keep]
            failures = self._failures()
            self._write(receipts, failures, source=(name, key))
            return tuple(failures.get(name, {}).get(key, []))

    def record_failure(self, name: str, key: str, ids: list[str]) -> None:
        self._path.parent.mkdir(parents=True, exist_ok=True)
        with self._locked():
            failures = self._failures()
            previous = failures.get(name, {})
            recent = {key: sorted(set(ids) | set(previous.get(key, [])))}
            recent.update((k, v) for k, v in previous.items() if k != key)
            failures[name] = dict(list(recent.items())[: self._keep])
            receipts = self._recorded_passes()
            if name in receipts:
                receipts[name] = [k for k in receipts[name] if k != key]
            self._write(receipts, failures)

    def _write(
        self, receipts: dict[str, list[str]], failures: dict[str, dict[str, list[str]]], *, source: tuple[str, str] | None = None
    ) -> None:
        data: dict[str, object] = {"version": VERSION, "receipts": receipts}
        sources = {
            name: {k: run for k, run in json_object(rows).items() if k in receipts.get(name, []) and isinstance(run, str)}
            for name, rows in json_object(self._read().get("sources")).items()
        }
        if source is not None and self._run:
            name, found = source
            sources.setdefault(name, {})[found] = self._run
        if sources:
            data["sources"] = sources
        if failures:
            data["failures"] = failures
        atomic_write_json(self._path, data, indent=1)

    def _failures(self) -> dict[str, dict[str, list[str]]]:
        return {
            name: {key: test_ids(ids) for key, ids in json_object(keys).items()}
            for name, keys in json_object(self._read().get("failures")).items()
        }

    @contextmanager
    def _locked(self) -> Generator[None]:
        with self._path.with_name(self._path.name + ".lock").open("a") as lock:
            fcntl.flock(lock, fcntl.LOCK_EX)
            yield

    def _read(self) -> dict[str, object]:
        try:
            data = json.loads(self._path.read_text(encoding="utf-8"))
        except (OSError, ValueError):
            return {}
        return json_object(data)

    def _recorded_passes(self) -> dict[str, list[str]]:
        return {name: test_ids(keys) for name, keys in json_object(self._read().get("receipts")).items()}
