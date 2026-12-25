"""ruff's and pyrefly's findings under the floor, held per (rule, file) by `.config/rule-floor.json`, which only shrinks.

A repo that takes the floor records what it already had (`blueprint gate baseline --lock`); the gate's `lint` and `typecheck` steps
and the commit hook judge the files they read against that record. One more finding fails, a fixed one must be locked lower, and the
record never exceeds its copy at the base commit: the ledger of `escape_ledger`. A rule the floor gains later (the base files differ
from the base commit's, and the record there never held it) may be locked once. Anything a tool prints as a warning fails the step.
"""

from __future__ import annotations

import json
import re
import subprocess
import sys
from collections import Counter
from dataclasses import dataclass
from typing import TYPE_CHECKING

from blueprint import approvals, code_files, escape_ledger, escape_scan, floor, gate_py, toolchain

if TYPE_CHECKING:
    from collections.abc import Callable, Mapping
    from pathlib import Path

    from blueprint.escape_scan import Key

RECORD = ".config/rule-floor.json"
LOCK_COMMAND = "blueprint gate baseline --lock"
RUFF, PYREFLY = "ruff", "pyrefly"
# ruff prints `warning: ...`, pyrefly ` WARN ...`, on stderr.
_WARNING = re.compile(r"(?m)^\s*(?:warning:|WARN\b).*$")
_TIMEOUT = 3600.0
_SHOWN = 40
# `invalid-syntax` and an unreadable file are never frozen.
_NEVER_FROZEN = frozenset({"invalid-syntax", "E902", "E999", "parse-error"})


@dataclass(frozen=True)
class Found:
    """What one tool said about the files it read."""

    tool: str
    lines: Mapping[Key, tuple[str, ...]]  # (tool:rule, repo path) -> `path:line: rule message`
    warnings: tuple[str, ...] = ()
    failed: str = ""  # the tool could not run or could not be read


def _repo_path(repo: Path, folder: Path, name: str) -> str:
    path = (folder / name).resolve()
    return path.relative_to(repo.resolve()).as_posix() if path.is_relative_to(repo.resolve()) else path.as_posix()


def _run(folder: Path, argv: list[str]) -> subprocess.CompletedProcess[str]:
    return subprocess.run(argv, cwd=folder, capture_output=True, text=True, errors="replace", check=False, timeout=_TIMEOUT)


def _collect(tool: str, repo: Path, folder: Path, done: subprocess.CompletedProcess[str], items: Callable[[object], object]) -> Found:
    warnings = tuple(m.group(0).strip() for m in _WARNING.finditer(done.stderr))
    try:
        entries = items(json.loads(done.stdout))
    except (ValueError, KeyError, TypeError):
        return Found(tool, {}, warnings, failed=(done.stderr or done.stdout).strip() or f"exit {done.returncode}")
    lines: dict[Key, list[str]] = {}
    for rule, name, line, message in entries:
        path = _repo_path(repo, folder, name)
        lines.setdefault((f"{tool}:{rule}", path), []).append(f"{path}:{line}: {rule} {message}")
    return Found(tool, {k: tuple(v) for k, v in lines.items()}, warnings)


def ruff(repo: Path, folder: Path, targets: list[str]) -> Found:
    """`ruff check` over `targets` (paths from the Python folder `folder`)."""
    argv = [*toolchain.for_stack("python").argv("ruff", folder), "check", "--no-force-exclude", "--output-format", "json", *targets]
    return _collect(
        RUFF,
        repo,
        folder,
        _run(folder, argv),
        lambda data: [(d["code"] or d["name"], d["filename"], d["location"]["row"], d["message"]) for d in data],
    )


def pyrefly(repo: Path, folder: Path, args: list[str]) -> Found:
    """`pyrefly check` under the stack's own pyproject.toml; `args` are the search paths and the files."""
    argv = [*toolchain.for_stack("python").argv("pyrefly", folder), "check", "--config", "pyproject.toml", "--output-format", "json"]
    return _collect(
        PYREFLY,
        repo,
        folder,
        _run(folder, [*argv, *args]),
        lambda data: [(d["name"], d["path"], d["line"], d["concise_description"]) for d in data["errors"]],
    )


def _floor_grew(repo: Path, base: str, held: Mapping[Key, int]) -> Callable[[Key], bool]:
    changed = any(escape_scan.file_at(repo, base, name) != text_of(repo, name) for name in floor.rendered())
    known = {rule for rule, _ in held}
    return lambda key: changed and key[0] not in known


def text_of(repo: Path, rel: str) -> str | None:
    path = repo / rel
    return path.read_text(encoding="utf-8") if path.is_file() else None


def ledger(counts: Counter[Key]) -> escape_ledger.Ledger:
    """The ledger of the findings in `counts`. A base with no record is the repo taking the floor: what there is now is its start."""
    return escape_ledger.Ledger(
        RECORD,
        LOCK_COMMAND,
        lambda _repo, _files: counts,
        None,
        lambda rule: rule.startswith((f"{RUFF}:", f"{PYREFLY}:")),
        _floor_grew,
    )


def _counts(found: Found) -> Counter[Key]:
    return Counter({key: len(lines) for key, lines in found.lines.items() if key[0].partition(":")[2] not in _NEVER_FROZEN})


def judge(repo: Path, found: Found, read: list[str] | None) -> int:
    """The exit code of a step that read `read` (repo paths; None: every file) and got `found`; it prints what fails."""
    for line in found.warnings:
        sys.stderr.write(f"{found.tool}: a warning fails the run: {line}\n")
    if found.failed:
        sys.stderr.write(f"{found.tool}: {found.failed}\n")
        return 2
    covered = None if read is None else set(read)

    def scope(key: Key) -> bool:
        return key[0].startswith(f"{found.tool}:") and (covered is None or key[1] in covered or not (repo / key[1]).is_file())

    try:
        judged = escape_ledger.judge(repo, approvals.local_today(), ledger=ledger(_counts(found)), scope=scope)
    except ValueError as exc:
        sys.stderr.write(f"{found.tool}: {exc}\n")
        return 2
    over = _over(repo, found)
    for line in over[:_SHOWN]:
        sys.stdout.write(f"{line}\n")
    if len(over) > _SHOWN:
        sys.stdout.write(f"... and {len(over) - _SHOWN} more\n")
    if over:
        sys.stdout.write(f"{found.tool}: fix these; the frozen count of a rule in a file never rises ({RECORD})\n")
    for line in judged.grown:
        sys.stdout.write(f"{found.tool}: {line}\n")
    if judged.stale:
        sys.stdout.write(f"{found.tool}: {escape_ledger.summary(judged.stale)}. Run `{LOCK_COMMAND}` and commit {RECORD}\n")
    return 1 if over or judged.problems or found.warnings else 0


def _over(repo: Path, found: Found) -> list[str]:
    """The lines of every finding in a (rule, file) that holds more than the record and the owner's approvals allow."""
    record = escape_ledger.recorded_counts(RECORD, text_of(repo, RECORD))
    granted = approvals.granted(repo, approvals.local_today())
    base = escape_scan.base_of(repo)
    moved = escape_scan.renamed(repo, base) if base else {}
    out: list[str] = []
    for (rule, path), lines in sorted(found.lines.items()):
        allowed = record.get((rule, path), record.get((rule, moved.get(path, path)), 0)) + granted.get((rule, path), 0)
        if rule.partition(":")[2] in _NEVER_FROZEN or len(lines) > allowed:
            out += lines
    return out


def _everything(repo: Path, folder: Path) -> tuple[Found, Found] | None:
    from blueprint import gate_types  # noqa: PLC0415 -- gate_types judges through this module

    files = gate_py.code(folder, code_files.PYTHON)
    if files is None:
        return None
    if not files:
        return Found(RUFF, {}), Found(PYREFLY, {})
    return ruff(repo, folder, files), pyrefly(repo, folder, [*gate_types.search_paths(folder), *files])


def baseline(repo: Path, *, lock_it: bool) -> int:
    """`blueprint gate baseline`: judge every file; with `--lock`, write the record down to what there is now."""
    folder = gate_py.manifest(repo).parent
    found = _everything(repo, folder)
    if found is None:
        sys.stderr.write("baseline: git cannot list the files of this repository\n")
        return 2
    for one in found:
        for line in one.warnings:
            sys.stderr.write(f"{one.tool}: a warning fails the run: {line}\n")
        if one.failed:
            sys.stderr.write(f"{one.tool}: {one.failed}\n")
            return 2
    if not lock_it:
        return max(judge(repo, one, None) for one in found)
    counts = _counts(found[0]) + _counts(found[1])
    held = ledger(counts)
    judged = escape_ledger.judge(repo, approvals.local_today(), ledger=held)
    if not escape_ledger.lock(repo, judged, held):
        sys.stdout.write(f"baseline: refused, {RECORD} only shrinks\n")
        sys.stdout.write("".join(f"baseline: {line}\n" for line in (*judged.grown, *judged.added)[:_SHOWN]))
        return 1
    sys.stdout.write(f"baseline: {RECORD} holds {sum(judged.debt.values())} findings in {len(judged.debt)} (rule, file) pairs\n")
    return 1 if any(one.warnings for one in found) else 0
