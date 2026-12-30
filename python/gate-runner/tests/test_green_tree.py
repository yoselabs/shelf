from __future__ import annotations

import subprocess
import sys
from typing import TYPE_CHECKING, Protocol

import pytest
from gate_runner import GateState, Receipts

from .cli_support import run_gate_cli

if TYPE_CHECKING:
    from pathlib import Path


class Git(Protocol):
    root: Path
    env: dict[str, str]

    def git(self, *args: str) -> str: ...

    def write(self, rel: str, text: str) -> None: ...

    def commit(self, message: str = "c") -> None: ...


def _gate(repo: Git, verb: list[str], tmp_path: Path) -> subprocess.CompletedProcess[str]:
    env = {**repo.env, "GATE_LEASE_ROOT": str(tmp_path / "leases"), "GATE_LOG_ROOT": str(tmp_path / "logs")}
    return run_gate_cli(verb, cwd=repo.root, env=env)


@pytest.fixture
def runner(tmp_path: Path) -> Path:
    script = tmp_path / "step.sh"
    script.write_text(f'#!/bin/sh\necho "$1" >> "{tmp_path / "ran.log"}"\n')
    script.chmod(0o755)
    return script


def _ran(tmp_path: Path) -> list[str]:
    log = tmp_path / "ran.log"
    return log.read_text().split() if log.exists() else []


def _steps(repo: Git, runner: Path, tmp_path: Path, *extra: str) -> subprocess.CompletedProcess[str]:
    return _gate(repo, ["steps", "--repo", str(repo.root), "--runner", str(runner), *extra, "lint", "test"], tmp_path)


def _pass(repo: Git, tmp_path: Path) -> None:
    for verb in (["start"], ["passed", "--gate", "check"]):
        _gate(repo, [*verb[:1], "--repo", str(repo.root), *verb[1:]], tmp_path)


def test_a_second_gate_on_a_tree_that_passed_starts_no_step(repo: Git, runner: Path, tmp_path: Path) -> None:
    _pass(repo, tmp_path)
    done = _steps(repo, runner, tmp_path)
    assert (done.returncode, _ran(tmp_path)) == (0, [])
    assert "already passed `check`" in done.stderr


def test_a_tree_gated_dirty_and_then_committed_is_the_same_tree(repo: Git, runner: Path, tmp_path: Path) -> None:
    repo.write("app.py", "x = 2\n")
    _pass(repo, tmp_path)
    repo.commit("the change")
    assert (_steps(repo, runner, tmp_path).returncode, _ran(tmp_path)) == (0, [])


def test_an_edited_tree_has_no_receipt_and_gets_the_full_gate(repo: Git, runner: Path, tmp_path: Path) -> None:
    _pass(repo, tmp_path)
    repo.write("app.py", "x = 3\n")
    assert (_steps(repo, runner, tmp_path).returncode, sorted(_ran(tmp_path))) == (0, ["lint", "test"])


def test_the_release_gate_runs_every_step_whatever_the_receipt_says(repo: Git, runner: Path, tmp_path: Path) -> None:
    _pass(repo, tmp_path)
    assert (_steps(repo, runner, tmp_path, "--all").returncode, sorted(_ran(tmp_path))) == (0, ["lint", "test"])


def test_a_step_that_reads_more_than_the_tree_still_runs_on_a_green_tree(repo: Git, runner: Path, tmp_path: Path) -> None:
    repo.write(".config/gate-inputs.toml", '[wide]\ntest = "change-set: reads the commits since the base"\n')
    repo.commit("inputs")
    _pass(repo, tmp_path)
    assert (_steps(repo, runner, tmp_path).returncode, _ran(tmp_path)) == (0, ["test"])


def _invoke_push(repo: Git, refs: str = "", **env: str) -> subprocess.CompletedProcess[str]:
    command = [sys.executable, "-m", "gate_runner", "pre-push", "--repo", str(repo.root)]
    command += ["--", sys.executable, "-c", "print('gate ran'); raise SystemExit(9)"]
    return subprocess.run(command, cwd=repo.root, env={**repo.env, **env}, input=refs, capture_output=True, text=True, check=False)


def _branch_update(repo: Git, revision: str = "HEAD", target: str = "main") -> str:
    return f"{revision} {repo.git('rev-parse', revision)} refs/heads/{target} {'0' * 40}\n"


def _push_receipt(repo: Git) -> None:
    state = GateState(repo.root, Receipts(repo.root / ".git" / "gate-receipts.json"), repo.env)
    state.start()
    assert state.passed("check")


@pytest.mark.parametrize("receipt", [False, True])
def test_push_refuses_a_forgotten_import_even_if_the_working_tree_passed(repo: Git, *, receipt: bool) -> None:
    repo.write("helper.py", "y = 2\n")
    repo.write("app.py", "from helper import y\n")
    repo.git("commit", "-qam", "forgot helper")
    if receipt:
        _push_receipt(repo)
    pushed = _invoke_push(repo, _branch_update(repo))
    assert (pushed.returncode, pushed.stdout) == (1, "")
    assert "helper.py" in pushed.stderr
    assert "untracked" in pushed.stderr
    assert "irrelevant" in pushed.stderr
    assert "commit" in pushed.stderr


@pytest.mark.parametrize("change", ["modified", "staged", "deleted", "staged-deletion", "added", "renamed", "untracked"])
def test_push_names_each_kind_of_checkout_difference(repo: Git, change: str) -> None:
    if change in {"modified", "staged"}:
        repo.write("app.py", "x = 2\n")
        if change == "staged":
            repo.git("add", "app.py")
    elif change in {"deleted", "staged-deletion"}:
        (repo.root / "app.py").unlink()
        if change == "staged-deletion":
            repo.git("add", "-u")
    elif change == "renamed":
        repo.git("mv", "app.py", "renamed.py")
    else:
        repo.write("space and\nnewline.py", "y = 1\n")
        if change == "added":
            repo.git("add", "-A")
    pushed = _invoke_push(repo)
    assert (pushed.returncode, pushed.stdout) == (1, "")
    assert ("app.py" if change not in {"added", "untracked"} else "space and\\nnewline.py") in pushed.stderr
    if change == "renamed":
        assert "renamed.py" in pushed.stderr
    assert "commit" in pushed.stderr


@pytest.mark.parametrize("receipt", [False, True])
@pytest.mark.parametrize("transport", ["stdin", "prek"])
def test_push_refuses_a_branch_commit_other_than_head(repo: Git, transport: str, *, receipt: bool) -> None:
    old = repo.git("rev-parse", "HEAD")
    repo.write("app.py", "x = 2\n")
    repo.commit()
    if receipt:
        _push_receipt(repo)
    if transport == "stdin":
        pushed = _invoke_push(repo, f"refs/heads/old {old} refs/heads/old {'0' * 40}\n")
    else:
        pushed = _invoke_push(repo, PRE_COMMIT_LOCAL_BRANCH="old", PRE_COMMIT_REMOTE_BRANCH="old", PRE_COMMIT_TO_REF=old)
    assert (pushed.returncode, pushed.stdout) == (1, "")
    assert old in pushed.stderr
    assert "old" in pushed.stderr
    assert "HEAD" in pushed.stderr
    assert "check out" in pushed.stderr


def test_every_branch_in_a_push_must_match_head(repo: Git) -> None:
    old = repo.git("rev-parse", "HEAD")
    repo.write("app.py", "x = 2\n")
    repo.commit()
    pushed = _invoke_push(repo, _branch_update(repo) + f"old {old} refs/heads/old {'0' * 40}\n")
    assert (pushed.returncode, pushed.stdout) == (1, "")
    assert "refs/heads/old" in pushed.stderr


def test_a_staged_change_is_refused_even_when_disk_content_matches_head(repo: Git) -> None:
    original = (repo.root / "app.py").read_text()
    repo.write("app.py", "x = 2\n")
    repo.git("add", "app.py")
    repo.write("app.py", original)
    pushed = _invoke_push(repo, _branch_update(repo))
    assert (pushed.returncode, pushed.stdout) == (1, "")
    assert "app.py" in pushed.stderr


def test_untracked_files_are_refused_even_when_git_config_hides_them(repo: Git) -> None:
    repo.git("config", "status.showUntrackedFiles", "no")
    repo.write("helper.py", "y = 2\n")
    pushed = _invoke_push(repo)
    assert (pushed.returncode, pushed.stdout) == (1, "")
    assert "helper.py" in pushed.stderr


@pytest.mark.parametrize("refs", ["none", "head", "several", "mixed", "prek", "prek-full"])
@pytest.mark.parametrize("receipt", [False, True])
@pytest.mark.parametrize("upstream", [False, True])
def test_clean_head_is_allowed_with_or_without_ref_metadata(repo: Git, refs: str, *, receipt: bool, upstream: bool) -> None:
    if upstream:
        repo.git("branch", "base")
        repo.git("branch", "--set-upstream-to=base", "main")
    if receipt:
        _push_receipt(repo)
    lines = ""
    env: dict[str, str] = {}
    if refs == "head":
        lines = _branch_update(repo)
    elif refs == "several":
        lines = _branch_update(repo) + _branch_update(repo, target="alias")
    elif refs == "mixed":
        lines = _branch_update(repo) + f"refs/tags/v1 {repo.git('rev-parse', 'HEAD')} refs/tags/v1 {'0' * 40}\n"
    elif refs in {"prek", "prek-full"}:
        env = {
            "PRE_COMMIT_LOCAL_BRANCH": "refs/heads/main" if refs == "prek-full" else "main",
            "PRE_COMMIT_REMOTE_BRANCH": "main",
            "PRE_COMMIT_TO_REF": repo.git("rev-parse", "HEAD"),
        }
    pushed = _invoke_push(repo, lines, **env)
    assert (pushed.returncode, pushed.stdout) == ((0, "") if receipt else (9, "gate ran\n"))


def test_ignored_tool_output_does_not_refuse_a_push(repo: Git) -> None:
    repo.write(".gitignore", ".beads/backup/\n.beads/push-state.json\n.config/blueprint/reports/\n")
    repo.write(".beads/config.yaml", "export.auto: false\n")
    repo.commit()
    _push_receipt(repo)
    repo.write(".beads/backup/issues.jsonl", "{}\n")
    repo.write(".beads/push-state.json", "{}\n")
    repo.write(".config/blueprint/reports/latest.json", "{}\n")
    pushed = _invoke_push(repo, _branch_update(repo))
    assert (pushed.returncode, pushed.stdout) == (0, "")


def test_tracked_beads_configuration_is_not_exempt(repo: Git) -> None:
    repo.write(".beads/config.yaml", "export.auto: false\n")
    repo.commit()
    repo.write(".beads/config.yaml", "export.auto: true\n")
    pushed = _invoke_push(repo)
    assert (pushed.returncode, pushed.stdout) == (1, "")
    assert ".beads/config.yaml" in pushed.stderr


@pytest.mark.parametrize("transport", ["stdin", "prek"])
def test_tag_only_push_preserves_the_tag_checker_on_a_dirty_checkout(repo: Git, transport: str) -> None:
    repo.write("tools/tag_check/tag_check.py", "raise SystemExit(7)\n")
    repo.write("forgotten.py", "x = 1\n")
    sha = repo.git("rev-parse", "HEAD")
    if transport == "stdin":
        pushed = _invoke_push(repo, f"refs/tags/v1 {sha} refs/tags/v1 {'0' * 40}\n")
    else:
        pushed = _invoke_push(repo, PRE_COMMIT_LOCAL_BRANCH="refs/tags/v1", PRE_COMMIT_REMOTE_BRANCH="refs/tags/v1", PRE_COMMIT_TO_REF=sha)
    assert (pushed.returncode, pushed.stdout) == (7, "")


def test_tag_only_push_without_a_tag_checker_remains_allowed(repo: Git) -> None:
    repo.write("forgotten.py", "x = 1\n")
    pushed = _invoke_push(repo, f"refs/tags/v1 {repo.git('rev-parse', 'HEAD')} refs/tags/v1 {'0' * 40}\n")
    assert (pushed.returncode, pushed.stdout) == (0, "")


@pytest.mark.parametrize("transport", ["stdin", "prek"])
def test_branch_deletion_checks_no_code_on_a_dirty_checkout(repo: Git, transport: str) -> None:
    repo.write("forgotten.py", "x = 1\n")
    if transport == "stdin":
        pushed = _invoke_push(repo, f"(delete) {'0' * 40} refs/heads/old {repo.git('rev-parse', 'HEAD')}\n")
    else:
        pushed = _invoke_push(repo, PRE_COMMIT_LOCAL_BRANCH="(delete)", PRE_COMMIT_REMOTE_BRANCH="old", PRE_COMMIT_TO_REF="0" * 40)
    assert (pushed.returncode, pushed.stdout) == (0, "")


def test_deletion_beside_a_branch_update_does_not_skip_the_guard(repo: Git) -> None:
    repo.write("forgotten.py", "x = 1\n")
    deleted = f"(delete) {'0' * 40} refs/heads/old {repo.git('rev-parse', 'HEAD')}\n"
    pushed = _invoke_push(repo, deleted + _branch_update(repo))
    assert (pushed.returncode, pushed.stdout) == (1, "")
    assert "forgotten.py" in pushed.stderr


@pytest.mark.parametrize("change", ["clean", "modified", "untracked", "commit"])
def test_submodule_content_is_checked_even_when_git_config_ignores_it(repo: Git, gate_repo_seed: Path, change: str) -> None:
    repo.git("-c", "protocol.file.allow=always", "submodule", "add", str(gate_repo_seed), "vendor")
    repo.commit()
    if change == "clean":
        _push_receipt(repo)
    repo.git("config", "submodule.vendor.ignore", "all")
    repo.git("config", "diff.ignoreSubmodules", "all")
    if change in {"modified", "commit"}:
        repo.write("vendor/app.py", "x = 2\n")
        if change == "commit":
            repo.git("-C", "vendor", "commit", "-qam", "new submodule head")
    elif change == "untracked":
        repo.write("vendor/helper.py", "y = 2\n")
    pushed = _invoke_push(repo, _branch_update(repo))
    assert (pushed.returncode, pushed.stdout) == ((0, "") if change == "clean" else (1, ""))
    if change != "clean":
        assert "vendor" in pushed.stderr


def test_git_failure_refuses_instead_of_running_the_gate(repo: Git) -> None:
    repo.write(".git/index", "invalid index\n")
    pushed = _invoke_push(repo)
    assert (pushed.returncode, pushed.stdout) == (1, "")
    assert "cannot" in pushed.stderr


def test_malformed_refs_refuse_instead_of_running_the_gate(repo: Git) -> None:
    pushed = _invoke_push(repo, "refs/heads/main missing-fields\n")
    assert (pushed.returncode, pushed.stdout) == (1, "")
    assert "refs" in pushed.stderr


def _ref_push(repo: Git, local: str, remote: str, transport: str, sha: str) -> subprocess.CompletedProcess[str]:
    if transport == "stdin":
        return _invoke_push(repo, f"{local} {sha} {remote} {'0' * 40}\n")
    return _invoke_push(repo, PRE_COMMIT_LOCAL_BRANCH=local, PRE_COMMIT_REMOTE_BRANCH=remote, PRE_COMMIT_TO_REF=sha)


@pytest.mark.parametrize("remote", ["refs/notes/commits", "refs/custom/data", "refs/for/main", "refs/tags/v1", "refs/dolt/data"])
@pytest.mark.parametrize("object_is_head", [True, False])
@pytest.mark.parametrize("transport", ["stdin", "prek"])
def test_other_refs_get_the_gate_on_head_whatever_their_object(repo: Git, remote: str, transport: str, *, object_is_head: bool) -> None:
    other = repo.git("rev-parse", "HEAD")
    repo.write("app.py", "x = 2\n")
    repo.commit()
    sha = repo.git("rev-parse", "HEAD") if object_is_head else other
    pushed = _ref_push(repo, "HEAD" if "tags" in remote else remote, remote, transport, sha)
    assert (pushed.returncode, pushed.stdout) == (9, "gate ran\n")


@pytest.mark.parametrize("remote", ["refs/notes/commits", "refs/dolt/data"])
def test_other_refs_use_the_receipt_of_head_even_on_a_dirty_checkout(repo: Git, remote: str) -> None:
    other = repo.git("rev-parse", "HEAD")
    _push_receipt(repo)
    repo.write("helper.py", "untracked\n")
    dirty = _ref_push(repo, remote, remote, "stdin", other)
    assert (dirty.returncode, dirty.stdout) == (0, "")


@pytest.mark.parametrize("remote", ["refs/notes/commits", "refs/dolt/data"])
@pytest.mark.parametrize("transport", ["stdin", "prek"])
def test_other_refs_without_a_receipt_refuse_a_dirty_checkout(repo: Git, remote: str, transport: str) -> None:
    repo.write("helper.py", "untracked\n")
    pushed = _ref_push(repo, remote, remote, transport, repo.git("rev-parse", "HEAD"))
    assert (pushed.returncode, pushed.stdout) == (1, "")
    assert "helper.py" in pushed.stderr


def test_a_head_ref_to_a_tag_name_is_gated_not_passed(repo: Git) -> None:
    sha = repo.git("rev-parse", "HEAD")
    pushed = _invoke_push(repo, f"HEAD {sha} refs/tags/x {'0' * 40}\nrefs/heads/main {sha} refs/heads/main {'0' * 40}\n")
    assert (pushed.returncode, pushed.stdout) == (9, "gate ran\n")


def test_a_lone_tag_push_uses_the_tag_checker_not_the_gate(repo: Git) -> None:
    repo.write("tools/tag_check/tag_check.py", "raise SystemExit(7)\n")
    sha = repo.git("rev-parse", "HEAD")
    assert _invoke_push(repo, f"refs/tags/v1 {sha} refs/tags/v1 {'0' * 40}\n").returncode == 7


@pytest.mark.parametrize("beside", ["dolt", "deletion"])
def test_tags_mixed_with_dolt_refs_or_deletions_still_run_the_gate(repo: Git, beside: str) -> None:
    sha = repo.git("rev-parse", "HEAD")
    refs = f"refs/tags/v1 {sha} refs/tags/v1 {'0' * 40}\n"
    refs += f"refs/dolt/data {sha} refs/dolt/data {'0' * 40}\n" if beside == "dolt" else f"(delete) {'0' * 40} refs/heads/old {sha}\n"
    pushed = _invoke_push(repo, refs)
    assert (pushed.returncode, pushed.stdout) == (9, "gate ran\n")


def test_deletion_beside_a_dolt_update_does_not_skip_the_guard(repo: Git) -> None:
    repo.write("helper.py", "untracked\n")
    sha = repo.git("rev-parse", "HEAD")
    refs = f"refs/dolt/data {sha} refs/dolt/data {'0' * 40}\n(delete) {'0' * 40} refs/heads/old {sha}\n"
    pushed = _invoke_push(repo, refs)
    assert (pushed.returncode, pushed.stdout) == (1, "")
    assert "helper.py" in pushed.stderr


@pytest.mark.parametrize("checkout", ["head", "other"])
def test_a_receipted_commit_passes_with_a_dirty_checkout(repo: Git, checkout: str) -> None:
    _push_receipt(repo)
    sha = repo.git("rev-parse", "HEAD")
    if checkout == "other":
        repo.write("app.py", "x = 2\n")
        repo.commit()
    repo.write("helper.py", "untracked\n")
    repo.write("app.py", "dirty\n")
    pushed = _invoke_push(repo, f"refs/heads/main {sha} refs/heads/main {'0' * 40}\n")
    assert (pushed.returncode, pushed.stdout) == (0, "")


def test_dirty_refusal_quotes_exact_commands(repo: Git) -> None:
    repo.write("a b.py", "untracked\n")
    pushed = _invoke_push(repo)
    assert "git add -- 'a b.py' && git commit" in pushed.stderr
    assert "mv -- 'a b.py' /tmp/" in pushed.stderr
    assert "just check" in pushed.stderr


def test_receipted_nonhead_branch_is_refused_when_always_steps_exist(repo: Git) -> None:
    repo.write(".config/gate-inputs.toml", '[wide]\nsecrets = "change-set: checks commits"\n')
    repo.commit()
    _push_receipt(repo)
    sha = repo.git("rev-parse", "HEAD")
    repo.write("app.py", "x = 2\n")
    repo.commit()
    pushed = _invoke_push(repo, f"refs/heads/main {sha} refs/heads/main {'0' * 40}\n")
    assert (pushed.returncode, pushed.stdout) == (1, "")
    assert "secrets" in pushed.stderr
    assert "Check out" in pushed.stderr
    assert "push again" in pushed.stderr


def test_receipted_nonhead_branch_passes_when_no_always_steps_exist(repo: Git) -> None:
    _push_receipt(repo)
    sha = repo.git("rev-parse", "HEAD")
    repo.write("app.py", "x = 2\n")
    repo.commit()
    pushed = _invoke_push(repo, f"refs/heads/main {sha} refs/heads/main {'0' * 40}\n")
    assert (pushed.returncode, pushed.stdout) == (0, "")
