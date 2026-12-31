from __future__ import annotations

import json
import re
from pathlib import Path
from typing import TYPE_CHECKING

import pytest
from blueprint.model import Verdict
from python.blueprint.tests.apply_plan_support import audit_checks, fake_the_cli_tools, tree_digest

from blueprint import status

if TYPE_CHECKING:
    from blueprint.testing import Repo
from python.blueprint.tests.gate_support import verdict_of

_MARK = "@LOG@"


def _red_gate(repo: Repo, step: str, log: str) -> None:
    compact = pytest.importorskip("gate_runner.compact")
    steps = pytest.importorskip("gate_runner.steps")
    failed = steps.Step(step, 1, 3, log, log_path=_MARK)
    repo.write("gate-out.txt", "\n".join(compact.outline(steps.Report((failed,), 3))) + "\n")
    repo.write("step.log", log)
    repo.write(
        "gate.sh",
        f'mkdir -p "$GATE_LOG_ROOT/run1"\ncp step.log "$GATE_LOG_ROOT/run1/{step}.log"\n'
        f'sed "s|{_MARK}|$GATE_LOG_ROOT/run1/{step}.log|" gate-out.txt\nexit 1\n',
    )
    repo.write("justfile", "check:\n    @sh gate.sh\n")
    repo.commit()


def _evidence(repo: Repo) -> str:
    verdict, evidence = verdict_of(repo, "gate.clean-clone", audit=True)
    assert verdict is Verdict.FAILING
    return evidence


def _named_log(evidence: str) -> Path:
    found = re.search(r"log: (\S+?\.log)", evidence)
    assert found, evidence
    return Path(found[1])


def test_the_first_line_names_the_step_the_failing_tests_and_a_log_that_still_exists(repo: Repo) -> None:
    log = "".join(f"noise {n}\n" for n in range(1, 41)) + "FAILED tests/test_a.py::test_one - boom\n1 failed in 2s\n"
    _red_gate(repo, "test", log)
    evidence = _evidence(repo)
    headline = evidence.splitlines()[0]
    assert "step test fails" in headline
    assert "tests/test_a.py::test_one" in headline
    assert _named_log(headline).read_text() == log
    assert "noise 40" in evidence
    assert "noise 1\n" not in evidence


def test_a_bats_failure_above_the_tail_is_still_named(repo: Repo) -> None:
    _red_gate(repo, "shell-test", "not ok 3 the .203 case\n" + "".join(f"# trace {n}\n" for n in range(40)))
    assert "not ok 3 the .203 case" in _evidence(repo).splitlines()[0]


def test_a_failed_audit_plan_keeps_logs_and_refuses_apply_with_a_stable_digest(
    repo: Repo, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    fake_the_cli_tools(repo, monkeypatch)
    audit_checks(monkeypatch, "gate.clean-clone")
    repo.write("pyproject.toml", '[project]\nname = "app"\nversion = "0"\nrequires-python = ">=3.12"\n')
    repo.write("uv.lock", "version = 1\n")
    log = "full failure log\n" + "detail\n" * 40 + "network unavailable\n"
    _red_gate(repo, "frontend::dep-audit", log)
    before = tree_digest(repo.root)
    digests = []
    for _ in range(2):
        status.command(repo.root, repo.env, audit=True, as_json_=True, concern=None, write=False)
        shown = json.loads(capsys.readouterr().out)
        evidence = next(row["evidence"] for row in shown["rows"] if row["id"] == "gate.clean-clone")
        kept = _named_log(evidence)
        assert kept.is_relative_to(repo.root / ".git")
        assert kept.read_text() == log
        digests.append(shown["digest"])
    assert digests[0] == digests[1]
    for approved in (digests[0], "audit-stale"):
        assert status.apply(repo.root, repo.env, approved) == 2
        error = capsys.readouterr().err
        assert "verification failed" in error
        assert "frontend::dep-audit" in error
        assert str(kept) in error
        assert "plan changed" not in error
        assert tree_digest(repo.root) == before


def test_a_gate_that_names_no_step_keeps_its_whole_output_and_shows_the_tail(repo: Repo) -> None:
    repo.write("justfile", "check:\n    @seq 1 40\n    @echo 'it broke'\n    @exit 1\n")
    repo.commit()
    evidence = _evidence(repo)
    assert "it broke" in evidence.splitlines()[0]
    assert "\n40\n" in evidence
    assert "\n2\n" in _named_log(evidence).read_text()


def test_the_log_outlives_a_removed_linked_worktree(repo: Repo, tmp_path: Path) -> None:
    _red_gate(repo, "test", "FAILED tests/test_a.py::test_one\n")
    linked = tmp_path / "linked"
    repo.git("worktree", "add", "-q", "--detach", str(linked))
    main = repo.root
    repo.root = linked
    try:
        named = _named_log(_evidence(repo))
    finally:
        repo.root = main
    repo.git("worktree", "remove", "--force", str(linked))
    assert named.is_file()
