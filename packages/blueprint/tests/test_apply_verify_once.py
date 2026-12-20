"""`blueprint apply` verifies once, after its last write, and says what each stage cost (shelf-nbmm.165).

Before: the shelf-pins stage ran the full audit (a clean-clone `just check`), and every row fix ran it again to see its row fail.
Now the stages and fixes judge nothing slow; one audit, the clean-clone check included, closes the apply.
"""

from __future__ import annotations

import dataclasses
import json
from typing import TYPE_CHECKING

import pytest
from blueprint import shelf_sources, status, workspace_init
from blueprint.model import REGISTRY, Context, Finding, FixedBy, failing, passing

from packages.blueprint.tests.apply_plan_support import fake_the_cli_tools

if TYPE_CHECKING:
    from collections.abc import Generator

    from blueprint.testing import Repo

_CLONE = "gate.clean-clone"
_PY = '[project]\nname = "app"\nversion = "0"\nrequires-python = ">=3.12"\n'
_PIN = '[tool.uv.sources]\nany-agent = {git="https://github.com/yoselabs/shelf", subdirectory="packages/any-agent", tag="blueprint-v0"}\n'


@pytest.fixture(autouse=True)
def _the_cli_runs_with_the_repos_fake_tools(repo: Repo, monkeypatch: pytest.MonkeyPatch) -> None:
    fake_the_cli_tools(repo, monkeypatch)


@pytest.fixture
def _registry() -> Generator[None]:
    before = list(REGISTRY)
    yield
    REGISTRY[:] = before


def _clone_check_answers(answer: Finding) -> list[str]:
    """Replace the clean-clone check with one that logs each call and answers `answer`: a call is a `just check` in a fresh clone."""
    calls: list[str] = []

    def judge(_ctx: Context) -> Finding:
        calls.append(_CLONE)
        return answer

    index = next(i for i, chk in enumerate(REGISTRY) if chk.id == _CLONE)
    REGISTRY[index] = dataclasses.replace(REGISTRY[index], run=judge)
    return calls


def _pins_and_a_row_fix(repo: Repo, monkeypatch: pytest.MonkeyPatch) -> str:
    """A repo whose plan moves a shelf pin AND fixes a row (the workspace-init hook): the two stages that each audited."""
    monkeypatch.setattr(shelf_sources, "snapshot_tag", lambda: "blueprint-v1")
    repo.write("pyproject.toml", _PY + _PIN)
    repo.write("uv.lock", "version = 1\n")
    repo.write(".config/mise.toml", "[tools]\n")
    repo.write(".claude/settings.json", '{"permissions": {"allow": ["Bash(ls)"]}}\n')
    repo.commit()
    planned = status.judged(repo.root, repo.env, audit=False, concern=None)
    found = status.build(repo.root, repo.env, planned.run, planned.fixable)
    assert any("shelf pins to blueprint-v1" in step for step in found.writes)
    assert any(row_id == "agents.workspace-init-hook" for row_id, _ in found.diffs)
    return found.digest


def test_apply_runs_the_clean_clone_check_once_for_pins_and_row_fixes(
    repo: Repo, _registry: None, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    calls = _clone_check_answers(passing("a fresh clone passes"))
    digest = _pins_and_a_row_fix(repo, monkeypatch)
    status.apply(repo.root, repo.env, digest)
    assert calls == [_CLONE]
    commands = [
        h["command"] for e in json.loads((repo.root / ".claude/settings.json").read_text())["hooks"]["SessionStart"] for h in e["hooks"]
    ]
    assert commands == [workspace_init.HOOK_COMMAND]  # the fix was made all the same
    assert 'tag="blueprint-v1"' in (repo.root / "pyproject.toml").read_text().replace(" ", "")
    assert "apply: verification:" in capsys.readouterr().out


def test_a_failure_planted_in_the_clean_clone_check_is_caught_by_the_end_verification(
    repo: Repo, _registry: None, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    calls = _clone_check_answers(failing("PLANTED: a fresh clone fails `just check`", "fix it"))
    digest = _pins_and_a_row_fix(repo, monkeypatch)
    status.apply(repo.root, repo.env, digest)
    out = capsys.readouterr().out
    assert calls == [_CLONE]
    assert f"{_CLONE}: PLANTED: a fresh clone fails `just check`" in out
    (listed,) = (ln for ln in out.splitlines() if ln.startswith("apply: audit-only rows failing"))
    assert _CLONE in listed.split(": ")[-1].split(", ")  # named whatever else fails: the list is not capped


def test_the_apply_output_reports_the_time_of_each_stage(
    repo: Repo, _registry: None, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    _clone_check_answers(passing("a fresh clone passes"))
    digest = _pins_and_a_row_fix(repo, monkeypatch)
    status.apply(repo.root, repo.env, digest)
    lines = capsys.readouterr().out.splitlines()
    (line,) = (ln for ln in lines if ln.startswith("apply: time per stage: "))
    assert lines[-2] == line  # just before the closing line: the closing report's own stages are in it
    for stage in ("audit", "plan", "shelf pins", "write files", "row fixes", "render with the pinned blueprint", "verify"):
        assert f"{stage} " in line


def test_a_fix_is_judged_without_the_clean_clone_check(repo: Repo, _registry: None) -> None:
    from blueprint import apply as row_fixes  # noqa: PLC0415 -- the one call under test

    calls = _clone_check_answers(passing("a fresh clone passes"))
    repo.write("pyproject.toml", _PY)
    repo.write(".config/mise.toml", "[tools]\n")
    repo.write(".claude/settings.json", "{}\n")
    repo.commit()
    fixed = row_fixes.apply(repo.root, "agents.workspace-init-hook", yes=True, env=repo.env)
    assert fixed.applied, fixed.message
    assert calls == []


def _listed(out: str, label: str) -> list[str]:
    (line,) = (ln for ln in out.splitlines() if ln.startswith(label))
    names = line.split(": ")[-1]
    return [] if names == "none" else names.split(", ")


def test_apply_lists_the_failing_rows_the_bare_plan_lists(
    repo: Repo, _registry: None, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    # The full audit judges audit-only rows too, which the bare plan never runs: they are listed apart, so the two lists agree.
    _clone_check_answers(failing("PLANTED: a fresh clone fails `just check`", "fix it"))
    digest = _pins_and_a_row_fix(repo, monkeypatch)
    status.apply(repo.root, repo.env, digest)
    out = capsys.readouterr().out
    applied = _listed(out, "apply: failing rows after verification: ")
    bare = sorted(r.id for r in status.judged(repo.root, repo.env, audit=False, concern=None).run.rows if r.verdict.is_bad)
    assert sorted(applied) == bare
    assert _CLONE not in applied
    assert _CLONE in _listed(out, "apply: audit-only rows failing")


def test_the_verification_summary_counts_the_bare_plans_failures_and_the_audit_only_ones_apart(
    repo: Repo, _registry: None, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    """shelf-nbmm.191: one `N failure(s)` that mixed both lists read as 9 failing against bare's 6."""
    _clone_check_answers(failing("PLANTED: a fresh clone fails `just check`", "fix it"))
    digest = _pins_and_a_row_fix(repo, monkeypatch)
    status.apply(repo.root, repo.env, digest)
    out = capsys.readouterr().out
    bare = [r for r in status.judged(repo.root, repo.env, audit=False, concern=None).run.rows if r.verdict.is_bad]
    (line,) = (ln for ln in out.splitlines() if ln.startswith("apply: verification: "))
    assert f"; {len(bare)} failure(s) the bare plan lists, " in line
    assert " more only the full audit judges" in line


def test_the_apply_output_tells_the_clean_clone_passes_whole(
    repo: Repo, _registry: None, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    told = "second pass, a different tree (working tree snapshot, run because HEAD clone failed); HEAD clone stages: check 255s"
    _clone_check_answers(failing(told, "fix it"))
    digest = _pins_and_a_row_fix(repo, monkeypatch)
    status.apply(repo.root, repo.env, digest)
    assert f"apply: verify: {_CLONE}: {told}" in capsys.readouterr().out


def test_a_red_gate_in_the_fresh_clone_makes_apply_exit_1_and_the_last_line_says_so(
    repo: Repo, _registry: None, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    _clone_check_answers(failing("PLANTED: a fresh clone fails `just check`", "fix it"))
    digest = _pins_and_a_row_fix(repo, monkeypatch)
    assert status.apply(repo.root, repo.env, digest) == 1
    last = capsys.readouterr().out.splitlines()[-1]
    assert last.startswith("apply: applied, ")
    assert "rows left" in last
    assert "the fresh clone's gate is red" in last


_OVERRIDE = '\n[[override]]\nid = "gate.clean-clone"\nreason = "the gate is slow"\ndecided_by = "agent"\nexpires = 2027-01-31\n'
_WAIVER = '\n[[tool.blueprint.waivers]]\nid = "gate.clean-clone"\nreason = "later"\nsince = "2026-12-01"\nuntil = "2027-01-31"\n'


@pytest.mark.parametrize(("pyproject", "state"), [(_PY + _PIN, _OVERRIDE), (_PY + _PIN + _WAIVER, "")], ids=["override", "waiver"])
def test_an_excused_clean_clone_row_never_hides_a_red_fresh_clone_from_apply(
    repo: Repo, _registry: None, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str], pyproject: str, state: str
) -> None:
    """shelf-nbmm.183: an override or waiver excuses the plan's ROW, never apply's own verification of the clone it just made."""
    _clone_check_answers(failing("PLANTED: a fresh clone fails `just check`", "fix it"))
    monkeypatch.setattr(shelf_sources, "snapshot_tag", lambda: "blueprint-v1")
    repo.write("pyproject.toml", pyproject)
    repo.write("uv.lock", "version = 1\n")
    repo.write(".config/mise.toml", "[tools]\n")
    repo.write(".claude/settings.json", '{"permissions": {"allow": ["Bash(ls)"]}}\n')
    repo.write(".config/blueprint.toml", state)
    repo.commit()
    planned = status.judged(repo.root, repo.env, audit=False, concern=None)
    digest = status.build(repo.root, repo.env, planned.run, planned.fixable).digest
    assert status.apply(repo.root, repo.env, digest) == 1
    last = capsys.readouterr().out.splitlines()[-1]
    assert "the fresh clone's gate is red" in last


def test_an_over_budget_clone_alone_is_not_a_red_gate(
    repo: Repo, _registry: None, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    _clone_check_answers(failing("fresh-clone gate took 300s, budget 120s", "raise the budget", fixed_by=FixedBy.OWNER))
    digest = _pins_and_a_row_fix(repo, monkeypatch)
    status.apply(repo.root, repo.env, digest)
    assert "gate is red" not in capsys.readouterr().out


def test_a_clean_apply_ends_on_applied_nothing_left(
    repo: Repo, _registry: None, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    _clone_check_answers(passing("a fresh clone passes"))
    digest = _pins_and_a_row_fix(repo, monkeypatch)
    code = status.apply(repo.root, repo.env, digest)
    last = capsys.readouterr().out.splitlines()[-1]
    assert last == ("apply: applied, nothing left" if code == 0 else last)
    assert last.startswith("apply: applied, ")


def test_a_refused_apply_ends_on_nothing_written(repo: Repo, capsys: pytest.CaptureFixture[str]) -> None:
    repo.write("pyproject.toml", _PY)
    repo.commit()
    assert status.apply(repo.root, repo.env, "000000000000") == 2
    assert "nothing written" in capsys.readouterr().err.splitlines()[-1]
