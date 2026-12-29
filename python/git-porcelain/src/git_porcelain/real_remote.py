from __future__ import annotations

import re
from typing import TYPE_CHECKING, Final

from git_porcelain import real_parse
from git_porcelain.api import CommandResult, HookRejected, Pushed, RefRejected, RemoteRejected, Sha, Transient
from git_porcelain.errors import GitUnavailable, RefRace
from git_porcelain.real_command import command
from git_porcelain.real_done import unavailable
from git_porcelain.remote_validation import validate_delete_ref, validate_remote

if TYPE_CHECKING:
    from collections.abc import Mapping, Sequence

    from git_porcelain.api import PushResult
    from git_porcelain.real_done import Done
    from git_porcelain.real_protocols import RunningRepo, RunningWorktree


TRANSIENT: Final = re.compile(
    r"curl \d+|Broken pipe|Connection (?:reset|timed out|refused)|Could not resolve host|early EOF|RPC failed|remote end hung up|"
    r"SSL_ERROR|TLS|Operation timed out|Network is unreachable|Temporary failure in name resolution|error: 5\d\d|HTTP/\d(?:\.\d)? 5\d\d|"
    r"Could not read from remote repository|does not appear to be a git repository|unable to access",
    re.IGNORECASE,
)


def fetch_done(repo: RunningRepo, remote: str, refspecs: Sequence[str], timeout: float | None) -> Done:
    attempt = 0
    while True:
        done = repo.try_run(repo.path, "fetch", "--quiet", "--", remote, *refspecs, timeout=timeout)
        if not done.rc or attempt == 4 or not isinstance(unavailable(("fetch",), done), RefRace):
            return done
        repo.sleep(0.1 * (attempt + 1))
        attempt += 1


def fetch(repo: RunningRepo, remote: str, refspecs: Sequence[str], timeout: float | None) -> CommandResult:
    validate_remote(remote)
    try:
        done = fetch_done(repo, remote, refspecs, timeout)
        if done.rc:
            raise unavailable(("fetch",), done)
        return CommandResult(ok=True, output=done.output)
    finally:
        repo.invalidate()


def delete_remote_at(repo: RunningRepo, remote: str, ref: str, expected: Sha) -> CommandResult:
    validate_remote(remote)
    validate_delete_ref(ref)
    try:
        done = repo.try_run(repo.path, "push", "--porcelain", f"--force-with-lease={ref}:{expected}", "--", remote, f":{ref}")
        if done.rc != 0:
            raise unavailable(("push",), done)
        return CommandResult(ok=True, output=done.output)
    finally:
        repo.invalidate()


def _pin(wt: RunningWorktree, refspecs: Sequence[str]) -> tuple[str, ...]:
    captured: str | None = None
    pinned: list[str] = []
    for spec in refspecs:
        force = "+" if spec.startswith("+") else ""
        source, colon, destination = spec.removeprefix("+").partition(":")
        if source == "HEAD":
            if captured is None:
                captured = wt.run("rev-parse", "--verify", "HEAD").out.strip()
            source = captured
            if not colon:
                branch = wt.try_run("symbolic-ref", "--quiet", "HEAD")
                if branch.rc:
                    msg = "a bare HEAD push needs a symbolic branch or an explicit destination"
                    raise GitUnavailable(msg, output=branch.output)
                colon, destination = ":", branch.out.strip()
        pinned.append(force + source + colon + destination)
    return tuple(pinned)


def push_request(
    wt: RunningWorktree,
    remote: str | None,
    refspecs: Sequence[str],
    *,
    options: Sequence[str],
    hook_env: Mapping[str, str] | None,
    timeout: float | None,
) -> CommandResult:
    validate_remote(remote)
    specs = tuple(refspecs)
    if remote is None and specs:
        branch = wt.branch()
        keys = [*([f"branch.{branch}.pushremote"] if branch else []), "remote.pushdefault"]
        keys += [f"branch.{branch}.remote"] if branch else []
        configured = wt.try_run("config", "--null", "--get-regexp", r"^(branch\..*\.(pushremote|remote)|remote\.pushdefault)$")
        if configured.rc not in {0, 1}:
            raise unavailable(("config",), configured)
        values = dict(record.split("\n", 1) for record in configured.out.split("\0") if "\n" in record)
        remote = next((values[key] for key in keys if key in values), "origin")
    validate_remote(remote)
    return command(wt, ["push", *options, "--", *([remote] if remote is not None else []), *specs], env=hook_env, timeout=timeout)


def push_refspecs(
    wt: RunningWorktree,
    remote: str,
    refspecs: Sequence[str],
    *,
    hook_env: Mapping[str, str] | None,
    timeout: float | None,
) -> PushResult:
    validate_remote(remote)
    specs = _pin(wt, refspecs)
    source = next((src for spec in specs if (src := spec.removeprefix("+").partition(":")[0])), None)
    if not specs:
        source = "HEAD"
    sha = source or ""
    if source is not None and re.fullmatch(r"[0-9a-f]{40}(?:[0-9a-f]{24})?", source) is None:
        sha = wt.run("rev-parse", "--verify", "--end-of-options", source).out.strip()
    try:
        done = wt.repo.try_run(wt.path, "push", "--porcelain", "--", remote, *specs, env=hook_env, timeout=timeout)
    finally:
        wt.repo.invalidate()
    return classify_push(done, Sha(sha))


def classify_push(done: Done, sha: Sha) -> PushResult:
    output = done.output
    if not done.rc:
        return Pushed(sha, output=output)
    rows = real_parse.parse_push(done.out)
    refused = [row for row in rows if row.flag == "!"]
    if refused:
        if len(refused) == len(rows) and all(
            row.summary.startswith("[rejected]")
            and any(reason in row.summary for reason in ("non-fast-forward", "fetch first", "stale info"))
            for row in refused
        ):
            return RefRejected(done.tail, output=output)
        return RemoteRejected(done.tail, output=output)
    if not rows and any(name == "pre-push" and code != 0 for name, code in done.hook_exits):
        return HookRejected(done.tail, output=output)
    if TRANSIENT.search(output):
        return Transient(done.tail, output=output)
    raise unavailable(("push",), done)
