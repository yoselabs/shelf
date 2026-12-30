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


def _checkout_hint(local: str, sha: str) -> str:
    if local != "HEAD" and not local.startswith("refs/tags/"):
        return f"git switch -- {shlex.quote(local.removeprefix('refs/heads/'))}"
    destination = f"../gate-{sha[:12]}"
    return f"git worktree add --detach {shlex.quote(destination)} {shlex.quote(sha)} && cd -- {shlex.quote(destination)}"


def _push_ready(push: PrePush, refs: list[list[str]], head: str) -> str | None:
    needs_gate = False
    always: list[str] | None = None
    for local, sha, remote, _old in refs:
        key = commit_key(push.repo, push.env, sha, local)
        passed = bool(key) and push.receipts is not None and push.receipts.has(f"gate-{push.gate}", key)
        if sha == head:
            needs_gate = needs_gate or not passed
            continue
        checkout = _checkout_hint(local, sha)
        if not passed:
            return (
                f"unjudged branch {remote} at {sha} differs from HEAD; check out its commit and check it:\n"
                f"{checkout} && just check && git push origin HEAD:{shlex.quote(remote)}"
            )
        always = inputs.always_steps(push.repo) if always is None else always
        if always:
            return (
                f"branch {remote} at {sha} differs from HEAD; {', '.join(always)} read the checked-out folder "
                f"and cannot judge another commit. Check out that branch and push again:\n"
                f"{checkout} && git push origin HEAD:{shlex.quote(remote)}"
            )
    return (_push_checkout_problem(push) or "") if needs_gate else None


def _push_receipted(push: PrePush) -> int:
    always = inputs.always_steps(push.repo)
    if always:
        push.say(f"tree already passed `{push.gate}`; still running {', '.join(always)} (they read more than the tree)")
        steps = [sys.executable, "-m", "gate_runner", "steps", "--all", "--repo", str(push.repo), "--runner", push.runner, *always]
        return _exec(push, steps)
    push.say(f"tree already passed `{push.gate}`; not run again")
    return 0


def _is_branch(remote: str) -> bool:
    return remote.startswith("refs/heads/") or remote == "HEAD"


def _push_branches(push: PrePush, refs: list[list[str]]) -> int:
    cmd = push.cmd[1:] if push.cmd[:1] == ["--"] else push.cmd
    if not cmd:
        push.say("pre-push: give the command after --")
        return 2
    head = git_out(push.repo, push.env, "rev-parse", "HEAD")
    refs = refs or [["HEAD", head, "HEAD", ""]]
    refs = [
        [local, sha or git_out(push.repo, push.env, "rev-parse", local), remote, old] if _is_branch(remote) else ["HEAD", head, remote, old]
        for local, sha, remote, old in refs
    ]
    try:
        problem = _push_ready(push, refs, head) if head else "cannot resolve checked-out HEAD"
    except OSError as err:
        problem = f"cannot inspect the pushed checkout: {err}; fix the Git invocation and retry the push"
    if problem:
        push.say(f"pre-push refused: {problem}")
        return 1
    return _exec(push, cmd) if problem == "" else _push_receipted(push)


def run_pre_push(push: PrePush, stdin: TextIO) -> int:
    lines = "" if stdin.isatty() else stdin.read()
    if tags := tag_push.pushed_tags(lines, push.env):
        return tag_push.check_pushed_tags(push.repo, tags)
    refs = _push_refs(lines, push.env)
    if any(len(ref) != _PUSH_REF_FIELDS for ref in refs):
        push.say("pre-push refused: cannot read pushed refs; use Git's pre-push ref input or the hook runner's ref environment")
        return 1
    checked = [ref for ref in refs if not _push_deleted(ref[1]) and not ref[2].startswith("refs/dolt/")]
    return _push_branches(push, checked) if checked or not refs else 0
