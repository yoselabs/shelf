from __future__ import annotations

import hashlib
import json
import shutil
import subprocess
from typing import TYPE_CHECKING

from blueprint.concerns.stacks.part_obligations import part_obligations
from blueprint.model import Context, Verdict
from blueprint.profile import detect, load_state
from blueprint.runner import run_audit
from blueprint.stacks.node.testing import node_workspace
from blueprint.tally import Run
from blueprint.testing import run_cli

from blueprint import predicted, status

if TYPE_CHECKING:
    from collections.abc import Mapping
    from pathlib import Path

    import pytest
    from blueprint.audit_memory import Answers
    from blueprint.testing import Repo

PY = '[project]\nname = "app"\nversion = "0"\nrequires-python = ">=3.12"\n'
_LEGACY = "check:\n    echo the old hand-copied base\n"
_PARTS = (".config/blueprint/base.just", ".config/blueprint/shell.just")


def _tree(root: Path) -> dict[str, str]:
    return {
        p.relative_to(root).as_posix(): hashlib.sha256(p.read_bytes()).hexdigest()
        for p in sorted(root.rglob("*"))
        if p.is_file() and ".git/" not in p.as_posix()
    }


def _rows(repo: Repo) -> set[tuple[str, str]]:
    found = status.judged(repo.root, repo.env, audit=False, concern=None)
    return {(row.id, row.verdict.name) for row in found.run.rows}


def _build(repo: Repo) -> status.Status:
    planned = status.judged(repo.root, repo.env, audit=False, concern=None)
    return status.build(repo.root, repo.env, planned.run, planned.fixable)


def _legacy(repo: Repo, *, committed: bool = True) -> None:
    repo.write("pyproject.toml", PY)
    repo.write("uv.lock", "version = 1\n")
    repo.write(".config/blueprint.toml", "")
    for part in _PARTS:
        repo.write(part, _LEGACY)
    if committed:
        repo.commit()


def test_the_first_plan_lists_the_rows_the_second_plan_will(repo: Repo) -> None:
    _legacy(repo)
    before = _tree(repo.root)
    found = json.loads(run_cli(["--repo", str(repo.root), "--json"], cwd=repo.root).stdout)
    first = {(row["id"], Verdict(row["verdict"]).name) for row in found["rows"]}
    assert _tree(repo.root) == before
    assert status.apply(repo.root, repo.env, found["digest"]) in {0, 1}
    assert _rows(repo) == first


def test_a_blocked_part_stays_blocked_and_is_judged_as_it_is(repo: Repo) -> None:
    _legacy(repo, committed=False)
    found = _build(repo)
    assert any(line.lstrip().startswith(_PARTS[0]) and "reconcile then render" in line for line in found.drift)
    assert "Next: blocked" in status.text(found)
    assert (repo.root / _PARTS[0]).read_text() == _LEGACY


def test_the_plans_copy_is_judged_as_trusted_as_the_repo(repo: Repo) -> None:
    _legacy(repo)
    repo.write(".config/mise.toml", "[tools]\n")
    repo.commit()
    repo.fake_tool(repo.bin_dir / "mise", f"{repo.root}/.config/mise.toml: trusted")
    seen: list[tuple[Path, str]] = []

    def judge_at(at: Path, env: Mapping[str, str], memory: Answers | None) -> Run:
        seen.append((at, env.get("MISE_TRUSTED_CONFIG_PATHS", "")))
        return run_audit(at, env=dict(env), memory=memory)

    predicted.judge(repo.root, repo.env, frozenset(), (), judge_at)
    assert seen
    assert all(str(at.resolve()) in trusted for at, trusted in seen)


def test_prediction_renders_without_setup_commands_or_new_commits(repo: Repo) -> None:
    _legacy(repo)
    repo.write(".config/blueprint.toml", "[settings]\nbeads = true\n")
    head = repo.git("rev-parse", "HEAD").strip()
    calls = repo.bin_dir / "setup.log"
    for tool in ("prek", "bd", "mise"):
        path = repo.bin_dir / tool
        path.write_text(f'#!/bin/sh\necho "{tool} $*" >> "{calls}"\n')
        path.chmod(0o755)
    seen: list[tuple[bool, bool, str]] = []

    def judge_rendered(at: Path, env: Mapping[str, str], memory: Answers | None) -> Run:
        done = subprocess.run(["git", "rev-parse", "HEAD"], cwd=at, env=dict(env), capture_output=True, text=True, check=True)
        seen.append(
            ((at / ".config/blueprint/base.just").is_file(), (at / ".config/pre-commit-config.yaml").is_file(), done.stdout.strip())
        )
        return Run(detect(at, load_state(at)), "", (), ())

    predicted.judge(repo.root, repo.env, frozenset(), (), judge_rendered)
    assert seen
    assert all(rendered and hooks and found == head for rendered, hooks, found in seen)
    assert not calls.exists() or not any(
        command.startswith(("prek install", "bd init", "mise lock")) for command in calls.read_text().splitlines()
    )


def test_plan_part_inspection_keeps_the_copys_supplied_environment(repo: Repo, monkeypatch: pytest.MonkeyPatch) -> None:
    node_workspace(repo)
    repo.write("pnpm-lock.yaml", "")
    repo.write(".config/mise.toml", "[tools]\n")
    repo.fake_tool(repo.bin_dir / "mise", f"{repo.root}/.config/mise.toml: trusted")
    just = shutil.which("just")
    assert just is not None
    calls = repo.bin_dir / "just-calls"
    repo.write_executable(
        "../bin/just",
        f'#!/bin/sh\nprintf "%s\n" "$PWD" >> "{calls}"\n'
        'case ":$MISE_TRUSTED_CONFIG_PATHS:" in *":$PWD:"*) ;; '
        '*) echo "mise ERROR config is not trusted" >&2; exit 1 ;; esac\n'
        f'exec "{just}" "$@"\n',
    )
    monkeypatch.setenv("PATH", repo.env["PATH"])
    seen: list[Path] = []

    def judge_at(at: Path, env: Mapping[str, str], memory: Answers | None) -> Run:
        assert at != repo.root
        assert str(at) in env["MISE_TRUSTED_CONFIG_PATHS"]
        seen.append(at)
        profile = detect(at, load_state(at))
        rows = part_obligations(Context(at, profile, env=dict(env)))
        assert rows
        assert all(row.finding.verdict == Verdict.PASSING for row in rows), rows
        return Run(profile, "", (), ())

    predicted.judge(repo.root, repo.env, frozenset(), ("render",), judge_at)
    assert seen
    assert calls.read_text().splitlines() == [str(seen[0])]
