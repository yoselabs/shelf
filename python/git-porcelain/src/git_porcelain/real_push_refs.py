from __future__ import annotations

from typing import TYPE_CHECKING, Unpack

from git_porcelain.diagnostic_output import redact_output
from git_porcelain.errors import GitError
from git_porcelain.push_refs_results import RefLease, RefRefused, RefTaken
from git_porcelain.push_validation import validate_edits
from git_porcelain.real_parse import parse_push
from git_porcelain.remote_failure import RemoteError, classify_remote_failure

if TYPE_CHECKING:
    from collections.abc import Sequence

    from git_porcelain.operation_options import SendOptions
    from git_porcelain.push_refs_results import PushEdit, RefOutcome
    from git_porcelain.real_protocols import RunningWorktree


def send(
    wt: RunningWorktree,
    remote: str,
    edits: Sequence[PushEdit],
    flags: Sequence[str],
    **options: Unpack[SendOptions],
) -> tuple[RefOutcome, ...]:
    repo, path = wt.repo, wt.path
    edits = tuple(edits)
    validate_edits(remote, edits)
    cfg = [arg for key, value in (options.get("config") or {}).items() for arg in ("-c", f"{key}={value}")]
    leases = [f"--force-with-lease={edit.ref}:{edit.expected or ''}" for edit in edits if isinstance(edit, RefLease)]
    specs = [f"{edit.new or ''}:{edit.ref}" for edit in edits]
    try:
        done = repo.try_run(
            path,
            *cfg,
            "-c",
            "core.hooksPath=/dev/null",
            "-c",
            "push.followTags=false",
            "push",
            "--porcelain",
            "--no-verify",
            "--no-mirror",
            "--recurse-submodules=no",
            *flags,
            *leases,
            "--",
            remote,
            *specs,
            timeout=options["timeout"],
        )
    except GitError as exc:
        reason = "offline" if exc.retryable else classify_remote_failure(exc.output or str(exc))
        raise RemoteError(str(exc), reason=reason, output=exc.output) from exc
    finally:
        repo.invalidate()
    rows = {row.ref.partition(":")[2]: row for row in parse_push(done.out)}
    if set(rows) != {edit.ref for edit in edits}:
        msg = "push did not report every requested ref"
        raise RemoteError(msg, reason=classify_remote_failure(done.output), output=done.output)
    return tuple(
        RefRefused(edit.ref, redact_output(rows[edit.ref].summary)) if rows[edit.ref].flag == "!" else RefTaken(edit.ref) for edit in edits
    )
