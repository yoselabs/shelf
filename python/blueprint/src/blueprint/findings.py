from __future__ import annotations

import json
import re
import sys
from collections import Counter
from dataclasses import dataclass, replace
from typing import TYPE_CHECKING

import stream_proc

from blueprint import approvals, code_files, comment_sources, escape_ledger, escape_scan, floor, toolchain
from blueprint.stacks.node import node_coverage
from blueprint.stacks.node.tools import floor_biome, floor_tsc
from blueprint.tools import floor_pyrefly, floor_ruff
from blueprint.tools import ruff as ruff_tool

if TYPE_CHECKING:
    import subprocess
    from collections.abc import Callable, Iterable, Mapping, Sequence
    from datetime import date
    from pathlib import Path

    from blueprint.escape_scan import Key

RECORD = ".config/rule-floor.json"
SEED_PREFIX = "seed:"
LOCK_COMMAND = "blueprint gate baseline --lock"
RUFF, PYREFLY = floor_ruff.NAME, floor_pyrefly.NAME
TOOLS = (RUFF, PYREFLY, floor_biome.NAME, floor_tsc.NAME, "comments")
_WARNING = re.compile(
    r"^\s*(?:warning:|WARN\b|Could not parse dependency name from url\b).*$",
    re.MULTILINE | re.IGNORECASE,
)
_TIMEOUT = 3600.0
_SHOWN = 40
_NEVER_FROZEN = frozenset({"invalid-syntax", "E902", "E999", "parse-error", *floor_biome.NEVER_FROZEN, *floor_tsc.NEVER_FROZEN})


def _never_frozen_rule(rule: str) -> bool:
    name = rule.partition(":")[2]
    return name in _NEVER_FROZEN or name.startswith(floor_biome.FIXABLE)


@dataclass(frozen=True)
class Found:
    tool: str
    lines: Mapping[Key, tuple[str, ...]]
    warnings: tuple[str, ...] = ()
    failed: str = ""
    judged_files: frozenset[str] = frozenset()

    def judging(self, files: Iterable[str]) -> Found:
        if self.failed or self.warnings or any(rule.endswith(":config") for rule, _ in self.lines):
            return replace(self, judged_files=frozenset())
        unjudged = {path for (rule, path) in self.lines if rule.partition(":")[2] in _NEVER_FROZEN - {"format"}}
        return replace(self, judged_files=frozenset(files) - unjudged)


def _repo_path(repo: Path, folder: Path, name: str) -> str:
    path = (folder / name).resolve()
    return path.relative_to(repo.resolve()).as_posix() if path.is_relative_to(repo.resolve()) else path.as_posix()


def run_tool(folder: Path, argv: list[str]) -> subprocess.CompletedProcess[str]:
    return stream_proc.completed_text(
        argv, cwd=folder, capture_output=True, errors="replace", check=False, timeout=_TIMEOUT
    )  # lossy-ok: display


def warnings_in(done: subprocess.CompletedProcess[str]) -> tuple[str, ...]:
    return tuple(m.group(0).strip() for output in (done.stdout, done.stderr) for m in _WARNING.finditer(output))


def refuse_warnings(tool: str, warnings: tuple[str, ...]) -> int:
    for line in warnings:
        sys.stderr.write(f"{tool}: a warning fails the run: {line}\n")
    return 1 if warnings else 0


def read_report(
    tool: str, repo: Path, folder: Path, done: subprocess.CompletedProcess[str], items: Callable[[str], list[tuple[str, str, int, str]]]
) -> Found:
    warnings = warnings_in(done)
    try:
        entries = items(done.stdout)
    except (ValueError, KeyError, TypeError):
        return Found(tool, {}, warnings, failed=(done.stderr or done.stdout).strip() or f"exit {done.returncode}")
    if tool == RUFF and any(rule.startswith("D") for rule, _, _, _ in entries):
        read = comment_sources.consumption(repo)
        entries = [
            entry for entry in entries if not entry[0].startswith("D") or not read.protects(_repo_path(repo, folder, entry[1]), entry[2])
        ]
    paths = [_repo_path(repo, folder, name) for _, name, _, _ in entries]
    authored = set(code_files.authored(paths, repo)) if tool in {RUFF, PYREFLY, floor_tsc.NAME} else set(paths)
    lines: dict[Key, list[str]] = {}
    for (rule, _, line, message), path in zip(entries, paths, strict=True):
        if path not in authored:
            continue
        lines.setdefault((f"{tool}:{rule}", path), []).append(f"{path}:{line}: {rule} {message}")
    return Found(tool, {k: tuple(v) for k, v in lines.items()}, warnings)


def ruff_rows(out: str) -> list[tuple[str, str, int, str]]:
    return [(d["code"] or d["name"], d["filename"], d["location"]["row"], d["message"]) for d in json.loads(out)]


def merged(tool: str, reports: list[Found]) -> Found:
    return Found(
        tool,
        {key: lines for report in reports for key, lines in report.lines.items()},
        tuple(warning for report in reports for warning in report.warnings),
        "\n".join(report.failed for report in reports if report.failed),
        frozenset(path for report in reports if not report.failed and not report.warnings for path in report.judged_files),
    )


def ruff(
    repo: Path,
    folder: Path,
    targets: list[str],
    *,
    rules: tuple[str, ...] = (),
    execute: Callable[[Path, list[str]], subprocess.CompletedProcess[str]] = run_tool,
) -> Found:
    targets = code_files.authored(targets, folder)
    if not targets:
        return Found(RUFF, {})
    groups = [targets] if rules else ruff_tool.groups(repo, folder, targets)
    argv = [*toolchain.for_stack(floor_ruff.STACK).argv(RUFF, folder), "check", "--no-fix", "--no-force-exclude", "--output-format", "json"]
    if rules:
        argv += ["--select", ",".join(rules), "--config", "lint.extend-select=[]"]
    return merged(
        RUFF,
        [read_report(RUFF, repo, folder, execute(folder, [*argv, *group]), ruff_rows) for group in groups],
    )


def pyrefly(repo: Path, folder: Path, targets: list[str], *, search_paths: Sequence[str] = ()) -> Found:
    targets = code_files.authored(targets, folder)
    if not targets:
        return Found(PYREFLY, {})
    argv = [
        *toolchain.for_stack(floor_ruff.STACK).argv(PYREFLY, folder),
        "check",
        "--config",
        floor_pyrefly.MANIFEST,
        "--output-format",
        "json",
    ]
    return read_report(
        PYREFLY,
        repo,
        folder,
        run_tool(folder, [*argv, *search_paths, *targets]),
        lambda out: [(d["name"], d["path"], d["line"], d["concise_description"]) for d in json.loads(out)["errors"]],
    )


def _floor_grew(repo: Path, base: str, held: Mapping[Key, int]) -> Callable[[Key], bool]:
    changed = any(escape_scan.file_at(repo, base, name) != text_of(repo, name) for name in floor.rendered())
    known = {rule for rule, _ in held}
    current = escape_ledger.recorded_counts(RECORD, text_of(repo, RECORD))
    adopted = seeded(current) - seeded(held)
    newly_checked = node_coverage.adopting(repo, base)
    return lambda key: (changed and key[0] not in known) or key[0] in adopted or (key not in held and newly_checked(key))


def seeded(record: Mapping[Key, int]) -> frozenset[str]:
    return frozenset(rule.removeprefix(SEED_PREFIX) for rule, path in record if rule.startswith(SEED_PREFIX) and path == RECORD)


def text_of(repo: Path, rel: str) -> str | None:
    path = repo / rel
    return path.read_text(encoding="utf-8") if path.is_file() else None


def ledger(counts: Counter[Key]) -> escape_ledger.Ledger:
    return escape_ledger.Ledger(
        RECORD,
        LOCK_COMMAND,
        lambda _repo, _files: counts,
        None,
        lambda rule: rule.startswith(tuple(f"{tool}:" for tool in TOOLS)),
        _floor_grew,
    )


def counts(found: Found) -> Counter[Key]:
    return Counter({key: len(lines) for key, lines in found.lines.items() if not _never_frozen_rule(key[0])})


def lower_samples(repo: Path, today: date) -> int:
    text = text_of(repo, RECORD)
    if text is None:
        return 0
    recorded = escape_ledger.recorded_counts(RECORD, text)
    authored = set(code_files.authored([path for _, path in recorded], repo))
    samples = frozenset(key for key in recorded if key[1] not in authored)
    if not samples:
        return 0
    kept = {key: count for key, count in recorded.items() if key not in samples}

    def exempt(_repo: Path, _keys: Iterable[Key]) -> frozenset[Key]:
        return samples

    held = replace(ledger(Counter(kept)), exempt=exempt)
    judged = escape_ledger.judge(repo, today, held)
    return escape_ledger.lower(repo, replace(judged, debt=kept), held)


def lower(repo: Path, found: Found, today: date, read: list[str]) -> bool:
    if found.failed or found.warnings:
        return False
    text = text_of(repo, RECORD)
    if text is None:
        return True
    recorded = escape_ledger.recorded_counts(RECORD, text)
    granted = approvals.granted(repo, today)
    measured = counts(found)
    covered = set(found.judging(read).judged_files)

    def scope(key: Key) -> bool:
        return key[0].startswith(f"{found.tool}:") and (key[1] in covered or not (repo / key[1]).is_file())

    capped = Counter(
        {
            key: min(count + granted.get(key, 0), measured[key]) if scope(key) else count + granted.get(key, 0)
            for key, count in recorded.items()
        }
    )
    held = ledger(capped)
    judged = escape_ledger.judge(repo, today, held)
    kept = {key: count for key, count in recorded.items() if not scope(key)}
    return escape_ledger.lock(repo, replace(judged, debt=kept | judged.debt), held)


def lower_changed(repo: Path, found: Found, today: date, read: list[str]) -> int:
    text = text_of(repo, RECORD)
    if text is None or found.failed or found.warnings or any(_never_frozen_rule(rule) for rule, _ in found.lines):
        return 0
    recorded = escape_ledger.recorded_counts(RECORD, text)
    history = escape_ledger.History(repo)
    new_of = {old: new for new, old in history.moved.items()}
    covered = set(read)

    def scope(key: Key) -> bool:
        return key[0].startswith(f"{found.tool}:") and (key[1] in covered or not (repo / key[1]).is_file())

    held = ledger(counts(found))
    judged = escape_ledger.judge(repo, today, held, escape_ledger.View(scope=scope, history=history))
    kept = {(rule, path): count for (rule, path), count in recorded.items() if not scope((rule, new_of.get(path, path)))}
    return escape_ledger.lower(repo, replace(judged, debt=kept | judged.debt), held)


def judge(repo: Path, found: Found, read: list[str] | None) -> int:
    warned = refuse_warnings(found.tool, found.warnings)
    if found.failed:
        sys.stderr.write(f"{found.tool}: {found.failed}\n")
        return 2
    covered = None if read is None else set(read)

    def scope(key: Key) -> bool:
        return key[0].startswith(f"{found.tool}:") and (covered is None or key[1] in covered or not (repo / key[1]).is_file())

    try:
        judged = escape_ledger.judge(repo, approvals.local_today(), ledger(counts(found)), escape_ledger.View(scope=scope))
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
    return 1 if over or judged.problems or warned else 0


def _over(repo: Path, found: Found) -> list[str]:
    record = escape_ledger.recorded_counts(RECORD, text_of(repo, RECORD))
    granted = approvals.granted(repo, approvals.local_today())
    base = escape_scan.base_of(repo)
    moved = escape_scan.renamed(repo, base) if base else {}
    out: list[str] = []
    for (rule, path), lines in sorted(found.lines.items()):
        allowed = record.get((rule, path), record.get((rule, moved.get(path, path)), 0)) + granted.get((rule, path), 0)
        if _never_frozen_rule(rule) or len(lines) > allowed:
            out += lines
    return out
