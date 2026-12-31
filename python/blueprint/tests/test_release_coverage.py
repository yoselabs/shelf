from __future__ import annotations

import json
import subprocess
import sys
from importlib import metadata
from pathlib import Path
from typing import TYPE_CHECKING

import pytest
from blueprint.release_coverage import ReleaseCoverage

from blueprint import gate_test, release_coverage

if TYPE_CHECKING:
    from collections.abc import Callable

    from blueprint.gate_test import Execute
    from blueprint.testing import Repo


def test_coverage_and_retry_data_belong_to_one_commit(tmp_path: Path) -> None:
    first = ReleaseCoverage.open(tmp_path, "a", 80)
    first.coverage.write_text("hits")
    first.receipts.write_text('{"receipts": {"suite": ["key"]}}')
    again = ReleaseCoverage.open(tmp_path, "a", 80)
    changed = ReleaseCoverage.open(tmp_path, "b", 80)
    assert again.coverage == first.coverage
    assert again.coverage.read_text() == "hits"
    assert changed.coverage != first.coverage
    assert not changed.coverage.exists()
    assert json.loads(changed.receipts.read_text()) == {}


def test_cross_commit_reuse_requires_a_full_floor_pass(tmp_path: Path) -> None:
    first = ReleaseCoverage.open(tmp_path, "a", 80)
    first.coverage.write_text("hits")
    first.receipts.write_text('{"receipts": {"suite": ["key"]}}')
    first.finish(1)
    assert json.loads(ReleaseCoverage.open(tmp_path, "b", 80).receipts.read_text()) == {}
    first.finish(0)
    changed = ReleaseCoverage.open(tmp_path, "c", 80)
    assert changed.inherited
    assert json.loads(changed.receipts.read_text())["receipts"] == {"suite": ["key"]}
    assert not changed.judge("suite\tkey\n")
    assert changed.judge("suite\tother-key\n")
    assert (tmp_path / "full-pass.json").is_file()


def test_lost_coverage_discards_same_commit_receipts_and_retry(tmp_path: Path) -> None:
    first = ReleaseCoverage.open(tmp_path, "a", 80)
    first.receipts.write_text('{"receipts": {"suite": ["key"]}}')
    first.retry.write_text('{"suite": ["test_a.py::test_bad"]}')
    again = ReleaseCoverage.open(tmp_path, "a", 80)
    assert json.loads(again.receipts.read_text()) == {}
    assert not again.retry.exists()


def test_returning_to_an_older_commit_cannot_revive_its_failed_nodes(tmp_path: Path) -> None:
    first = ReleaseCoverage.open(tmp_path, "a", None)
    first.retry.write_text('{"suite": ["test_a.py::test_bad"]}')
    ReleaseCoverage.open(tmp_path, "b", None)
    again = ReleaseCoverage.open(tmp_path, "a", None)
    assert not again.retry.exists()


def test_an_invalid_or_lower_floor_record_cannot_authorize_reuse(tmp_path: Path) -> None:
    first = ReleaseCoverage.open(tmp_path, "a", 80)
    first.coverage.write_text("hits")
    first.receipts.write_text('{"receipts": {"suite": ["key"]}}')
    first.finish(0)
    assert not ReleaseCoverage.open(tmp_path, "b", 90).inherited
    (tmp_path / "full-pass.json").write_text("{")
    with pytest.raises(json.JSONDecodeError):
        ReleaseCoverage.open(tmp_path, "c", 80)
    assert not (tmp_path / "c" / "receipts.json").exists()


_WORKSPACE = '[project]\nname = "x"\n'


@pytest.mark.parametrize(
    "proof",
    [
        (" M tracked.py\n?? new.py\n" + "".join(f"?? extra-{n}.py\n" for n in range(20)), "a", "", "tracked.py"),
        ("", "b", "", "HEAD moved"),
        ("", "a", "status", "git status --porcelain --untracked-files=normal failed"),
        ("", "a", "rev-parse", "git rev-parse HEAD failed"),
    ],
)
def test_release_refusal_explains_the_failed_clean_head_proof(
    repo: Repo, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str], proof: tuple[str, str, str, str]
) -> None:
    status, after, failure, expected = proof
    heads = iter(["a", after])

    def git(args: list[str], **_kwargs: object) -> subprocess.CompletedProcess[str]:
        output = status if args[1] == "status" else next(heads)
        return subprocess.CompletedProcess(args, int(args[1] == failure), output, "git failed" if failure else "")

    monkeypatch.setattr(subprocess, "run", git)
    assert release_coverage.for_chain(repo.root, "blueprint-v0.57.0", None, repo.env) is None
    message = capsys.readouterr().out
    assert "clean HEAD not proven" in message
    assert expected in message
    if status:
        assert "new.py" in message
        assert "extra-19.py" not in message
        assert "more" in message
        assert len(message) < 1000
    assert not (repo.root / ".blueprint-replay").exists()


def _release_plan_execution(seen: list[tuple[list[str], str | None]]) -> Execute:
    def execute(cmd: list[str], *, cwd: Path, stdin: str | None, env: dict[str, str]) -> tuple[int, str]:
        seen.append((cmd, stdin))
        return 0, "packages/a/tests\tk1\n" if stdin is None else ""

    return execute


def _release_git_files(repo: Repo, monkeypatch: pytest.MonkeyPatch) -> Path:
    head = repo.write("release-head", "a" * 40)
    repo.write_executable(
        str(repo.bin_dir / "git"),
        '#!/bin/sh\ncase "$1" in\n'
        f'rev-parse) if [ "$2" = HEAD ]; then cat "{head}"; else echo .git; fi;;\n'
        f'status) cat "{repo.root / "release-status"}";;\nesac\n',
    )
    repo.write("release-status", "")
    monkeypatch.setenv("PATH", repo.env["PATH"])
    return head


def test_release_retries_keep_planner_keys_and_coverage_in_their_own_chain(repo: Repo, monkeypatch: pytest.MonkeyPatch) -> None:
    _release_git_files(repo, monkeypatch)
    repo.write("packages/a/pyproject.toml", _WORKSPACE)
    repo.write("pyproject.toml", _WORKSPACE + "[tool.blueprint.test]\nfloor = 80\n")
    env = {**repo.env, "BLUEPRINT_RELEASE_CHAIN": "blueprint-v0.51.0"}
    seen: list[tuple[list[str], str | None, dict[str, str]]] = []

    def execute(cmd: list[str], *, cwd: Path, stdin: str | None, env: dict[str, str]) -> tuple[int, str]:
        seen.append((cmd, stdin, env))
        if stdin is None:
            return 0, "tests\t\npackages/a/tests\tk1\n"
        if "gate_runner" in cmd:
            Path(env["COVERAGE_FILE"]).write_text("kept", encoding="utf-8")
            return 1, ""
        return 0, ""

    for _ in range(2):
        assert gate_test.run(repo.root, env=env, receipts=repo.root / "everyday.json", lease_root=None, whole=True, execute=execute) == 1
    runs = [(cmd, plan, child) for cmd, plan, child in seen if "gate_runner" in cmd]
    assert len(runs) == 2
    for cmd, plan, child in runs:
        assert plan is not None
        assert plan.splitlines()[0] == "tests\t"
        assert plan.splitlines()[1].startswith("packages/a/tests\tk1-")
        receipt = Path(cmd[cmd.index("--receipts") + 1])
        assert receipt.is_relative_to(repo.root / ".blueprint-replay" / "blueprint-v0.51.0")
        assert Path(child["COVERAGE_FILE"]).parent == receipt.parent
        assert child["GATE_TEST_BUDGET"] == "strict"
        assert "--cov-append" in " ".join(cmd)
    assert runs[0][2]["COVERAGE_FILE"] == runs[1][2]["COVERAGE_FILE"]
    assert Path(runs[0][2]["COVERAGE_FILE"]).read_text(encoding="utf-8") == "kept"


def test_overload_does_not_judge_the_floor_or_seal_a_release_pass(repo: Repo, monkeypatch: pytest.MonkeyPatch) -> None:
    _release_git_files(repo, monkeypatch)
    repo.write("packages/a/pyproject.toml", _WORKSPACE)
    repo.write("pyproject.toml", _WORKSPACE + "[tool.blueprint.test]\nfloor = 80\n")
    signal = repo.root / "unjudged"
    env = {**repo.env, "BLUEPRINT_RELEASE_CHAIN": "blueprint-v0.51.0", "GATE_RUNNER_UNJUDGED": str(signal)}
    receipts: list[Path] = []

    def execute(cmd: list[str], *, cwd: Path, stdin: str | None, env: dict[str, str]) -> tuple[int, str]:
        if stdin is None:
            return 0, "packages/a/tests\tk1\n"
        assert "gate_runner" in cmd
        receipt = Path(cmd[cmd.index("--receipts") + 1])
        receipt.write_text("{}", encoding="utf-8")
        receipts.append(receipt)
        Path(env["COVERAGE_FILE"]).write_text("data", encoding="utf-8")
        Path(env["GATE_RUNNER_UNJUDGED"]).write_text("not judged: machine overloaded", encoding="utf-8")
        return 0, ""

    assert gate_test.run(repo.root, env=env, receipts=None, lease_root=None, whole=True, execute=execute) == 0
    assert signal.read_text() == "not judged: machine overloaded\n"
    assert json.loads(receipts[0].read_text()) == {}
    assert not (receipts[0].parent.parent / "full-pass.json").exists()


@pytest.fixture
def release_receipt_attempt(repo: Repo, monkeypatch: pytest.MonkeyPatch) -> tuple[dict[str, str], Callable[[], Path]]:
    _release_git_files(repo, monkeypatch)
    repo.write("packages/a/pyproject.toml", _WORKSPACE)
    repo.write("pyproject.toml", _WORKSPACE + "[tool.blueprint.test]\nfloor = 80\n")
    env = {**repo.env, "BLUEPRINT_RELEASE_CHAIN": "blueprint-v0.51.0"}
    receipts: list[Path] = []

    def execute(cmd: list[str], *, cwd: Path, stdin: str | None, env: dict[str, str]) -> tuple[int, str]:
        if stdin is None:
            return 0, "packages/a/tests\tk1\n"
        if "gate_runner" in cmd:
            receipt = Path(cmd[cmd.index("--receipts") + 1])
            assert not receipt.exists() or json.loads(receipt.read_text(encoding="utf-8")) == {}
            receipt.write_text("{}", encoding="utf-8")
            Path(env["COVERAGE_FILE"]).write_text("data", encoding="utf-8")
            receipts.append(receipt)
        return 0, ""

    def attempt() -> Path:
        assert gate_test.run(repo.root, env=env, receipts=None, lease_root=None, whole=True, execute=execute) == 0
        return receipts[-1]

    return env, attempt


@pytest.mark.parametrize("change", ["version", "python", "tool", "plugins"])
def test_release_receipts_cannot_outlive_their_runtime(
    release_receipt_attempt: tuple[dict[str, str], Callable[[], Path]], monkeypatch: pytest.MonkeyPatch, change: str
) -> None:
    env, attempt = release_receipt_attempt
    first = attempt()
    if change == "version":
        env["BLUEPRINT_RELEASE_CHAIN"] = "blueprint-v0.52.0"
    elif change == "python":
        monkeypatch.setattr(sys, "version", "changed")
    elif change == "tool":

        def changed_version(_name: str) -> str:
            return "changed"

        monkeypatch.setattr(metadata, "version", changed_version)
    else:
        env["PYTEST_PLUGINS"] = "changed"
    assert first != attempt()


def test_release_receipts_cannot_outlive_their_interpreter_contents(
    repo: Repo, release_receipt_attempt: tuple[dict[str, str], Callable[[], Path]], monkeypatch: pytest.MonkeyPatch
) -> None:
    _, attempt = release_receipt_attempt
    monkeypatch.setattr(sys, "executable", str(repo.write("release-interpreter", "first build")))
    first = attempt()
    repo.write("release-interpreter", "second build")
    assert first != attempt()


def test_lost_release_coverage_discards_receipts_in_the_same_runtime(
    release_receipt_attempt: tuple[dict[str, str], Callable[[], Path]],
) -> None:
    _, attempt = release_receipt_attempt
    first = attempt()
    (first.parent / "coverage").unlink()
    assert first == attempt()


def test_a_release_marker_cannot_make_filtered_tests_reusable(repo: Repo) -> None:
    repo.write("packages/a/pyproject.toml", _WORKSPACE)
    seen: list[tuple[list[str], str | None]] = []
    assert (
        gate_test.run(
            repo.root,
            env={**repo.env, "BLUEPRINT_RELEASE_CHAIN": "blueprint-v0.51.0"},
            receipts=None,
            lease_root=None,
            whole=True,
            pytest_args="-k one",
            execute=_release_plan_execution(seen),
        )
        == 0
    )
    assert seen[1][1] == "packages/a/tests\t\n"
    assert not (repo.root / ".blueprint-replay").exists()


@pytest.mark.parametrize("full_pass", [False, True])
def test_changed_commit_never_reports_old_or_partial_coverage(
    repo: Repo, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str], *, full_pass: bool
) -> None:
    repo.write("packages/a/pyproject.toml", _WORKSPACE)
    repo.write("pyproject.toml", _WORKSPACE + "[tool.blueprint.test]\nfloor = 80\n")
    head = "a" * 40
    head_file = _release_git_files(repo, monkeypatch)
    env = {**repo.env, "BLUEPRINT_RELEASE_CHAIN": "blueprint-v0.51.0"}
    data: list[Path] = []
    reports: list[Path] = []

    def execute(cmd: list[str], *, cwd: Path, stdin: str | None, env: dict[str, str]) -> tuple[int, str]:
        if stdin is None:
            return 0, "packages/a/tests\tk1\n"
        coverage = Path(env["COVERAGE_FILE"])
        if "gate_runner" in cmd:
            receipt = Path(cmd[cmd.index("--receipts") + 1])
            before = json.loads(receipt.read_text(encoding="utf-8"))
            if data:
                assert bool(before.get("receipts")) is full_pass
                assert not coverage.exists()
            assert stdin is not None
            key = stdin.strip().split("\t")[1]
            receipt.write_text(json.dumps({"receipts": {"packages/a/tests": [key]}}), encoding="utf-8")
            coverage.write_text(head, encoding="utf-8")
            data.append(coverage)
            return (0 if full_pass or len(data) > 1 else 1), ""
        reports.append(coverage)
        return 0, ""

    assert gate_test.run(repo.root, env=env, receipts=None, lease_root=None, whole=True, execute=execute) == (0 if full_pass else 1)
    head = "b" * 40
    head_file.write_text(head, encoding="utf-8")
    assert gate_test.run(repo.root, env=env, receipts=None, lease_root=None, whole=True, execute=execute) == 0
    assert data[0] != data[1]
    assert data[0].read_text(encoding="utf-8") == "a" * 40
    assert reports == [data[0] if full_pass else data[1]]
    assert ("coverage incomplete" in capsys.readouterr().out) is full_pass


def test_a_dirty_release_cannot_reuse_receipts_or_failed_nodes(repo: Repo, monkeypatch: pytest.MonkeyPatch) -> None:
    repo.write("packages/a/pyproject.toml", _WORKSPACE)
    _release_git_files(repo, monkeypatch)
    repo.write("release-status", " M pyproject.toml\n")
    seen: list[tuple[list[str], str | None]] = []
    env = {**repo.env, "BLUEPRINT_RELEASE_CHAIN": "blueprint-v0.51.0"}
    assert gate_test.run(repo.root, env=env, receipts=None, lease_root=None, whole=True, execute=_release_plan_execution(seen)) == 0
    assert seen[1][1] == "packages/a/tests\t\n"
    assert not (repo.root / ".blueprint-replay").exists()
