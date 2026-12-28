from __future__ import annotations

import dataclasses
import json
from typing import TYPE_CHECKING

import pytest
from blueprint import shelf_sources, status, verification, workspace_init
from blueprint.model import REGISTRY, Context, Finding, FixedBy, failing, passing
from blueprint.testing import Repo

from packages.blueprint.tests.apply_plan_support import copy_of, fake_the_cli_tools, plan_cli_env

if TYPE_CHECKING:
    from collections.abc import Generator, Mapping
    from pathlib import Path

    from blueprint.tally import Run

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
    calls: list[str] = []

    def judge(_ctx: Context) -> Finding:
        calls.append(_CLONE)
        return answer

    index = next(i for i, chk in enumerate(REGISTRY) if chk.id == _CLONE)
    REGISTRY[index] = dataclasses.replace(REGISTRY[index], run=judge)
    return calls


def _pin_the_snapshot(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(shelf_sources, "snapshot_tag", lambda: "blueprint-v1")


def _pins_and_a_row_fix(repo: Repo, monkeypatch: pytest.MonkeyPatch) -> str:
    _pin_the_snapshot(monkeypatch)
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


@pytest.fixture(scope="module")
def pending_pins(tmp_path_factory: pytest.TempPathFactory) -> tuple[Repo, str]:
    where = tmp_path_factory.mktemp("pending-pins")
    repo = Repo.create(where / "repo", where / "bin")
    with plan_cli_env(repo), pytest.MonkeyPatch.context() as patch:
        digest = _pins_and_a_row_fix(repo, patch)
    return repo, digest


@pytest.fixture
def pending_repo(pending_pins: tuple[Repo, str], tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> tuple[Repo, str]:
    source, digest = pending_pins
    repo = copy_of(source, tmp_path / "pins-copy")
    fake_the_cli_tools(repo, monkeypatch)
    _pin_the_snapshot(monkeypatch)
    return repo, digest


@pytest.mark.long
def test_apply_runs_the_clean_clone_check_once_for_pins_and_row_fixes(
    pending_repo: tuple[Repo, str], _registry: None, capsys: pytest.CaptureFixture[str]
) -> None:
    calls = _clone_check_answers(passing("a fresh clone passes"))
    repo, digest = pending_repo
    status.apply(repo.root, repo.env, digest)
    assert calls == [_CLONE]
    commands = [
        h["command"] for e in json.loads((repo.root / ".claude/settings.json").read_text())["hooks"]["SessionStart"] for h in e["hooks"]
    ]
    assert commands == [workspace_init.HOOK_COMMAND]
    assert 'tag="blueprint-v1"' in (repo.root / "pyproject.toml").read_text().replace(" ", "")
    lines = capsys.readouterr().out.splitlines()
    assert any("apply: verification:" in line for line in lines)
    (line,) = (ln for ln in lines if ln.startswith("apply: time per stage: "))
    assert lines[-2] == line
    for stage in ("audit", "plan", "shelf pins", "write files", "row fixes", "render with the pinned blueprint", "verify"):
        assert f"{stage} " in line


def test_a_fix_is_judged_without_the_clean_clone_check(repo: Repo, _registry: None) -> None:
    from blueprint import apply as row_fixes  # noqa: PLC0415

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


@pytest.mark.long
def test_a_red_gate_in_the_fresh_clone_makes_apply_exit_1_and_the_last_line_says_so(
    pending_repo: tuple[Repo, str], _registry: None, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    told = (
        "PLANTED: a fresh clone fails `just check`; second pass, a different tree "
        "(working tree snapshot, run because HEAD clone failed); HEAD clone stages: check 255s"
    )
    calls = _clone_check_answers(failing(told, "fix it"))
    verified: list[Run] = []
    once = verification.once

    def record(root: Path, env: Mapping[str, str]) -> Run:
        found = once(root, env)
        verified.append(found)
        return found

    monkeypatch.setattr(verification, "once", record)
    repo, digest = pending_repo
    assert status.apply(repo.root, repo.env, digest) == 1
    out = capsys.readouterr().out
    last = out.splitlines()[-1]
    assert calls == [_CLONE]
    assert f"apply: verify: {_CLONE}: {told}" in out
    applied = _listed(out, "apply: failing rows after verification: ")
    (found,) = verified
    audit_only = {chk.id for chk in REGISTRY if chk.audit_only}
    bare = sorted(r.id for r in found.rows if r.verdict.is_bad and r.id not in audit_only)
    assert sorted(applied) == bare
    assert _CLONE not in applied
    assert _CLONE in _listed(out, "apply: audit-only rows failing")
    (line,) = (ln for ln in out.splitlines() if ln.startswith("apply: verification: "))
    assert f"; {len(bare)} failure(s) the bare plan lists, " in line
    assert " more only the full audit judges" in line
    assert last.startswith("apply: applied, ")
    assert "rows left" in last
    assert "the fresh clone's gate is red" in last


_OVERRIDE = '\n[[override]]\nid = "gate.clean-clone"\nreason = "the gate is slow"\ndecided_by = "agent"\nexpires = 2027-01-31\n'
_WAIVER = '\n[[tool.blueprint.waivers]]\nid = "gate.clean-clone"\nreason = "later"\nsince = "2026-12-01"\nuntil = "2027-01-31"\n'


@pytest.mark.long
@pytest.mark.parametrize(("pyproject", "state"), [(_PY + _PIN, _OVERRIDE), (_PY + _PIN + _WAIVER, "")], ids=["override", "waiver"])
def test_an_excused_clean_clone_row_never_hides_a_red_fresh_clone_from_apply(
    repo: Repo, _registry: None, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str], pyproject: str, state: str
) -> None:
    _clone_check_answers(failing("PLANTED: a fresh clone fails `just check`", "fix it"))
    _pin_the_snapshot(monkeypatch)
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


@pytest.mark.long
def test_an_over_budget_clone_alone_is_not_a_red_gate(
    pending_repo: tuple[Repo, str], _registry: None, capsys: pytest.CaptureFixture[str]
) -> None:
    _clone_check_answers(failing("fresh-clone gate took 300s, budget 120s", "raise the budget", fixed_by=FixedBy.OWNER))
    repo, digest = pending_repo
    status.apply(repo.root, repo.env, digest)
    assert "gate is red" not in capsys.readouterr().out
