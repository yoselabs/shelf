from __future__ import annotations

import hashlib
import json
from datetime import date
from typing import TYPE_CHECKING

import pytest
from blueprint.model import REGISTRY, Context, Finding, check, failing, not_checked, passing
from blueprint.runner import run
from blueprint.testing import run_cli
from python.blueprint.tests.apply_support import apply_plan

from blueprint import render, report, status

if TYPE_CHECKING:
    from collections.abc import Iterator
    from pathlib import Path

    from blueprint.testing import Repo

PY = '[project]\nname = "app"\nversion = "0"\nrequires-python = ">=3.12"\n'
SECTIONS = ("State", "Detected", "Plan", "Not run", "Next")


def test_unreadable_previous_report_is_replaced_with_a_reason(repo: Repo, caplog: pytest.LogCaptureFixture) -> None:
    audit = run(repo.root, concern="scratch", env=repo.env)
    written = report.write(audit, repo.root, date(2026, 12, 30))
    assert "previous report" not in caplog.text
    written[0].write_bytes(b"\xff")
    assert report.write(audit, repo.root, date(2026, 12, 30)) == written
    assert "previous report unreadable; rewriting" in caplog.text
    assert str(written[0]) in caplog.text
    assert written[0].read_text().startswith("# Blueprint")


@pytest.fixture
def scratch_concern() -> Iterator[None]:
    before = list(REGISTRY)
    yield
    REGISTRY[:] = before


def _tree(root: Path) -> dict[str, str]:
    return {
        p.relative_to(root).as_posix(): hashlib.sha256(p.read_bytes()).hexdigest()
        for p in sorted(root.rglob("*"))
        if p.is_file() and ".git/" not in p.as_posix()
    }


def _build(repo: Repo) -> status.Status:
    return status.build(repo.root, repo.env, run(repo.root, env=repo.env))


def _python(repo: Repo) -> None:
    repo.write("pyproject.toml", PY)
    repo.write("uv.lock", "version = 1\n")
    repo.commit()


def test_a_failing_row_keeps_the_state_from_being_current() -> None:
    assert status.classify(has_state=True, writes=[], drift=[], failing=["gate.one-command"]) == "failing"
    assert status.classify(has_state=True, writes=["x"], drift=[], failing=["gate.one-command"]) == "stale"
    assert status.classify(has_state=False, writes=[], drift=[], failing=["gate.one-command"]) == "new"


@pytest.mark.parametrize(
    ("has_state", "writes", "drift", "expected"),
    [
        (False, ["x"], ["y"], "new"),
        (True, [], [], "current"),
        (True, ["x"], [], "stale"),
        (True, [], ["y"], "stale"),
    ],
)
def test_the_state_follows_the_config_the_writes_and_the_drift(
    *, has_state: bool, writes: list[str], drift: list[str], expected: str
) -> None:
    assert status.classify(has_state=has_state, writes=writes, drift=drift) == expected


def test_a_repo_with_no_blueprint_config_is_new_and_the_sections_come_in_order(repo: Repo) -> None:
    _python(repo)
    before = _tree(repo.root)
    out = run_cli(["--repo", str(repo.root)]).stdout
    assert _tree(repo.root) == before
    positions = [out.index(f"{name}:") for name in SECTIONS]
    assert positions == sorted(positions)
    assert "State: new" in out
    assert "python-uv" in out
    assert "pyproject.toml" in out


def test_a_repo_with_config_and_missing_parts_is_stale_and_names_what_would_be_written(repo: Repo) -> None:
    _python(repo)
    repo.write(".config/blueprint.toml", "")
    out = run_cli(["--repo", str(repo.root)]).stdout
    assert "State: stale" in out
    assert "justfile parts" in out


def test_the_digest_is_stable_and_follows_the_plan(repo: Repo) -> None:
    _python(repo)
    first = _build(repo)
    assert _build(repo).digest == first.digest
    assert len(first.digest) == 12
    repo.write(".config/blueprint.toml", "")
    assert _build(repo).digest != first.digest


def test_hooks_are_planned_unless_the_config_says_no_hooks(repo: Repo) -> None:
    _python(repo)
    assert any(step.startswith("the hook") for step in _build(repo).writes)
    repo.write(".config/blueprint.toml", "[settings]\nno-hooks = true\n")
    assert not any(step.startswith("the hook") for step in _build(repo).writes)


def test_beads_are_planned_only_when_the_config_says_beads(repo: Repo) -> None:
    _python(repo)
    assert not any("beads" in step for step in _build(repo).writes)
    repo.write(".config/blueprint.toml", "[settings]\nbeads = true\n")
    assert any("beads" in step for step in _build(repo).writes)


def test_list_prints_the_checkpoints_and_a_prefix_narrows_it(repo: Repo) -> None:
    _python(repo)
    everything = json.loads(run_cli(["--repo", str(repo.root), "--list", "--json"]).stdout)
    narrowed = json.loads(run_cli(["--repo", str(repo.root), "--list", "stack.", "--json"]).stdout)
    assert {row["id"].split(".")[0] for row in everything} > {"stack", "gate"}
    assert narrowed
    assert all(row["id"].startswith("stack.") for row in narrowed)


def test_concern_limits_the_rows_judged(repo: Repo) -> None:
    _python(repo)
    full = status.build(repo.root, repo.env, run(repo.root, env=repo.env))
    only = status.build(repo.root, repo.env, run(repo.root, concern="stack", env=repo.env))
    assert len(only.run.rows) < len(full.run.rows)
    assert run_cli(["--repo", str(repo.root), "--concern", "stack"]).stdout.startswith("State:")


@pytest.mark.parametrize("concern", ["stakc", "stack/python-uv"], ids=["shelf-itit-typo", "shelf-itit-report-name"])
@pytest.mark.parametrize("flags", [[], ["--audit"], ["--json"], ["--write"], ["--list"]])
def test_unknown_concern_refuses_with_valid_names(repo: Repo, concern: str, flags: list[str]) -> None:
    before = _tree(repo.root)
    done = run_cli(["--repo", str(repo.root), "--concern", concern, *flags])
    assert done.returncode == 2
    assert "invalid choice" in done.stderr
    assert concern in done.stderr
    assert all(name in done.stderr.partition("choose from ")[2] for name in {c.concern for c in REGISTRY}), done.stderr
    assert not done.stdout
    assert _tree(repo.root) == before


@pytest.mark.parametrize("flags", [[], ["--audit"]], ids=["shelf-itit-bare", "shelf-itit-audit"])
def test_valid_concern_without_applicable_checks_is_accepted(repo: Repo, scratch_concern: None, flags: list[str]) -> None:
    @check("unneeded.probe", "only applies to a Python repository", applies=lambda profile: False)
    def probe(ctx: Context) -> Finding:
        message = "an inapplicable check must not run"
        raise AssertionError(message)

    repo.write(".config/blueprint.toml", "")
    render.write(repo.root)
    done = run_cli(["--repo", str(repo.root), "--concern", "unneeded", "--json", *flags])
    assert done.returncode == 0, done.stderr
    assert json.loads(done.stdout)["rows"] == []


def test_json_output_is_silent_on_stderr(repo: Repo) -> None:
    _python(repo)
    done = run_cli(["--repo", str(repo.root), "--json"])
    assert "blueprint:" not in done.stderr
    loaded = json.loads(done.stdout)
    assert loaded["next"] == f"blueprint apply --approve {loaded['digest']}"


@pytest.mark.parametrize("outcome", ["unjudged", "problem", "failing", "notice"])
@pytest.mark.parametrize("as_json", [False, True])
def test_status_preserves_the_judgement_and_its_reason(
    repo: Repo, scratch_concern: None, capsys: pytest.CaptureFixture[str], outcome: str, *, as_json: bool
) -> None:
    @check("scratch.probe", "probe works")
    def probe(ctx: Context) -> Finding:
        ctx.notices.append("dead exception excuses nothing")
        if outcome == "unjudged":
            return not_checked("probe unavailable", "install the probe")
        return failing("probe unavailable", "install the probe") if outcome == "failing" else passing("probe answered")

    repo.write(".config/blueprint.toml", "")
    render.write(repo.root)
    if outcome == "problem":
        repo.write(".config/blueprint.toml", "invalid_configuration = true")
    code = status.command(repo.root, repo.env, audit=False, as_json_=as_json, concern="scratch", write=False)
    output = capsys.readouterr().out
    assert (code == 0) == (outcome == "notice"), output
    assert "dead exception excuses nothing" in output
    if outcome == "problem":
        assert "invalid_configuration" in output
    if outcome in {"unjudged", "failing"}:
        assert "scratch.probe" in output
        assert "probe unavailable" in output
        assert "install the probe" in output
    if as_json:
        data = json.loads(output)
        assert (data["state"] == "current") == (outcome == "notice")
        assert "dead exception excuses nothing" in data["notices"]
        assert bool(data["problems"]) == (outcome == "problem")
        assert data["rows"][0]["id"] == "scratch.probe"
        if outcome == "unjudged":
            assert data["rows"][0]["verdict"] == "not checked"


def test_a_state_with_no_write_says_so_and_still_prints_the_digest(repo: Repo) -> None:
    found = _build(repo)
    nothing = status.Status("current", found.detected, (), (), found.run, "abc123abc123", 0, ())
    lines = status.text(nothing).splitlines()
    assert lines[-1] == "Next: nothing to write"
    assert "Digest: abc123abc123" in lines


def test_layer_information_preserves_a_successful_current_state(
    repo: Repo, scratch_concern: None, capsys: pytest.CaptureFixture[str]
) -> None:
    @check("scratch.layers", "probe works")
    def probe(ctx: Context) -> Finding:
        return passing("probe answered")

    repo.write(".config/blueprint.toml", "[settings]\nno-hooks = true\n")
    repo.write(
        "pyproject.toml",
        PY + '[tool.importlinter]\nroot_package = "app"\n'
        '[[tool.importlinter.contracts]]\nname = "stack"\ntype = "layers"\nlayers = ["app.domain"]\n',
    )
    repo.write("src/app/__init__.py", "")
    repo.write("src/app/domain.py", "")
    assert apply_plan(repo.root, repo.env, hooks=False, beads=False) == 0
    capsys.readouterr()
    state_file = repo.root / ".config/blueprint.toml"
    original = state_file.read_bytes()
    for unmapped in (False, True):
        if unmapped:
            repo.write("src/app/adapter.py", "raise RuntimeError('must not import')\n")
        assert status.command(repo.root, repo.env, audit=False, as_json_=True, concern="scratch", write=False) == 0
        data = json.loads(capsys.readouterr().out)
        assert data["state"] == "current"
        assert any("unmapped direct modules" in notice for notice in data["notices"]) == unmapped
        assert state_file.read_bytes() == original


def test_blocked_rows_still_print_the_digest_and_name_what_unblocks_them(repo: Repo) -> None:
    found = _build(repo)
    blocked = ".config/blueprint/base.just: legacy part, cannot tell an edit from an update; reconcile then render; delete it"
    stuck = status.Status("stale", found.detected, ("the hook",), (blocked,), found.run, "abc123abc123", 0, ())
    lines = status.text(stuck).splitlines()
    assert "Digest: abc123abc123" in lines
    nxt = next(line for line in lines if line.startswith("Next: "))
    assert nxt.startswith("Next: blocked")
    assert ".config/blueprint/base.just" in nxt
    assert "blueprint apply --approve abc123abc123" in nxt
    assert "reconcile then render; delete it" in nxt


def test_blocked_with_nothing_else_to_write_does_not_offer_an_apply(repo: Repo) -> None:
    found = _build(repo)
    blocked = "shelf pins: cannot be read: a dependency was removed"
    stuck = status.Status("stale", found.detected, (), (blocked,), found.run, "abc123abc123", 0, ())
    text = status.text(stuck)
    assert "Digest: abc123abc123" in text
    nxt = next(line for line in text.splitlines() if line.startswith("Next: "))
    assert "apply --approve" not in nxt
    assert "shelf pins" in nxt
