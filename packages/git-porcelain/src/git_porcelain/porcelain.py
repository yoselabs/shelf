from __future__ import annotations

import re
import subprocess
from dataclasses import dataclass
from pathlib import Path
from typing import TYPE_CHECKING, TypedDict

from child_env import NotFound, find

from git_porcelain.api import CommandResult
from git_porcelain.errors import GitError, failure

if TYPE_CHECKING:
    from collections.abc import Mapping

_GIT = "git"


_REDIRECTS = frozenset({"GIT_DIR", "GIT_WORK_TREE", "GIT_INDEX_FILE", "GIT_COMMON_DIR", "GIT_OBJECT_DIRECTORY", "GIT_PREFIX"})


def git_env(ambient: Mapping[str, str]) -> dict[str, str]:
    env = {k: v for k, v in ambient.items() if k not in _REDIRECTS}
    env["GIT_TERMINAL_PROMPT"] = "0"
    env["LC_ALL"] = "C"
    env.setdefault("GIT_SSH_COMMAND", "ssh -o BatchMode=yes")
    return env


def git_installed(env: Mapping[str, str]) -> bool:
    try:
        find(_GIT, env)
    except NotFound:
        return False
    return True


def _run(
    vault: Path,
    args: tuple[str, ...],
    ambient: Mapping[str, str],
    env: Mapping[str, str] | None,
    timeout: float | None,
    *,
    stdin: str | None = None,
) -> subprocess.CompletedProcess[str]:
    child = {**git_env(ambient), **(env or {})}
    if not git_installed(child):
        msg = "git not found on PATH"
        raise GitError(msg, retryable=False, hint="install git")
    try:
        return subprocess.run(
            [_GIT, "-C", str(vault), *args],
            check=False,
            capture_output=True,
            text=True,
            encoding="utf-8",
            errors="replace",  # lossy-ok: display
            env=child,
            timeout=timeout,
            input=stdin,
        )
    except subprocess.TimeoutExpired as exc:
        msg = f"git {args[0] if args else ''} timed out after {timeout}s"
        # lossy-ok: input
        output = ((exc.stdout or b"") + (exc.stderr or b"")).decode("utf-8", "replace").strip()
        raise GitError(msg, retryable=True, output=output) from exc
    except OSError as exc:  # pragma: no cover
        msg = f"failed to invoke git: {exc}"
        raise GitError(msg, retryable=False) from exc


def run_git(
    vault: Path,
    *args: str,
    ambient: Mapping[str, str],
    env: Mapping[str, str] | None = None,
    timeout: float | None = None,
    stdin: str | None = None,
) -> str:
    proc = _run(vault, args, ambient, env, timeout, stdin=stdin)
    if proc.returncode != 0:
        msg = f"git {args[0] if args else ''} exited {proc.returncode}: {proc.stderr.strip()[:300]}"
        raise failure(msg, proc.stderr, proc.returncode, output=(proc.stdout + proc.stderr).strip())
    return proc.stdout


def try_git(
    vault: Path,
    *args: str,
    ambient: Mapping[str, str],
    env: Mapping[str, str] | None = None,
    timeout: float | None = None,
    stdin: str | None = None,
) -> str:
    return _run(vault, args, ambient, env, timeout, stdin=stdin).stdout


def run_git_result(
    vault: Path, *args: str, ambient: Mapping[str, str], env: Mapping[str, str] | None = None, timeout: float | None = None
) -> CommandResult:
    proc = _run(vault, args, ambient, env, timeout)
    output = (proc.stdout + proc.stderr).strip()
    if proc.returncode:
        msg = f"git {args[0] if args else ''} exited {proc.returncode}: {proc.stderr.strip()[-600:]}"
        raise failure(msg, proc.stderr, proc.returncode, output=output)
    return CommandResult(ok=True, output=output)


def git_returncode(vault: Path, *args: str, ambient: Mapping[str, str]) -> int:
    return _run(vault, args, ambient, None, None).returncode


def _dot_git(path: Path) -> Path | None:
    start = path.absolute()
    for folder in (start, *start.parents):
        dot = folder / ".git"
        if dot.exists():
            return dot
    return None


def is_repo(vault: Path) -> bool:
    return _dot_git(vault) is not None


def git_dir(vault: Path) -> Path | None:
    dot = _dot_git(vault)
    if dot is None or dot.is_dir():
        return dot
    try:
        text = dot.read_text(encoding="utf-8")
    except OSError:
        return None
    prefix = "gitdir:"
    if not text.startswith(prefix):
        return None
    target = Path(text[len(prefix) :].strip())
    return target if target.is_absolute() else dot.parent / target


_SHA = re.compile(r"[0-9a-f]{40}([0-9a-f]{24})?")


def _head_from_files(vault: Path, ambient: Mapping[str, str]) -> str | None:
    found = git_dir(vault)
    if found is None or "GIT_DIR" in ambient:
        return None
    try:
        text = (found / "HEAD").read_text(encoding="utf-8").strip()
        if text.startswith("ref: "):
            common = found / "commondir"
            base = found / common.read_text(encoding="utf-8").strip() if common.exists() else found
            text = (base / text[5:].strip()).read_text(encoding="utf-8").strip()
    except OSError:
        return None
    return text if _SHA.fullmatch(text) else None


def has_upstream(vault: Path, *, ambient: Mapping[str, str]) -> bool:
    out = try_git(vault, "rev-parse", "--abbrev-ref", "--symbolic-full-name", "@{upstream}", ambient=ambient)
    return bool(out.strip()) and "fatal" not in out.lower()


def merge_in_progress(vault: Path) -> bool:
    found = git_dir(vault)
    return found is not None and (found / "MERGE_HEAD").exists()


_OPERATION_MARKERS = (
    ("rebase", "rebase-merge"),
    ("rebase", "rebase-apply"),
    ("merge", "MERGE_HEAD"),
    ("cherry-pick", "CHERRY_PICK_HEAD"),
    ("revert", "REVERT_HEAD"),
    ("sequencer", "sequencer"),
    ("bisect", "BISECT_LOG"),
)


def operation_in_progress(vault: Path, *, ambient: Mapping[str, str]) -> str | None:
    argv: list[str] = ["rev-parse", "--path-format=absolute"]
    for _, marker in _OPERATION_MARKERS:
        argv += ["--git-path", marker]
    done = _run(vault, tuple(argv), ambient, None, None)
    paths = done.stdout.splitlines()
    if done.returncode != 0 or len(paths) != len(_OPERATION_MARKERS):
        return None
    for (name, _), path in zip(_OPERATION_MARKERS, paths, strict=True):
        if Path(path).exists():
            return name
    return None


class SyncStatus(TypedDict):
    branch: str
    clean: bool
    changed_files: int
    ahead: int
    behind: int
    conflict_paused: bool


class Readiness(TypedDict):
    is_repo: bool
    identity: bool
    remote: bool
    push_access: bool | None
    output: str


def sync_status(vault: Path, *, ambient: Mapping[str, str]) -> SyncStatus:
    branch = try_git(vault, "rev-parse", "--abbrev-ref", "HEAD", ambient=ambient).strip() or "HEAD"
    porcelain = try_git(vault, "status", "--porcelain", ambient=ambient).strip()
    changed = len([ln for ln in porcelain.splitlines() if ln.strip()])
    ahead = behind = 0
    if has_upstream(vault, ambient=ambient):
        counts = try_git(vault, "rev-list", "--left-right", "--count", "@{upstream}...HEAD", ambient=ambient).split()
        if len(counts) == 2:
            behind, ahead = int(counts[0]), int(counts[1])
    return {
        "branch": branch,
        "clean": changed == 0,
        "changed_files": changed,
        "ahead": ahead,
        "behind": behind,
        "conflict_paused": merge_in_progress(vault),
    }


def readiness(vault: Path, *, ambient: Mapping[str, str], check_push: bool = True) -> Readiness:
    if not git_installed(git_env(ambient)) or not is_repo(vault):
        return {"is_repo": False, "identity": False, "remote": False, "push_access": False, "output": ""}
    email = try_git(vault, "config", "user.email", ambient=ambient).strip()
    remote = try_git(vault, "remote", ambient=ambient).strip()
    push_access: bool | None = None
    output = ""
    if check_push and remote:
        try:
            output = run_git_result(vault, "ls-remote", "--exit-code", ambient=ambient).output
            push_access = True
        except GitError as exc:
            push_access = False
            output = exc.output
    return {"is_repo": True, "identity": bool(email), "remote": bool(remote), "push_access": push_access, "output": output}


def unmerged_paths(vault: Path, *, ambient: Mapping[str, str], env: Mapping[str, str] | None = None) -> list[str]:
    out = try_git(vault, "diff", "--name-only", "--diff-filter=U", env=env, ambient=ambient)
    return [ln.strip() for ln in out.splitlines() if ln.strip()]


def has_conflict_markers(path: Path) -> bool:
    try:
        text = path.read_text(encoding="utf-8", errors="replace")  # lossy-ok: detect
    except OSError:
        return False
    return "<<<<<<<" in text and ">>>>>>>" in text


def show_stage(vault: Path, stage: int, rel: str, *, ambient: Mapping[str, str]) -> str:
    return try_git(vault, "show", f":{stage}:{rel}", ambient=ambient)


def dirty_rels(vault: Path, *, ambient: Mapping[str, str]) -> list[str]:
    return [entry.path for entry in status(vault, ambient=ambient)]


@dataclass(frozen=True)
class StatusEntry:
    code: str
    path: str
    orig_path: str | None = None

    @property
    def tracked(self) -> bool:
        return self.code not in {"??", "!!"}


def status(vault: Path, *, ambient: Mapping[str, str], env: Mapping[str, str] | None = None) -> list[StatusEntry]:
    fields = try_git(vault, "status", "--porcelain=v1", "-z", "-uall", env=env, ambient=ambient).split("\0")
    entries: list[StatusEntry] = []
    i = 0
    while i < len(fields):
        item = fields[i]
        i += 1
        if len(item) < 4:
            continue
        code, orig = item[:2], None
        if "R" in code or "C" in code:
            orig = fields[i]
            i += 1
        entries.append(StatusEntry(code=code, path=item[3:], orig_path=orig))
    return entries
