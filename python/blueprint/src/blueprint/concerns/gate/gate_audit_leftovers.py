from __future__ import annotations

import os
import sys
from typing import TYPE_CHECKING

import stream_proc

from blueprint import listing
from blueprint.fix import Fix
from blueprint.model import Context, Finding, FixedBy, failing, passing

if TYPE_CHECKING:
    from collections.abc import Callable
    from pathlib import Path

_DIR = "docs/blueprint"
BASELINE = f"{_DIR}/checkpoints.txt"


def _present_leftovers(ctx: Context) -> list[str] | None:
    listed = ctx.listing()
    if listed is None:
        return None
    tracked = [p for p in listing.under(listed.tracked, _DIR) if os.path.lexists(ctx.path(p))]
    return _leftovers(tracked, lambda p: _is_report(ctx, p))


def remove_leftovers(ctx: Context) -> Fix | None:
    stale = _present_leftovers(ctx)
    return Fix(deletes=stale) if stale else None


def audit_leftovers(ctx: Context) -> Finding:
    stale = _present_leftovers(ctx)
    if stale is None:
        return ctx.not_a_repository()
    if not stale:
        return passing(f"{_DIR} holds no tracked baseline or audit report")
    return failing(
        f"tracked audit leftovers (the audit writes nothing tracked any more): {', '.join(stale)}",
        "run `blueprint gate clean-reports` (git rm of exactly these files); `check --write` reports go to the ignored "
        ".config/blueprint/reports/",
        FixedBy.AUTO,
    )


def _leftovers(tracked: list[str], is_report: Callable[[str], bool]) -> list[str]:
    return [p for p in tracked if p == BASELINE or (p.count("/") == _DIR.count("/") + 1 and p.endswith(".md") and is_report(p))]


def clean(repo: Path) -> int:
    listed = stream_proc.completed(
        ["git", "ls-files", "-z", "--", _DIR],
        cwd=repo,
        capture_output=True,
        text=True,
        check=False,
        timeout=30,
    )
    if listed.returncode != 0:
        sys.stderr.write("clean-reports: not a git repository\n")
        return 1

    def report(rel: str) -> bool:
        try:
            return _is_report_text((repo / rel).read_text(encoding="utf-8"))
        except (OSError, UnicodeDecodeError) as exc:
            sys.stderr.write(f"clean-reports: {rel}: cannot identify report; preserving file: {exc}\n")
            return False

    stale = _leftovers([p for p in listed.stdout.split("\0") if p], report)
    if not stale:
        sys.stdout.write(f"clean-reports: nothing to remove in {_DIR}\n")
        return 0
    done = stream_proc.completed(["git", "rm", "-q", "--", *stale], cwd=repo, capture_output=True, text=True, check=False, timeout=60)
    if done.returncode != 0:
        sys.stderr.write(f"clean-reports: git rm failed: {done.stderr.strip()}\n")
        return 1
    sys.stdout.write("".join(f"git rm {p}\n" for p in stale) + "clean-reports: staged; commit them\n")
    return 0


def _is_report(ctx: Context, rel: str) -> bool:
    return _is_report_text(ctx.read(rel) or "")


def _is_report_text(text: str) -> bool:
    first = text.split("\n", 1)[0].rstrip()
    return first == "# Blueprint" or first.startswith("# Blueprint: ")
