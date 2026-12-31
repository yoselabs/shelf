from __future__ import annotations

import shutil
import tempfile
from contextlib import contextmanager
from pathlib import Path
from typing import TYPE_CHECKING

from stream_proc import capture

from gate_runner.receipts import execution_key

if TYPE_CHECKING:
    from collections.abc import Generator, Mapping

    from gate_runner.receipts import Receipts

START = "gate-green.start"
HELD = "held"
UNJUDGED = "gate-unjudged"
GIT_TIMEOUT = 600.0


def _git(repo: Path, env: Mapping[str, str], *args: str) -> str | None:
    try:
        done = capture(["git", *args], cwd=repo, env=env, timeout=GIT_TIMEOUT)
    except OSError:
        return None
    return done.text.strip() if done.exit == 0 else None


def git_out(repo: Path, env: Mapping[str, str], *args: str) -> str:
    return _git(repo, env, *args) or ""


def head_sha(repo: Path, env: Mapping[str, str]) -> str:
    return _git(repo, env, "rev-parse", "--short", "HEAD") or ""


def common_dir(repo: Path, env: Mapping[str, str]) -> Path | None:
    found = _git(repo, env, "rev-parse", "--path-format=absolute", "--git-common-dir")
    return Path(found) if found else None


def worktree_path(repo: Path, env: Mapping[str, str], name: str) -> Path | None:
    return _own_path(repo, env, name)


def branch(repo: Path, env: Mapping[str, str]) -> str:
    return _git(repo, env, "branch", "--show-current") or ""


def _own_path(repo: Path, env: Mapping[str, str], name: str) -> Path | None:
    found = _git(repo, env, "rev-parse", "--path-format=absolute", "--git-path", name)
    return Path(found) if found else None


def _base(repo: Path, env: Mapping[str, str]) -> str:
    return _git(repo, env, "merge-base", "HEAD", "@{upstream}") or "none"


@contextmanager
def _added_index(repo: Path, env: Mapping[str, str]) -> Generator[dict[str, str] | None]:
    index = _own_path(repo, env, "index")
    if index is None:
        yield None
        return
    with tempfile.TemporaryDirectory() as scratch:
        temp_index = Path(scratch) / "index"
        if index.is_file():
            shutil.copy2(index, temp_index)
        scratch_env = {**env, "GIT_INDEX_FILE": str(temp_index)}
        yield scratch_env if _git(repo, scratch_env, "add", "-A") is not None else None


def working_tree(repo: Path, env: Mapping[str, str]) -> str | None:
    with _added_index(repo, env) as scratch_env:
        return _git(repo, scratch_env, "write-tree") if scratch_env is not None else None


def working_files(repo: Path, env: Mapping[str, str]) -> dict[str, str] | None:
    with _added_index(repo, env) as scratch_env:
        if scratch_env is None:
            return None
        done = capture(["git", "ls-files", "-s", "-z"], cwd=repo, env=scratch_env, timeout=GIT_TIMEOUT)
    if done.exit != 0:
        return None
    files: dict[str, str] = {}
    for entry in done.text.split("\0"):
        meta, _, path = entry.partition("\t")
        if path:
            mode, blob, _stage = meta.split(" ")
            files[path] = f"{mode} {blob}"
    return files


def working_key(repo: Path, env: Mapping[str, str]) -> str | None:
    tree = working_tree(repo, env)
    return f"{tree} {_base(repo, env)} {execution_key(repo, env)}" if tree else None


def head_key(repo: Path, env: Mapping[str, str]) -> str | None:
    if _git(repo, env, "status", "--porcelain") != "":
        return None
    return commit_key(repo, env, "HEAD", "HEAD")


def commit_key(repo: Path, env: Mapping[str, str], sha: str, local: str) -> str | None:
    tree = _git(repo, env, "rev-parse", f"{sha}^{{tree}}")
    base = _git(repo, env, "merge-base", sha, f"{local.removeprefix('refs/heads/')}@{{upstream}}") or "none"
    return f"{tree} {base} {execution_key(repo, env)}" if tree else None


def _read_note(path: Path) -> str | None:
    try:
        return path.read_text(encoding="utf-8").strip()
    except FileNotFoundError:
        return None


class GateState:
    def __init__(self, repo: Path, receipts: Receipts, env: Mapping[str, str]) -> None:
        self._repo = repo
        self._receipts = receipts
        self._env = env

    def start(self) -> None:
        marker = _own_path(self._repo, self._env, UNJUDGED)
        if marker is not None:
            if marker.is_file():
                self._discard_pass()
            marker.unlink(missing_ok=True)
        path, key = _own_path(self._repo, self._env, START), working_key(self._repo, self._env)
        if path is None or key is None:
            return
        try:
            path.write_text(key + "\n")
        except OSError:
            path.unlink(missing_ok=True)

    def noted(self) -> str | None:
        path = _own_path(self._repo, self._env, START)
        return _read_note(path) if path is not None else None

    def holding(self, was: str | None) -> str | None:
        path = _own_path(self._repo, self._env, START) if was is not None and HELD not in was else None
        if path is None or _read_note(path) != was:
            return was
        key = working_key(self._repo, self._env)
        try:
            if key is None:
                path.unlink(missing_ok=True)
            else:
                path.write_text(f"{key}\n{HELD}\n")
        except OSError:
            path.unlink(missing_ok=True)
        return key

    def unjudged(self, reason: str) -> None:
        self._discard_pass()
        marker = _own_path(self._repo, self._env, UNJUDGED)
        if marker is None:
            return
        try:
            marker.write_text(reason + "\n")
        except OSError:
            start = _own_path(self._repo, self._env, START)
            if start is not None:
                start.unlink(missing_ok=True)

    def unjudged_reason(self) -> str | None:
        marker = _own_path(self._repo, self._env, UNJUDGED)
        return marker.read_text().strip() if marker is not None and marker.is_file() else None

    def _discard_pass(self) -> None:
        if key := working_key(self._repo, self._env):
            self._receipts.discard(key)

    def passed(self, gate: str) -> bool:
        begun = _own_path(self._repo, self._env, START)
        if self.unjudged_reason() is not None:
            self._discard_pass()
            if begun is not None:
                begun.unlink(missing_ok=True)
            return False
        if begun is None or not begun.is_file():
            return False
        noted = (begun.read_text().splitlines() or [""])[0].strip()
        begun.unlink(missing_ok=True)
        key = working_key(self._repo, self._env)
        if key is None or key != noted:
            return False
        try:
            self._receipts.record(f"gate-{gate}", key)
        except OSError:
            return False
        return True

    def green(self, gate: str) -> bool:
        if self.unjudged_reason() is not None:
            return False
        key = head_key(self._repo, self._env)
        if key is None:
            return False
        pushed = self._env.get("PRE_COMMIT_TO_REF", "")
        if pushed and pushed != _git(self._repo, self._env, "rev-parse", "HEAD"):
            return False
        return self._receipts.has(f"gate-{gate}", key)
