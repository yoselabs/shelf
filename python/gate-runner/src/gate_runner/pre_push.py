from __future__ import annotations

import os
import shlex
import sys
from typing import TYPE_CHECKING, NamedTuple, TextIO

from stream_proc import capture

from gate_runner import inputs, tag_push
from gate_runner.state import GIT_TIMEOUT, commit_key, git_out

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
    if not refs and ("PRE_COMMIT_TO_REF" in env or "PRE_COMMIT_REMOTE_BRANCH" in env):
        refs = [
            [env.get("PRE_COMMIT_LOCAL_BRANCH", "HEAD"), env.get("PRE_COMMIT_TO_REF", ""), env.get("PRE_COMMIT_REMOTE_BRANCH", "HEAD"), ""]
        ]
        remote = refs[0][2]
        if remote != "HEAD" and not remote.startswith("refs/"):
            refs[0][2] = f"refs/heads/{remote}"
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
    changed: list[str] = []
    untracked: list[str] = []
    for entry in entries:
        if not entry:
            continue
        status, path = entry[:2], entry[3:]
        paths.append(f"  {status} {path!r}")
        changed.append(path)
        if status == "??":
            untracked.append(path)
        if "R" in status or "C" in status:
            source = next(entries)
            changed.append(source)
            paths.append(f"     from {source!r}")
    commands = f"git add -- {shlex.join(changed)} && git commit\n"
    if untracked:
        commands += f"mv -- {shlex.join(untracked)} /tmp/\n"
    return (
        "checkout differs from the commit being pushed:\n"
        + "\n".join(paths)
        + "\nCommit intended changes, or move untracked files outside the checkout:\n"
        + commands
        + "Or add disposable output patterns to .gitignore. Untracked files cannot be distinguished from irrelevant files.\n"
        + "For submodules, commit changes there first and record their commit in the parent.\nThen run: just check && git push"
    )


def _push_ready(push: PrePush, refs: list[list[str]], head: str) -> str | None:
    needs_gate = False
    for local, sha, remote, _old in refs:
        key = commit_key(push.repo, push.env, sha, local)
        if key and push.receipts is not None and push.receipts.has(f"gate-{push.gate}", key):
            continue
        if sha != head:
            destination = f"../gate-{sha[:12]}"
            checkout = (
                f"git switch -- {shlex.quote(local.removeprefix('refs/heads/'))}"
                if local != "HEAD" and not local.startswith("refs/tags/")
                else f"git worktree add --detach {shlex.quote(destination)} {shlex.quote(sha)} && cd -- {shlex.quote(destination)}"
            )
            return (
                f"unjudged branch {remote} at {sha} differs from HEAD; check out its commit and check it:\n"
                f"{checkout} && just check && git push origin HEAD:{shlex.quote(remote)}"
            )
        needs_gate = True
    return (_push_checkout_problem(push) or "") if needs_gate else None


def _push_receipted(push: PrePush, refs: list[list[str]], head: str) -> int:
    if any(ref[1] != head for ref in refs):
        push.say("pushed commits already passed; always steps not rerun for non-HEAD commits (wrong checkout)")
        return 0
    always = inputs.always_steps(push.repo)
    if always:
        push.say(f"tree already passed `{push.gate}`; still running {', '.join(always)} (they read more than the tree)")
        steps = [sys.executable, "-m", "gate_runner", "steps", "--all", "--repo", str(push.repo), "--runner", push.runner, *always]
        return _exec(push, steps)
    push.say(f"tree already passed `{push.gate}`; not run again")
    return 0


def _push_branches(push: PrePush, refs: list[list[str]]) -> int:
    cmd = push.cmd[1:] if push.cmd[:1] == ["--"] else push.cmd
    if not cmd:
        push.say("pre-push: give the command after --")
        return 2
    head = git_out(push.repo, push.env, "rev-parse", "HEAD")
    refs = refs or [["HEAD", head, "HEAD", ""]]
    refs = [[local, sha or git_out(push.repo, push.env, "rev-parse", local), remote, old] for local, sha, remote, old in refs]
    try:
        problem = _push_ready(push, refs, head) if head else "cannot resolve checked-out HEAD"
    except OSError as err:
        problem = f"cannot inspect the pushed checkout: {err}; fix the Git invocation and retry the push"
    if problem:
        push.say(f"pre-push refused: {problem}")
        return 1
    return _exec(push, cmd) if problem == "" else _push_receipted(push, refs, head)


def run_pre_push(push: PrePush, stdin: TextIO) -> int:
    refs = _push_refs("" if stdin.isatty() else stdin.read(), push.env)
    if any(len(ref) != _PUSH_REF_FIELDS for ref in refs):
        push.say("pre-push refused: cannot read pushed refs; use Git's pre-push ref input or the hook runner's ref environment")
        return 1
    updates = [ref for ref in refs if not _push_deleted(ref[1])]
    branches = [ref for ref in updates if ref[2].startswith("refs/heads/") or ref[2] == "HEAD"]
    if branches or not refs:
        return _push_branches(push, branches)
    tags = [ref[0].removeprefix("refs/tags/") for ref in updates if ref[2].startswith("refs/tags/")]
    return tag_push.check_pushed_tags(push.repo, tags) if tags else 0
