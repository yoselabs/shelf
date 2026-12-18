"""`blueprint apply --approve DIGEST` (shelf-nbmm.118, docs/missions/blueprint-next/cli-design.md): writes the plan the digest names,
keeps the repo's own config, refuses a changed plan and uncommitted work in files it would overwrite."""

from __future__ import annotations

import hashlib
from typing import TYPE_CHECKING

from blueprint import render, shelf_sources, status, upgrade_steps
from blueprint.runner import run
from blueprint.testing import run_cli

from packages.blueprint.tests.agents_docs_support import VALUES, agent_repo

if TYPE_CHECKING:
    from pathlib import Path

    import pytest
    from blueprint.testing import Repo

PY = '[project]\nname = "app"\nversion = "0"\nrequires-python = ">=3.12"\n'


def _digest(repo: Repo) -> str:
    return status.build(repo.root, repo.env, run(repo.root, env=repo.env)).digest


def _tree(root: Path) -> dict[str, str]:
    return {
        p.relative_to(root).as_posix(): hashlib.sha256(p.read_bytes()).hexdigest()
        for p in sorted(root.rglob("*"))
        if p.is_file() and ".git/" not in p.as_posix()
    }


def _python(repo: Repo) -> None:
    repo.write("pyproject.toml", PY)
    repo.write("uv.lock", "version = 1\n")
    repo.commit()


def _apply(repo: Repo, digest: str):
    return run_cli(["apply", "--repo", str(repo.root), "--approve", digest], cwd=repo.root)


def test_a_digest_that_does_not_name_the_plan_writes_nothing(repo: Repo) -> None:
    _python(repo)
    before = _tree(repo.root)
    done = _apply(repo, "000000000000")
    assert done.returncode == 2
    assert "plan changed" in done.stderr
    assert _tree(repo.root) == before


def test_the_digest_of_the_plan_writes_the_parts_and_the_plan_shrinks(repo: Repo) -> None:
    _python(repo)
    digest = _digest(repo)
    done = _apply(repo, digest)
    assert done.returncode in {0, 1}, done.stderr
    assert (repo.root / ".config/blueprint").is_dir()
    assert _digest(repo) != digest


def test_the_repos_own_config_survives_an_apply(repo: Repo) -> None:
    _python(repo)
    own = '[[module]]\npath = "."\nstack = "python-uv"\n\n# the owner wrote this\n'
    repo.write(".config/blueprint.toml", own)
    _apply(repo, _digest(repo))
    assert "# the owner wrote this" in (repo.root / ".config/blueprint.toml").read_text()


def test_an_apply_when_nothing_is_stale_writes_nothing(repo: Repo) -> None:
    repo.write("pyproject.toml", PY)
    repo.write("uv.lock", "version = 1\n")
    root = agent_repo(repo.root)
    repo.commit()
    first = _apply(repo, _digest(repo))
    assert first.returncode in {0, 1}, first.stderr
    repo.commit()
    again = _tree(repo.root)
    _apply(repo, _digest(repo))
    assert _tree(root) == again


def test_a_hand_edited_doc_is_overwritten_only_when_the_digest_was_read_with_it(repo: Repo) -> None:
    repo.write("pyproject.toml", PY)
    repo.write("uv.lock", "version = 1\n")
    root = agent_repo(repo.root, values=VALUES)
    render.write(root)
    repo.commit()
    doc = root / "docs/agents/gate.md"
    rendered = doc.read_text()
    doc.write_text(rendered + "\nmy own rule\n")
    repo.commit()
    shown = run_cli(["--repo", str(root)], cwd=root).stdout
    assert "docs/agents/gate.md" in shown
    assert "edited by hand" in shown
    done = _apply(repo, _digest(repo))
    assert doc.read_text() == rendered, done.stderr + done.stdout


def test_uncommitted_work_in_a_file_apply_would_overwrite_stops_it_before_any_write(repo: Repo) -> None:
    repo.write("pyproject.toml", PY)
    repo.write("uv.lock", "version = 1\n")
    root = agent_repo(repo.root, values=VALUES)
    render.write(root)
    repo.commit()
    doc = root / "docs/agents/gate.md"
    doc.write_text(doc.read_text() + "\nuncommitted\n")
    digest = _digest(repo)
    before = _tree(root)
    done = _apply(repo, digest)
    assert done.returncode == 2
    assert "uncommitted" in done.stderr
    assert _tree(root) == before


_PIN = '[tool.uv.sources]\nany-agent = {git="https://github.com/yoselabs/shelf", subdirectory="packages/any-agent", tag="%s"}\n'


def _pinned(repo: Repo, tag: str) -> None:
    repo.write("pyproject.toml", PY + _PIN % tag)
    repo.write("uv.lock", "version = 1\n")
    repo.commit()


def test_a_stale_shelf_pin_is_part_of_the_plan_and_apply_moves_it(
    repo: Repo, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    monkeypatch.setattr(shelf_sources, "snapshot_tag", lambda: "blueprint-v1")
    monkeypatch.setattr(upgrade_steps, "run_process", lambda *args, **kwargs: None)
    _pinned(repo, "blueprint-v0")
    found = status.build(repo.root, repo.env, run(repo.root, env=repo.env))
    assert any("shelf pins to blueprint-v1" in step for step in found.writes)
    assert status.apply(repo.root, repo.env, found.digest) in {0, 1}
    assert 'tag="blueprint-v1"' in (repo.root / "pyproject.toml").read_text().replace(" ", "")
    assert not any("shelf pins" in step for step in status.build(repo.root, repo.env, run(repo.root, env=repo.env)).writes)
    assert "wrote" in capsys.readouterr().out


def test_current_shelf_pins_add_nothing_to_the_plan(repo: Repo, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(shelf_sources, "snapshot_tag", lambda: "blueprint-v1")
    _pinned(repo, "blueprint-v1")
    found = status.build(repo.root, repo.env, run(repo.root, env=repo.env))
    assert not any("shelf pins" in step for step in found.writes)
