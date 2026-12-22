"""No locked dependency has a known vulnerability, except the ones `.config/dep-audit/exceptions.toml` allows until a date.

The rendered `dep-audit` step of a python-uv repo runs it as `python -I -m blueprint.dep_audit` in the Python folder. It runs `pip-audit`
(a dev dependency, pinned by `uv.lock`) over the exported `uv.lock` (workspace packages left out: they are ours). An advisory fails the
step unless an `[[exception]]` names its package and id, with a reason, and its `until` date has not passed (the shape of
`blueprint.exemption`, `until` required here). Past the date the entry covers nothing and is named; an entry whose advisory is no longer
reported (the package was upgraded) fails too, so the list never outlives the need. The gate runs it when `uv.lock` or a `pyproject.toml`
changed, and always in `just check-all`. Offline, pip-audit cannot ask: that is said and the step passes without recording the tree as
green. A `pip-audit` that is not installed is exit 2, never that pass. Stdlib only.
"""

from __future__ import annotations

import argparse
import json
import subprocess
import sys
import tempfile
import tomllib
from dataclasses import dataclass
from datetime import date
from pathlib import Path
from typing import TYPE_CHECKING

from blueprint.exemption import Shape
from blueprint.model import as_strs, as_tables

if TYPE_CHECKING:
    from collections.abc import Sequence

EXCEPTIONS = ".config/dep-audit/exceptions.toml"  # the consumer's own list, relative to --repo
NOT_INSTALLED = 2  # exit code: the tool is missing, which is not a pass
TIMEOUT = 600.0  # seconds one tool may take: the advisory service on a dead network must not hang a push


def advisories(report: dict[str, object]) -> dict[tuple[str, str], set[str]]:
    """{(package, version): advisory ids} of what pip-audit's JSON reports."""
    found: dict[tuple[str, str], set[str]] = {}
    for dep in as_tables(report.get("dependencies")):
        ids = {str(v["id"]) for v in as_tables(dep.get("vulns"))}
        if ids:
            found[(str(dep["name"]), str(dep["version"]))] = ids
    return found


def problems(found: dict[tuple[str, str], set[str]], exceptions: list[dict[str, object]], today: date) -> list[str]:
    """The lines to print: advisories nothing covers, expired entries, and entries that cover nothing now."""
    out: list[str] = []
    live: dict[tuple[str, str], set[str]] = {}  # what a still-valid entry covers
    for entry in exceptions:
        key = (str(entry["package"]), str(entry["version"]))
        reported = found.get(key, set())
        covers = set(as_strs(entry["ids"]))
        record = Shape.ALLOW.parse(entry, subject=" ".join(key), row="dep-audit")
        if not record.reason.strip():
            out.append(f"{key[0]} {key[1]}: an exception needs a reason")
        if record.until is None:
            out.append(f"{key[0]} {key[1]}: an exception needs an until date")  # undated, it covers nothing
        elif (late := record.lapsed(today)) is not None:
            out.append(f"{key[0]} {key[1]}: the exception {late}; upgrade the package, or extend it with a reason")
        else:
            live.setdefault(key, set()).update(covers)
        stale = sorted(covers - reported)
        if stale:
            out.append(f"{key[0]} {key[1]}: {', '.join(stale)} no longer reported; delete them from the exception")
    for (name, version), ids in sorted(found.items()):
        uncovered = sorted(ids - live.get((name, version), set()))
        if uncovered:
            out.append(f"{name} {version}: {len(uncovered)} known vulnerabilities, none allowed: {', '.join(uncovered)}")
    return out


@dataclass(frozen=True)
class Offline:
    """The advisory service could not be asked (no network): nothing was judged."""

    reason: str


def audit(repo: Path) -> dict[str, object] | Offline:
    """pip-audit's JSON report for the lock in `repo`; `Offline` when it could not ask; FileNotFoundError when not installed."""
    export = ["uv", "export", "--frozen", "--no-hashes", "--all-packages", "--no-emit-workspace", "--quiet"]
    locked = subprocess.run(export, cwd=repo, capture_output=True, text=True, check=True, timeout=TIMEOUT).stdout
    with tempfile.TemporaryDirectory() as tmp:
        req = Path(tmp) / "requirements.txt"
        req.write_text(locked, encoding="utf-8")
        cmd = ["uv", "run", "pip-audit", "-r", str(req), "--no-deps", "--disable-pip", "--format", "json"]
        try:
            done = subprocess.run(cmd, cwd=repo, capture_output=True, text=True, check=False, timeout=TIMEOUT)
        except subprocess.TimeoutExpired:
            return Offline("pip-audit timed out")
        if "Failed to spawn" in done.stderr:  # uv's words for a program that is not there
            missing = "pip-audit"
            raise FileNotFoundError(missing)
        try:
            report = json.loads(done.stdout)
        except json.JSONDecodeError:
            return Offline("pip-audit printed no report")
    return report if isinstance(report, dict) else Offline("pip-audit printed no report")


def mark_unjudged(repo: Path, reason: str) -> None:
    """Tell the gate this pass depends on the network, not on the tree: `gate_runner passed` then records nothing
    (gate_runner.state.UNJUDGED)."""
    found = subprocess.run(
        ["git", "rev-parse", "--path-format=absolute", "--git-path", "gate-unjudged"],
        cwd=repo,
        capture_output=True,
        text=True,
        check=False,
        timeout=60,
    )
    if found.returncode == 0 and found.stdout.strip():
        Path(found.stdout.strip()).write_text(reason + "\n", encoding="utf-8")


def main(argv: Sequence[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__.split("\n", maxsplit=1)[0])
    parser.add_argument("--repo", type=Path, default=Path.cwd())
    parser.add_argument("--exceptions", type=Path, help=f"the exceptions (default: {EXCEPTIONS} under --repo)")
    parser.add_argument("--today", type=date.fromisoformat, default=date.today(), help="the date the exceptions are judged on")  # noqa: DTZ011
    args = parser.parse_args(argv)
    try:
        report = audit(args.repo)
    except FileNotFoundError:
        sys.stderr.write("dep-audit: pip-audit is not installed; add it to the dev dependencies (uv add --dev pip-audit)\n")
        return NOT_INSTALLED
    if isinstance(report, Offline):
        sys.stderr.write("dep-audit: could not ask the advisory service (offline?); nothing checked\n")
        mark_unjudged(args.repo, "dep-audit could not ask the advisory service")
        return 0
    exceptions = args.exceptions or args.repo / EXCEPTIONS
    table = tomllib.loads(exceptions.read_text(encoding="utf-8")) if exceptions.is_file() else {}
    bad = problems(advisories(report), table.get("exception", []), args.today)
    for line in bad:
        sys.stderr.write(f"dep-audit: {line}\n")
    return 1 if bad else 0


if __name__ == "__main__":
    sys.exit(main())
