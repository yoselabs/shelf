from __future__ import annotations

import os
import sys
from typing import TYPE_CHECKING, NamedTuple, TextIO

from stream_proc import capture

from gate_runner import inputs, tag_push
from gate_runner.state import GIT_TIMEOUT, GateState, git_out

if TYPE_CHECKING:
    from collections.abc import Callable, Mapping, Sequence
    from pathlib import Path

    from gate_runner.receipts import Receipts

__all__ = ["PrePush", "run_pre_push"]

_PUSH_REF_FIELDS = 4


class PrePush(NamedTuple):
    repo: Path
    receipts: Receipts | None
    gate: str
    cmd: Sequence[str]
    runner: str
    env: Mapping[str, str]
    say: Callable[[str], None]


def _exec(push: PrePush, cmd: Sequence[str]) -> int:
    sys.stdout.flush()
    sys.stderr.flush()
    try:
        os.execvpe(cmd[0], list(cmd), dict(push.env))  # noqa: S606
    except OSError as err:
        push.say(f"cannot run {cmd[0]}: {err}")
        return 127


def _push_refs(lines: str, env: Mapping[str, str]) -> list[list[str]]:
    refs = [line.split() for line in lines.splitlines() if line.strip()]
    if not refs and "PRE_COMMIT_TO_REF" in env:
        refs = [[env.get("PRE_COMMIT_LOCAL_BRANCH", "HEAD"), env["PRE_COMMIT_TO_REF"], env.get("PRE_COMMIT_REMOTE_BRANCH", "HEAD"), ""]]
    return refs


def _push_deleted(sha: str) -> bool:
    return len(sha) in {40, 64} and set(sha) == {"0"}


def _push_checkout_problem(push: PrePush) -> str | None:
    done = capture(
        ["git", "--no-optional-locks", "status", "--porcelain=v1", "-z", "--untracked-files=all", "--ignore-submodules=none"],
        cwd=push.repo,
        env=push.env,
        timeout=GIT_TIMEOUT,
    )
    if done.exit != 0:
        return f"cannot inspect the checkout: {done.err_text.strip()}; fix Git's status error and retry the push"
    if not done.out:
        return None
    entries = iter(done.text.split("\0"))
    paths: list[str] = []
    for entry in entries:
        if not entry:
            continue
        status, path = entry[:2], entry[3:]
        paths.append(f"  {status} {path!r}")
        if "R" in status or "C" in status:
            paths.append(f"     from {next(entries)!r}")
    return (
        "checkout differs from the commit being pushed:\n"
        + "\n".join(paths)
        + "\nCommit the intended files and changes, or move aside/revert unintended changes, then retry. "
        "For submodules, commit their changes and record the intended submodule commit in the parent. "
        "Untracked files cannot be distinguished from irrelevant files: add and commit required files, "
        "move them outside the checkout, or explicitly git-ignore disposable output."
    )


def _push_commit_problem(push: PrePush, refs: list[list[str]]) -> str | None:
    head = git_out(push.repo, push.env, "rev-parse", "HEAD")
    if not head:
        return "cannot resolve checked-out HEAD; fix Git's HEAD error and retry the push"
    mismatched = [f"  {remote}: {sha}" for _local, sha, remote, _old in refs if not remote.startswith("refs/tags/") and sha != head]
    if mismatched:
        return (
            f"pushed branch commits differ from checked-out HEAD ({head}):\n"
            + "\n".join(mismatched)
            + "\nPush only branches at HEAD, or check out each branch's commit in a clean checkout and push it separately."
        )
    return _push_checkout_problem(push)


def _push_checked(push: PrePush, cmd: Sequence[str]) -> int:
    if push.receipts is not None and GateState(push.repo, push.receipts, push.env).green(push.gate):
        always = inputs.always_steps(push.repo)
        if always:
            push.say(f"tree already passed `{push.gate}`; still running {', '.join(always)} (they read more than the tree)")
            steps = [sys.executable, "-m", "gate_runner", "steps", "--all", "--repo", str(push.repo), "--runner", push.runner, *always]
            return _exec(push, steps)
        push.say(f"tree already passed `{push.gate}`; not run again")
        return 0
    return _exec(push, cmd)


def run_pre_push(push: PrePush, stdin: TextIO) -> int:
    lines = "" if stdin.isatty() else stdin.read()
    if tags := tag_push.pushed_tags(lines, push.env):
        return tag_push.check_pushed_tags(push.repo, tags)
    cmd = push.cmd[1:] if push.cmd[:1] == ["--"] else push.cmd
    if not cmd:
        push.say("pre-push: give the command after --")
        return 2
    refs = _push_refs(lines, push.env)
    if any(len(ref) != _PUSH_REF_FIELDS for ref in refs):
        push.say("pre-push refused: cannot read pushed refs; use Git's pre-push ref input or the hook runner's ref environment")
        return 1
    updates = [ref for ref in refs if not _push_deleted(ref[1])]
    if refs and not updates:
        push.say("pre-push: ref deletions only; no code to check")
        return 0
    try:
        problem = _push_commit_problem(push, updates)
    except OSError as err:
        problem = f"cannot inspect the pushed checkout: {err}; fix the Git invocation and retry the push"
    if problem:
        push.say(f"pre-push refused: {problem}")
        return 1
    return _push_checked(push, cmd)
