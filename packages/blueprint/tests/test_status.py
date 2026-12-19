"""Bare `blueprint` (shelf-nbmm.117, design docs/missions/blueprint-next/cli-design.md): the state, what was detected, what `apply` would
write, how much did not run, and the next command. It writes nothing."""

from __future__ import annotations

import hashlib
import json
from typing import TYPE_CHECKING

import pytest
from blueprint import status
from blueprint.runner import run
from blueprint.testing import run_cli

if TYPE_CHECKING:
    from pathlib import Path

    from blueprint.testing import Repo

PY = '[project]\nname = "app"\nversion = "0"\nrequires-python = ">=3.12"\n'
SECTIONS = ("State", "Detected", "Plan", "Not run", "Next")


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
        (False, [], [], "new"),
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
    out = run_cli(["--repo", str(repo.root)]).stdout
    positions = [out.index(f"{name}:") for name in SECTIONS]
    assert positions == sorted(positions)
    assert "State: new" in out
    assert "python-uv" in out  # what it detected, before anything is approved
    assert "pyproject.toml" in out


def test_it_writes_nothing(repo: Repo) -> None:
    _python(repo)
    before = _tree(repo.root)
    run_cli(["--repo", str(repo.root)])
    assert _tree(repo.root) == before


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


def test_the_not_run_line_says_how_many_did_not_run(repo: Repo) -> None:
    _python(repo)
    out = run_cli(["--repo", str(repo.root)]).stdout
    line = next(line for line in out.splitlines() if line.startswith("Not run:"))
    assert "pass" in line
    assert "fail" in line
    assert "audit-only" in line


def test_the_next_line_names_a_command_or_says_nothing_to_do(repo: Repo) -> None:
    _python(repo)
    out = run_cli(["--repo", str(repo.root)]).stdout
    assert "Next: " in out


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


def test_write_leaves_the_report_files(repo: Repo) -> None:
    _python(repo)
    done = run_cli(["--repo", str(repo.root), "--write"])
    assert "wrote " in done.stderr


def test_a_long_run_prints_one_progress_line_per_stage_on_stderr(repo: Repo) -> None:
    _python(repo)
    done = run_cli(["--repo", str(repo.root)])
    stages = [line for line in done.stderr.splitlines() if line.startswith("blueprint: ")]
    assert any(line.startswith("blueprint: audit done ") and line.endswith("s") for line in stages)
    assert any(line.startswith("blueprint: plan done ") for line in stages)
    assert "blueprint:" not in done.stdout


def test_json_output_is_silent_on_stderr(repo: Repo) -> None:
    _python(repo)
    done = run_cli(["--repo", str(repo.root), "--json"])
    assert "blueprint:" not in done.stderr
    json.loads(done.stdout)


def test_the_json_names_the_next_command(repo: Repo) -> None:
    _python(repo)
    loaded = json.loads(run_cli(["--repo", str(repo.root), "--json"]).stdout)
    assert loaded["next"] == f"blueprint apply --approve {loaded['digest']}"


def test_a_state_with_no_write_says_so_and_still_prints_the_digest(repo: Repo) -> None:
    found = _build(repo)
    nothing = status.Status("current", found.detected, (), (), found.run, "abc123abc123", 0, ())
    lines = status.text(nothing).splitlines()
    assert lines[-1] == "Next: nothing to write"
    assert "Digest: abc123abc123" in lines


def test_blocked_rows_still_print_the_digest_and_name_what_unblocks_them(repo: Repo) -> None:
    """shelf-nbmm.159: with a blocked line the text report hid the digest (only --json showed it) and named no step."""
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
