from __future__ import annotations

import re
from dataclasses import dataclass, field
from datetime import datetime
from posixpath import normpath
from typing import TYPE_CHECKING, Literal

from git_porcelain.diagnostic_output import redact_output
from git_porcelain.errors import GitError
from git_porcelain.porcelain import (
    _head_from_files,
    _run,
    git_returncode,
    has_conflict_markers,
    merge_in_progress,
    run_git,
    run_git_result,
    try_git,
    unmerged_paths,
)
from git_porcelain.real import RealRepo
from git_porcelain.real_parse import parse_ls_files
from git_porcelain.revision_validation import validate_revisions

if TYPE_CHECKING:
    from collections.abc import Iterable, Mapping, Sequence
    from pathlib import Path

    from git_porcelain.api import CommandResult

RemoteFailure = Literal["offline", "auth", "rejected", "other"]
MergeState = Literal["up_to_date", "fast_forward", "merged", "conflict", "blocked"]


@dataclass(frozen=True)
class Identity:
    name: str
    email: str


@dataclass(frozen=True)
class Commit:
    sha: str
    at: datetime
    author: Identity
    subject: str
    trailers: tuple[tuple[str, str], ...] = ()
    paths: tuple[str, ...] = field(default=())


class RemoteError(GitError):
    def __init__(self, message: str, *, reason: RemoteFailure, output: str = "") -> None:
        super().__init__(message, retryable=reason == "offline", output=output)
        self.reason: RemoteFailure = reason


def _identity_env(author: Identity, committer: Identity) -> dict[str, str]:
    return {
        "GIT_AUTHOR_NAME": author.name,
        "GIT_AUTHOR_EMAIL": author.email,
        "GIT_COMMITTER_NAME": committer.name,
        "GIT_COMMITTER_EMAIL": committer.email,
    }


def _message(subject: str, trailers: Iterable[tuple[str, str]]) -> str:
    lines = [f"{key}: {value}" for key, value in trailers]
    return subject if not lines else subject + "\n\n" + "\n".join(lines) + "\n"


def _config_args(config: Mapping[str, str] | None) -> list[str]:
    return [arg for key, value in (config or {}).items() for arg in ("-c", f"{key}={value}")]


def _known(repo: Path, specs: Sequence[str], config: list[str], ambient: Mapping[str, str]) -> tuple[list[str], bool]:
    reader = RealRepo(repo, ambient=ambient)
    invocation = reader.run(repo, *config, "rev-parse", "--show-prefix").raw.decode("utf-8", "surrogateescape").removesuffix("\n")
    raw = reader.run(
        repo, *config, "ls-files", "-z", "-t", "--stage", "--full-name", "--cached", "--others", "--exclude-standard", "--", *specs
    ).raw
    listed = parse_ls_files(raw.decode("utf-8", "surrogateescape"), {"H", "S", "M", "?"})
    known: list[str] = []
    untracked = False
    for spec in specs:
        path = normpath(invocation + spec.removeprefix(":(literal)"))
        prefix = "" if path == "." else path.rstrip("/") + "/"
        under = [entry.tag for entry in listed if entry.path == path or entry.path.startswith(prefix)]
        if under:
            known.append(spec)
            untracked = untracked or "?" in under
    return known, untracked


def commit_paths(
    repo: Path,
    paths: Sequence[str],
    message: str,
    *,
    ambient: Mapping[str, str],
    author: Identity,
    committer: Identity,
    trailers: Iterable[tuple[str, str]] = (),
    config: Mapping[str, str] | None = None,
) -> str | None:
    if isinstance(paths, (str, bytes)):
        msg = "paths must be a collection, not a bare str or bytes"
        raise TypeError(msg)
    paths = tuple(paths)
    if not paths:
        return None
    if any(not path or "\0" in path for path in paths):
        msg = "paths must not contain empty or NUL-containing elements"
        raise ValueError(msg)
    cfg = _config_args(config)
    specs, untracked = _known(repo, [f":(literal){p}" for p in dict.fromkeys(paths)], cfg, ambient=ambient)
    if not specs:
        return None
    if untracked:
        run_git(repo, *cfg, "add", "-A", "--", *specs, ambient=ambient)
    elif git_returncode(repo, *cfg, "diff", "--quiet", "HEAD", "--", *specs, ambient=ambient) == 0:
        return None
    run_git(
        repo,
        *cfg,
        "commit",
        "--no-verify",
        "--only",
        "-q",
        "-m",
        _message(message, trailers),
        "--",
        *specs,
        env=_identity_env(author, committer),
        ambient=ambient,
    )
    return head(repo, ambient=ambient)


def head(repo: Path, *, ambient: Mapping[str, str]) -> str:
    return _head_from_files(repo, ambient) or run_git(repo, "rev-parse", "HEAD", ambient=ambient).strip()


_FIELD = "\x1f"
_RECORD = "\x1e"


def log_grep(repo: Path, pattern: str, *, ambient: Mapping[str, str], limit: int = 20) -> list[Commit]:
    if not try_git(repo, "rev-parse", "--verify", "-q", "HEAD", ambient=ambient).strip():
        return []
    fmt = _RECORD + _FIELD.join(["%H", "%aI", "%an", "%ae", "%s", "%(trailers:only,unfold,separator=%x1d)"]) + _FIELD
    out = run_git(
        repo,
        "log",
        "-E",
        f"--grep={pattern}",
        f"-n{limit}",
        f"--format={fmt}",
        "--name-only",
        "-z",
        "--no-renames",
        "HEAD",
        ambient=ambient,
    )
    commits: list[Commit] = []
    for record in out.split(_RECORD)[1:]:
        sha, at, name, email, subject, trailer_text, rest = record.split(_FIELD, 6)
        trailers = tuple((key, value) for key, sep, value in (t.partition(": ") for t in trailer_text.split("\x1d")) if sep)
        paths = tuple(p.strip("\n") for p in rest.split("\0") if p.strip("\n"))
        commits.append(
            Commit(
                sha=sha,
                at=datetime.fromisoformat(at),
                author=Identity(name, email),
                subject=subject,
                trailers=trailers,
                paths=paths,
            )
        )
    return commits


def show_at(repo: Path, rel: str, rev: str, *, ambient: Mapping[str, str]) -> str | None:
    validate_revisions(rev)
    try:
        return run_git(repo, "show", f"{rev}:{rel}", ambient=ambient)
    except GitError:
        return None


def is_ancestor(repo: Path, ancestor: str, descendant: str, *, ambient: Mapping[str, str]) -> bool:
    validate_revisions(ancestor, descendant)
    return git_returncode(repo, "merge-base", "--is-ancestor", "--end-of-options", ancestor, descendant, ambient=ambient) == 0


def upstream(repo: Path, *, ambient: Mapping[str, str]) -> str | None:
    out = try_git(repo, "rev-parse", "--abbrev-ref", "--symbolic-full-name", "@{upstream}", ambient=ambient).strip()
    return out or None


_AUTH = re.compile(
    r"authentication failed|permission denied|could not read (username|password)|access denied|"
    r"invalid username or password|repository not found|"
    r"returned error: 40[13]\b|\bHTTP(/[\d.]+)?[ :]+40[13]\b",
    re.IGNORECASE,
)
_REJECTED = re.compile(r"\[rejected\]|non-fast-forward|fetch first|failed to push some refs", re.IGNORECASE)
_OFFLINE = re.compile(
    r"could not resolve host|network is unreachable|connection (timed out|refused)|operation timed out|"
    r"unable to access|could not read from remote repository|does not appear to be a git repository|"
    r"timed out|temporary failure",
    re.IGNORECASE,
)


def classify_remote_failure(stderr: str) -> RemoteFailure:
    if _REJECTED.search(stderr):
        return "rejected"
    if _AUTH.search(stderr):
        return "auth"
    if _OFFLINE.search(stderr):
        return "offline"
    return "other"


def _remote(repo: Path, *args: str, ambient: Mapping[str, str], timeout: float, config: Mapping[str, str] | None = None) -> CommandResult:
    try:
        return run_git_result(repo, *_config_args(config), *args, timeout=timeout, ambient=ambient)
    except GitError as exc:
        reason = "offline" if exc.retryable else classify_remote_failure(exc.output or str(exc))
        raise RemoteError(str(exc), reason=reason, output=exc.output) from exc


def push(
    repo: Path,
    remote: str | None = None,
    refspec: str | None = None,
    *,
    ambient: Mapping[str, str],
    timeout: float = 120,
    config: Mapping[str, str] | None = None,
) -> CommandResult:
    args = ["push", "--porcelain"]
    if remote is not None:
        args.append(remote)
        if refspec is not None:
            args.append(refspec)
    return _remote(repo, *args, timeout=timeout, config=config, ambient=ambient)


def fetch(
    repo: Path, remote: str | None = None, *, ambient: Mapping[str, str], timeout: float = 120, config: Mapping[str, str] | None = None
) -> CommandResult:
    return _remote(repo, "fetch", "--quiet", *([remote] if remote else []), timeout=timeout, config=config, ambient=ambient)


@dataclass(frozen=True)
class MergeResult:
    state: MergeState
    changed: tuple[str, ...] = ()
    conflicted: tuple[str, ...] = ()
    error: str | None = None
    output: str = ""


def _changed_since(repo: Path, rev: str, ambient: Mapping[str, str]) -> tuple[str, ...]:
    out = try_git(repo, "-c", "core.quotePath=false", "diff", "--no-renames", "--name-only", "-z", rev, "HEAD", ambient=ambient)
    return tuple(p for p in out.split("\0") if p)


def merge(
    repo: Path,
    ref: str,
    *,
    ambient: Mapping[str, str],
    author: Identity,
    committer: Identity,
    message: str | None = None,
    trailers: Iterable[tuple[str, str]] = (),
    config: Mapping[str, str] | None = None,
) -> MergeResult:
    if is_ancestor(repo, ref, "HEAD", ambient=ambient):
        return MergeResult("up_to_date")
    before = head(repo, ambient=ambient)
    fast_forward = is_ancestor(repo, "HEAD", ref, ambient=ambient)
    args = [*_config_args(config), "-c", "merge.conflictStyle=diff3", "merge", "--no-verify", "--no-edit"]
    if message is not None:
        args += ["-m", _message(message, trailers)]
    proc = _run(repo, (*args, "--", ref), ambient, _identity_env(author, committer), None)
    output = redact_output((proc.stdout + proc.stderr).strip())
    if proc.returncode != 0:
        if merge_in_progress(repo):
            return MergeResult(
                "conflict",
                changed=_changed_since(repo, before, ambient),
                conflicted=tuple(unmerged_paths(repo, ambient=ambient)),
                output=output,
            )
        return MergeResult("blocked", error=output, output=output)
    return MergeResult("fast_forward" if fast_forward else "merged", changed=_changed_since(repo, before, ambient), output=output)


def finish_merge(
    repo: Path,
    paths: Iterable[str],
    *,
    ambient: Mapping[str, str],
    author: Identity,
    committer: Identity,
    message: str | None = None,
    trailers: Iterable[tuple[str, str]] = (),
    config: Mapping[str, str] | None = None,
) -> MergeResult:
    if not merge_in_progress(repo):
        return MergeResult("up_to_date")
    wanted = list(dict.fromkeys([*paths, *unmerged_paths(repo, ambient=ambient)]))
    left = tuple(p for p in wanted if (repo / p).exists() and has_conflict_markers(repo / p))
    if left:
        return MergeResult("conflict", conflicted=left)
    if wanted:
        run_git(repo, "add", "-A", "--", *[f":(literal){p}" for p in wanted], ambient=ambient)
    args = [*_config_args(config), "commit", "--no-verify", "-q"]
    args += ["--no-edit"] if message is None else ["-m", _message(message, trailers)]
    done = run_git_result(repo, *args, env=_identity_env(author, committer), ambient=ambient)
    return MergeResult("merged", changed=_changed_since(repo, "HEAD^1", ambient), output=done.output)


__all__ = [
    "Commit",
    "Identity",
    "MergeResult",
    "MergeState",
    "RemoteError",
    "RemoteFailure",
    "classify_remote_failure",
    "commit_paths",
    "fetch",
    "finish_merge",
    "head",
    "is_ancestor",
    "log_grep",
    "merge",
    "push",
    "show_at",
    "upstream",
]
