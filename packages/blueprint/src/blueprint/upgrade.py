"""Publish approved patches in place, verifying touched files are clean against git HEAD first.

Writes never truncate a file to empty: a kill mid-write can leave one file partly new.
Recover with `git checkout -- <file>`; this verb never commits. Rerun bare `blueprint`
to see the remaining plan. In-process failures roll back; failed restores name unknown
files and exit 3. `--no-git-check` is unsafe: original bytes may have no recovery copy.
Lock/sync/render failures restore originals in reverse write order.
"""

from __future__ import annotations

import errno
import fcntl
import json
import os
import shlex
import stat
import subprocess
import sys
import time
from contextlib import ExitStack
from dataclasses import dataclass, field
from pathlib import Path
from typing import TYPE_CHECKING

from blueprint import migration_apply, pinned_render, plan, upgrade_steps, verification
from blueprint.errors import BlueprintError
from blueprint.migration_snapshot import PrepareError, read_snapshot
from blueprint.model import Profile, without_git_location
from blueprint.projects import locate
from blueprint.runner import Run
from blueprint.tools import uv as uv_tool

if TYPE_CHECKING:
    from collections.abc import Callable, Mapping

    from blueprint.migration import MigrationPlan

    Verify = Callable[[Path, Mapping[str, str]], Run | None]


@dataclass(frozen=True)
class Upgraded:
    """Published files and the approval that authorized them."""

    wrote: tuple[str, ...]
    target: str
    digest: str
    approve: str | None = None
    timings: dict[str, float] = field(default_factory=dict)
    forecast: str = "forecast unavailable"
    verification: Run | None = None


@dataclass(frozen=True)
class UpgradeRefused:
    """A failure reported by the command boundary."""

    error: str
    code: int = 2


class UpgradeRecoveryError(ExceptionGroup, BlueprintError):
    """Publication failed and at least one original could not be restored."""


@dataclass
class _UpgradeDestination:
    filename: str
    parent: int
    name: str
    original: bytes
    identity: tuple[int, int, int]
    descriptor: int
    written: bool = False

    def verify_identity(self) -> None:
        opened = os.fstat(self.descriptor)
        named = os.stat(self.name, dir_fd=self.parent, follow_symlinks=False)
        for info in (opened, named):
            if not stat.S_ISREG(info.st_mode) or (info.st_dev, info.st_ino, info.st_nlink) != self.identity or info.st_nlink != 1:
                message = f"migration destination identity changed: {self.filename}"
                raise PrepareError(message)

    def verify(self, repo: Path) -> None:
        snapshot = read_snapshot(repo, self.filename)
        self.verify_identity()
        if snapshot.identity != self.identity or snapshot.data != self.original:
            message = f"migration destination changed before publication: {self.filename}"
            raise PrepareError(message)

    def write(self, data: bytes) -> None:
        self.verify_identity()
        # The first pwrite can partially mutate: rollback must include even a failed first call.
        self.written = True
        _upgrade_write(self.descriptor, data)

    def restore(self) -> None:
        self.verify_identity()
        _upgrade_write(self.descriptor, self.original)


def _upgrade_write(descriptor: int, data: bytes) -> None:
    original_length = os.fstat(descriptor).st_size
    offset = 0
    while offset < len(data):
        count = os.pwrite(descriptor, data[offset:], offset)
        if count <= 0:
            message = "migration write made no progress"
            raise OSError(message)
        offset += count
    if len(data) < original_length:
        os.ftruncate(descriptor, len(data))
    _upgrade_flush(descriptor)


def _upgrade_flush(descriptor: int) -> None:
    if hasattr(fcntl, "F_FULLFSYNC"):
        try:
            fcntl.fcntl(descriptor, fcntl.F_FULLFSYNC)
        except OSError as error:
            if error.errno not in (errno.ENOTSUP, errno.EINVAL, errno.ENOTTY):
                raise
            os.fsync(descriptor)
    else:
        os.fsync(descriptor)


def _upgrade_environment(env: Mapping[str, str]) -> dict[str, str]:
    return {
        key: value
        for key, value in without_git_location(env).items()
        if key not in ("GIT_CONFIG_PARAMETERS", "GIT_CONFIG_COUNT") and not key.startswith(("GIT_CONFIG_KEY_", "GIT_CONFIG_VALUE_"))
    }


def _upgrade_git_clean(repo: Path, paths: list[str], env: Mapping[str, str]) -> None:
    environment = _upgrade_environment(env)
    environment.update(LC_ALL="C", GIT_LITERAL_PATHSPECS="1", GIT_OPTIONAL_LOCKS="0")
    status = subprocess.run(
        ["git", "-c", "core.fsmonitor=false", "-C", str(repo), "status", "--porcelain", "--untracked-files=no", "--", *paths],
        capture_output=True,
        text=True,
        check=False,
        timeout=30,
        env=environment,
    )
    if status.returncode:
        message = (
            "not a git repository: cannot guarantee recovery"
            if "not a git repository" in status.stderr
            else f"cannot verify git HEAD recovery: {status.stderr.strip()}"
        )
        raise PrepareError(message)
    if status.stdout.strip():
        message = f"migration files are not clean against git HEAD: {status.stdout.strip()}"
        raise PrepareError(message)
    tracked = subprocess.run(
        ["git", "-c", "core.fsmonitor=false", "-C", str(repo), "ls-files", "-v", "-z", "--error-unmatch", "--", *paths],
        capture_output=True,
        text=True,
        check=False,
        timeout=30,
        env=environment,
    )
    if tracked.returncode:
        message = f"migration files have no recovery copy in git HEAD: {tracked.stderr.strip()}"
        raise PrepareError(message)
    if any(record[0].islower() or record[0] == "S" for record in tracked.stdout.split("\0") if record):
        message = "migration files cannot be verified against git HEAD: assume-unchanged or skip-worktree is set"
        raise PrepareError(message)


def _upgrade_destination(repo: Path, filename: str, proposal: MigrationPlan, stack: ExitStack) -> _UpgradeDestination:
    snapshot = read_snapshot(repo, filename)
    if snapshot.data != dict(proposal.file_snapshots)[filename] or snapshot.identity != dict(proposal.file_identities)[filename]:
        message = f"migration destination changed after approval: {filename}"
        raise PrepareError(message)
    parent = os.open(repo, os.O_RDONLY | os.O_DIRECTORY | os.O_NOFOLLOW)
    stack.callback(os.close, parent)
    relative = Path(filename)
    for part in relative.parts[:-1]:
        parent = os.open(part, os.O_RDONLY | os.O_DIRECTORY | os.O_NOFOLLOW, dir_fd=parent)
        stack.callback(os.close, parent)
    descriptor = os.open(relative.name, os.O_WRONLY | os.O_NOFOLLOW | os.O_NONBLOCK | os.O_NOCTTY, dir_fd=parent)
    stack.callback(os.close, descriptor)
    destination = _UpgradeDestination(filename, parent, relative.name, snapshot.data, snapshot.identity, descriptor)
    destination.verify(repo)
    return destination


def _upgrade_recover(destinations: list[_UpgradeDestination], failure: BaseException, steps: upgrade_steps.Steps) -> None:
    errors = steps.restore()
    for destination in reversed(destinations):
        try:
            if destination.written:
                destination.restore()
        except (OSError, PrepareError, KeyboardInterrupt) as error:
            message = f"unknown state: {destination.filename}; restore failed: {error}"
            errors.append(OSError(message))
    if errors:
        message = f"upgrade publication failed: {type(failure).__name__}: {failure}; " + "; ".join(str(error) for error in errors)
        if isinstance(failure, Exception):
            raise UpgradeRecoveryError(message, [failure, *errors])
        raise UpgradeRecoveryError(message, errors) from failure


def apply(
    repo: Path,
    proposal: MigrationPlan,
    approved_digest: str,
    *,
    no_git_check: bool,
    env: Mapping[str, str],
    process: upgrade_steps.Process | None = None,
    verify: Verify = upgrade_steps.verify_upgrade,
) -> Upgraded:
    """Publish approved manifests, capture render targets, and roll back in-process failures.

    `verify` judges the repo after the render: the full audit by default; a caller that verifies once after its own last write
    passes `verification.skipped`.
    """
    started = time.monotonic()
    if approved_digest != proposal.digest:
        message = "stale migration digest: regenerate and approve the plan"
        raise PrepareError(message)
    patches = migration_apply.prepare_patch(repo, proposal, approved_digest)
    if patches and not no_git_check:
        _upgrade_git_clean(repo, sorted(patches), env)
    if not patches:
        return _upgrade_empty(repo, proposal, started, env)
    steps = upgrade_steps.Steps(repo, upgrade_steps.lock_owners(repo, tuple(patches)))
    steps.capture(tuple((Path(owner) / uv_tool.LOCK).as_posix() for owner in steps.owners))
    with ExitStack() as stack:
        destinations = [_upgrade_destination(repo, filename, proposal, stack) for filename in sorted(patches)]
        try:
            for destination in destinations:
                destination.verify(repo)
            patch_started = time.monotonic()
            for destination in destinations:
                destination.verify(repo)
                destination.write(patches[destination.filename].encode("utf-8"))
            steps.timings["patch"] = time.monotonic() - patch_started
            # Refuse unsafe destinations with the same checks as capture before invoking lock/sync; the final set is recaptured after sync.
            steps.capture(upgrade_steps.render_targets(repo))
            steps.execute(process if process is not None else upgrade_steps.run_process, env)
            verify_started = time.monotonic()
            verified = verify(repo, env)
            if verified is not None:
                steps.timings["verify"] = time.monotonic() - verify_started
            wrote = tuple(sorted(set(patches) | set(steps.changed())))
        except BaseException as error:
            _upgrade_recover(destinations, error, steps)
            error.add_note("upgrade files restored in reverse write order")
            error.add_note("; ".join(steps.restored))
            error.add_note(" ".join(f"{step}={elapsed:.3f}s" for step, elapsed in steps.timings.items()))
            raise
    steps.timings["total"] = time.monotonic() - started
    return Upgraded(wrote, proposal.target, proposal.digest, timings=steps.timings, forecast=steps.forecast, verification=verified)


def _upgrade_empty(repo: Path, proposal: MigrationPlan, started: float, env: Mapping[str, str]) -> Upgraded:
    files = tuple(
        filename
        for filename, _data in proposal.file_snapshots
        if "." in proposal.projects or Path(filename).parent.as_posix() in proposal.projects
    )
    if problems := upgrade_steps.convergence_problems(repo, files, lambda at: pinned_render.drift(at, env)):
        message = "nothing to migrate, but NOT converged: " + "; ".join(problems)
        raise PrepareError(message)
    return Upgraded((), proposal.target, proposal.digest, timings={"total": time.monotonic() - started})


def _upgrade_command(
    repository: Path,
    approved_digest: str | None,
    *,
    no_git_check: bool,
    env: Mapping[str, str],
    verify: Verify = upgrade_steps.verify_upgrade,
) -> Upgraded | UpgradeRefused:
    started = time.monotonic()
    try:
        env = _upgrade_environment(env)
        repo, project = locate(repository.expanduser(), env)
        # Audit findings do not enter the migration digest; only run the migration's read-only discovery.
        audit = Run(Profile("library", (), (), (), None), "", (), ())
        proposal = plan.build(audit, repo=repo, projects=(project,))
        if approved_digest is not None:
            return apply(repo, proposal, approved_digest, no_git_check=no_git_check, env=env, verify=verify)
        patches = migration_apply.prepare_patch(repo, proposal, proposal.digest)
        if not patches:
            return _upgrade_empty(repo, proposal, started, env)
        if not no_git_check:
            _upgrade_git_clean(repo, sorted(patches), env)
        command = f"blueprint apply --repo {shlex.quote(str(repository))} --approve <the digest bare blueprint prints>"
        return Upgraded((), proposal.target, proposal.digest, command)
    except UpgradeRecoveryError as error:
        return UpgradeRefused(str(error), 3)
    except (
        BlueprintError,
        OSError,
        ValueError,
        RuntimeError,
        ModuleNotFoundError,
        subprocess.SubprocessError,
        BaseExceptionGroup,
    ) as error:
        notes = "; ".join(getattr(error, "__notes__", ()))
        return UpgradeRefused(f"{error}; {notes}" if notes else str(error))


def pending(repository: Path, env: Mapping[str, str]) -> tuple[str, str] | str | None:
    """The shelf-pin migration the repo still needs: (digest, target tag), why it cannot be read, or None when none is needed."""
    outcome = _upgrade_command(repository, None, no_git_check=False, env=env)
    if isinstance(outcome, UpgradeRefused):
        return outcome.error
    return (outcome.digest, outcome.target) if outcome.approve is not None else None


def command(
    repository: Path,
    approved_digest: str | None,
    *,
    as_json: bool,
    no_git_check: bool,
    env: Mapping[str, str],
    verify: Verify = upgrade_steps.verify_upgrade,
) -> int:
    """CLI edge: print typed success or refusal, preserving the failure cause."""
    outcome = _upgrade_command(repository, approved_digest, no_git_check=no_git_check, env=env, verify=verify)
    if isinstance(outcome, UpgradeRefused):
        sys.stderr.write(f"upgrade: {outcome.error}\n")
        return outcome.code
    _upgrade_output(outcome, as_json=as_json)
    return 0


def _upgrade_output(outcome: Upgraded, *, as_json: bool) -> None:
    data: dict[str, object] = {
        "wrote": outcome.wrote,
        "target": outcome.target,
        "digest": outcome.digest,
        "timings": outcome.timings,
        "forecast": outcome.forecast,
    }
    message = "\n".join(f"wrote {path}" for path in outcome.wrote) if outcome.wrote else "nothing to upgrade"
    if outcome.approve is not None:
        data["approve"] = outcome.approve
        message = f"upgrade digest: {outcome.digest}\n{outcome.approve}"
    if outcome.timings:
        message += "\n" + " ".join(f"{step}={elapsed:.3f}s" for step, elapsed in outcome.timings.items())
    message += f"\n{outcome.forecast}"
    if outcome.verification is not None:
        failures = verification.failures(outcome.verification)
        data["verification"] = {
            "counts": verification.counts(outcome.verification),
            "first_failures": failures[:5],
            "exit_code": outcome.verification.exit_code,
        }
        message += "\n" + verification.summary(outcome.verification)
    try:
        sys.stdout.write((json.dumps(data) if as_json else message) + "\n")
        sys.stdout.flush()
    except (OSError, ValueError) as error:
        # Success is already durable: a broken pipe, EIO or closed stdout/stderr never turns it into a failure.
        _upgrade_silence_stdout()
        _upgrade_report_unavailable(error)


def _upgrade_silence_stdout() -> None:
    # Replace the descriptor too: buffered bytes are retried during interpreter shutdown.
    try:
        with Path(os.devnull).open("wb") as sink:
            os.dup2(sink.fileno(), sys.stdout.fileno())
    except (OSError, ValueError):
        return


def _upgrade_report_unavailable(error: Exception) -> None:
    try:
        sys.stderr.write(f"upgrade output unavailable after success: {error}\n")
    except (OSError, ValueError):
        return
