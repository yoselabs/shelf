"""Turn a failed bd call into a typed BdError. bd has no error codes beyond 13, so the words are all there is; the
words below are pinned by tests/test_classify.py against recorded bd 1.3.1 output."""

from __future__ import annotations

import json
import re

from beads_client.errors import BdError, ErrorKind
from beads_client.runner import EXIT_MISSING, EXIT_PRECONDITION, EXIT_TIMEOUT, BdRun

LINT_MISSING = re.compile(r"missing required sections?[^:\n]*:\s*(.+)", re.IGNORECASE)
# bd 1.3.1 exits 0 on a push the remote rejected; its words are git's
PUSH_REJECTED = re.compile(r"Updates were rejected|failed to push some refs|tip of your current branch is behind", re.IGNORECASE)
# Lock refusals, from the strings compiled into bd 1.3.1 ("embeddeddolt: acquiring lock: %w", "failed to acquire %s lock: %v",
# "Processes %s (bd/dolt) may be holding the lock."). Not yet captured from a live contention: pinned by tests as strings.
LOCKED = re.compile(r"acquiring lock|failed to acquire .*lock|may be holding the lock", re.IGNORECASE)

# Only complete issue-absence diagnostics are evidence of a missing task. Backend
# errors can also say "not found"; an extra diagnostic must not erase that failure.
# bd 1.3.1 words: `show` says "Issue X not found" or "no issues found matching the provided IDs"; `update` and `close` say
# `resolving X: no issue found matching "X"`.
_ISSUE_ABSENCE = re.compile(
    r"(?:Error:\s*)?(?:Issue\s+\S+\s+not found|no issues found matching the provided IDs"
    r"|resolving\s+\S+:\s+no issue found matching\s+\"[^\"]*\")",
    re.IGNORECASE,
)
# bd 1.3.1, measured: a close it refuses ("cannot close <id>: 1 open child issue(s)...", "cannot close blocked issue: ...") and an
# unclaim of a closed issue ("cannot unclaim closed issue", exit 1, nothing written). bd has no exit code for either.
CLOSE_REFUSED = "cannot close"
UNCLAIM_CLOSED = "cannot unclaim closed issue"


def _only_issue_absence(text: str) -> bool:
    lines = [line.strip() for line in text.splitlines() if line.strip()]
    return bool(lines) and all(_ISSUE_ABSENCE.fullmatch(line) for line in lines)


def loads(text: str) -> object:
    try:
        return json.loads(text)
    except ValueError:
        return None


def error_of(run: BdRun) -> BdError:
    if run.code in (EXIT_MISSING, EXIT_TIMEOUT):
        return BdError("missing_binary" if run.code == EXIT_MISSING else "timeout", run.err.strip()[:500])
    said = loads(run.out)
    asked = said.get("error") if isinstance(said, dict) else None
    diagnostic = f"{run.err}\n{asked if isinstance(asked, str) else run.out}".strip()
    text = diagnostic[:500]
    # unclaim reports a stale fence with exit 1, not 13
    if run.code == EXIT_PRECONDITION or "assignee mismatch" in text.lower() or "status mismatch" in text.lower():
        return BdError("precondition", text)
    lint = LINT_MISSING.search(text)
    if lint:
        sections = tuple(h.strip() for h in re.findall(r"##\s*([^,#(\n]+)", text[lint.start() :]))
        return BdError("lint", text, sections)
    low = text.lower()
    kind: ErrorKind = (
        "not_claimable"
        if any(w in low for w in ("not claimable", "already claimed", "claimed by a different actor"))
        else "not_found"
        if _only_issue_absence(diagnostic)
        else "closed"
        if UNCLAIM_CLOSED in low
        else "close_refused"
        if CLOSE_REFUSED in low
        else "other"
    )
    return BdError(kind, text)
