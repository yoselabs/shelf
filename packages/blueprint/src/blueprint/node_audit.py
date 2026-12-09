"""No locked node dependency has a known vulnerability at or above a floor, except those `.config/dep-audit/node.toml` allows until a date.

The rendered `ui::dep-audit` step (flat `ui-dep-audit`) of a node folder runs it as `python -I -m blueprint.node_audit` in that folder: the
node twin of `blueprint.dep_audit`, same exception shape and same rules (`dep_audit.problems`). It runs `pnpm audit --json`, which reads
`pnpm-lock.yaml` and asks the registry's bulk advisory endpoint: no install is needed. An advisory of severity `level` or above fails the
step unless an `[[exception]]` names its package, version and GHSA id, with a reason, and its `until` date has not passed. Past the date
the entry covers nothing and is named; an entry whose advisory is no longer reported at the floor (upgraded, or below it) fails too, so the
list never outlives the need. `level` is a top-level key of the same file (`info`, `low`, `moderate`, `high`, `critical`; default
`moderate`: a front-end tool chain reports low and info noise nobody acts on). The gate runs the step when the lockfile, `package.json`,
`pnpm-workspace.yaml`, `.npmrc` or the exceptions changed, and always in `just check-all`. When the registry cannot be asked (offline, or
it answered with no report) that is said and the step passes without recording the tree as green, as python's does. A `pnpm` that is not
installed is exit 2, never that pass. Stdlib only.
"""

from __future__ import annotations

import argparse
import json
import subprocess
import sys
import tomllib
from datetime import date
from pathlib import Path
from typing import TYPE_CHECKING

from blueprint.dep_audit import NOT_INSTALLED, Offline, mark_unjudged, problems
from blueprint.model import as_tables

if TYPE_CHECKING:
    from collections.abc import Sequence

EXCEPTIONS = ".config/dep-audit/node.toml"  # the consumer's own list, relative to --repo; python's is exceptions.toml beside it
LEVELS = ("info", "low", "moderate", "high", "critical")
DEFAULT_LEVEL = "moderate"
TIMEOUT = 120.0  # seconds: one HTTP request to the registry; a dead network must not hang a push


def advisories(report: dict[str, object], level: str) -> dict[tuple[str, str], set[str]]:
    """{(package, version): GHSA ids} of what `pnpm audit --json` reports at `level` or above (an unknown severity is never skipped)."""
    floor = LEVELS.index(level)
    found: dict[tuple[str, str], set[str]] = {}
    raw = report.get("advisories")
    for advisory in as_tables(list(raw.values())) if isinstance(raw, dict) else []:
        severity = str(advisory.get("severity"))
        if severity in LEVELS and LEVELS.index(severity) < floor:
            continue
        ident = str(advisory.get("github_advisory_id") or advisory.get("id"))
        for finding in as_tables(advisory.get("findings")):
            found.setdefault((str(advisory["module_name"]), str(finding["version"])), set()).add(ident)
    return found


def audit(folder: Path) -> dict[str, object] | Offline:
    """pnpm's JSON report for the lockfile in `folder`; `Offline` when the registry was not asked; FileNotFoundError without pnpm."""
    try:
        done = subprocess.run(["pnpm", "audit", "--json"], cwd=folder, capture_output=True, text=True, check=False, timeout=TIMEOUT)
    except subprocess.TimeoutExpired:
        return Offline("pnpm audit timed out")
    try:
        report = json.loads(done.stdout)
    except json.JSONDecodeError:  # exit 1 with a message on stderr and nothing on stdout: ERR_PNPM_AUDIT_BAD_RESPONSE
        return Offline("pnpm audit printed no report")
    return report if isinstance(report, dict) and "advisories" in report else Offline("pnpm audit printed no report")


def main(argv: Sequence[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__.split("\n", maxsplit=1)[0])
    parser.add_argument("--repo", type=Path, default=Path.cwd(), help="the repo root (default: the current folder)")
    parser.add_argument(
        "--folder", type=Path, default=Path.cwd(), help="the node folder, where pnpm-lock.yaml is (default: the current folder)"
    )
    parser.add_argument("--exceptions", type=Path, help=f"the exceptions (default: {EXCEPTIONS} under --repo)")
    parser.add_argument("--today", type=date.fromisoformat, default=date.today(), help="the date the exceptions are judged on")  # noqa: DTZ011
    args = parser.parse_args(argv)
    exceptions = args.exceptions or args.repo / EXCEPTIONS
    table = tomllib.loads(exceptions.read_text(encoding="utf-8")) if exceptions.is_file() else {}
    level = str(table.get("level", DEFAULT_LEVEL))
    if level not in LEVELS:
        sys.stderr.write(f"dep-audit: level = {level!r} in {exceptions}: one of {', '.join(LEVELS)}\n")
        return NOT_INSTALLED
    try:
        report = audit(args.folder)
    except FileNotFoundError:
        sys.stderr.write("dep-audit: pnpm is not installed (the node stack pins it in mise.toml: `mise install`)\n")
        return NOT_INSTALLED
    if isinstance(report, Offline):
        sys.stderr.write("dep-audit: could not ask the registry (offline?); nothing checked\n")
        mark_unjudged(args.repo, "dep-audit could not ask the registry")
        return 0
    bad = problems(advisories(report, level), table.get("exception", []), args.today)
    if bad:
        sys.stderr.write(f"dep-audit: pnpm audit, advisories of {level} and above\n")
    for line in bad:
        sys.stderr.write(f"dep-audit: {line}\n")
    return 1 if bad else 0


if __name__ == "__main__":
    sys.exit(main())
