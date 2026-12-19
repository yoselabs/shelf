"""`blueprint apply` is one transaction and renders with the pin it writes (shelf-nbmm.161, shelf-nbmm.162): a failed write puts
every file back, and the last write is the pinned blueprint's own render, so the gate's `repo:blueprint` step finds no difference."""

from __future__ import annotations

import hashlib
from typing import TYPE_CHECKING

import pytest
from blueprint import shelf_sources, status, upgrade_steps
from blueprint.errors import BlueprintError

from packages.blueprint.tests.apply_plan_support import plan_cli_env

if TYPE_CHECKING:
    from collections.abc import Generator
    from pathlib import Path

    from blueprint.testing import Repo


@pytest.fixture(autouse=True)
def _the_cli_runs_with_the_repos_fake_tools(repo: Repo) -> Generator[None]:
    with plan_cli_env(repo):
        yield


_PY = '[project]\nname = "app"\nversion = "0"\nrequires-python = ">=3.12"\n'
_SOURCE = '[tool.uv.sources]\n{name} = {{git="https://github.com/yoselabs/shelf", subdirectory="packages/{name}", tag="{tag}"}}\n'
_PART = ".config/blueprint/shell.just"
_LEGACY_IMPORT = f"import '{_PART}'\n\nmine:\n    echo mine\n"


def _tree(root: Path) -> dict[str, str]:
    return {
        p.relative_to(root).as_posix(): hashlib.sha256(p.read_bytes()).hexdigest()
        for p in sorted(root.rglob("*"))
        if p.is_file() and ".git/" not in p.as_posix()
    }


def _stale_pin_and_a_legacy_part(repo: Repo, package: str, monkeypatch: pytest.MonkeyPatch) -> None:
    """The proof's repo in small: a legacy part its justfile imports (reconcile deletes and edits), a stale shelf pin (uv lock)."""
    monkeypatch.setattr(shelf_sources, "snapshot_tag", lambda: "blueprint-v2")
    repo.write("pyproject.toml", _PY + _SOURCE.format(name=package, tag="blueprint-v1"))
    repo.write("uv.lock", "version = 1\n")
    repo.write(".config/blueprint.toml", "")
    repo.write(_PART, "scripts:\n    echo old\n")
    repo.write("justfile", _LEGACY_IMPORT)
    repo.commit()
    repo.write("notes.txt", "the owner's untracked file\n")


def _approve(repo: Repo) -> int:
    planned = status.judged(repo.root, repo.env, audit=False, concern=None)
    return status.apply(repo.root, repo.env, status.build(repo.root, repo.env, planned.run, planned.fixable).digest)


def test_an_apply_that_fails_at_uv_lock_leaves_the_whole_tree_as_it_was(repo: Repo, monkeypatch: pytest.MonkeyPatch) -> None:
    _stale_pin_and_a_legacy_part(repo, "any-agent", monkeypatch)
    before = _tree(repo.root)
    status_before = repo.git("status", "--porcelain")

    def dead_index(argv: tuple[str, ...], **_kwargs: object) -> None:
        message = f"{' '.join(argv)}: no route to the index"
        raise BlueprintError(message)

    monkeypatch.setattr(upgrade_steps, "run_process", dead_index)
    assert _approve(repo) != 0
    assert _tree(repo.root) == before
    assert repo.git("status", "--porcelain") == status_before


def test_an_apply_restores_files_it_deleted_and_folders_it_made(repo: Repo, monkeypatch: pytest.MonkeyPatch) -> None:
    _stale_pin_and_a_legacy_part(repo, "blueprint", monkeypatch)

    def refuse_the_render(argv: tuple[str, ...], **_kwargs: object) -> None:
        if "gate" in argv:
            message = "the pinned blueprint cannot start"
            raise BlueprintError(message)

    monkeypatch.setattr(upgrade_steps, "run_process", refuse_the_render)
    before = _tree(repo.root)
    assert _approve(repo) == 1
    assert _tree(repo.root) == before
    assert (repo.root / _PART).is_file()


def test_the_last_write_of_an_apply_is_the_pinned_blueprints_render(repo: Repo, monkeypatch: pytest.MonkeyPatch) -> None:
    """shelf-nbmm.162: apply pinned a tag and rendered with the engine that ran it, so the gate's render check was red at once."""
    _stale_pin_and_a_legacy_part(repo, "blueprint", monkeypatch)
    calls: list[tuple[str, ...]] = []

    def record(argv: tuple[str, ...], **_kwargs: object) -> None:
        calls.append(argv)
        if "gate" in argv:  # the pinned engine writes its own render last
            (repo.root / ".config/blueprint/base.just").write_text("# by the pinned engine\n")

    monkeypatch.setattr(upgrade_steps, "run_process", record)
    assert _approve(repo) in {0, 1}
    assert calls[-1] == ("uv", "run", "--frozen", "blueprint", "gate", "render")
    assert ("uv", "lock") in calls
    assert (repo.root / ".config/blueprint/base.just").read_text() == "# by the pinned engine\n"


def test_a_repo_that_pins_no_blueprint_is_not_rendered_by_a_second_engine(repo: Repo, monkeypatch: pytest.MonkeyPatch) -> None:
    _stale_pin_and_a_legacy_part(repo, "any-agent", monkeypatch)
    calls: list[tuple[str, ...]] = []
    monkeypatch.setattr(upgrade_steps, "run_process", lambda argv, **_kwargs: calls.append(argv))
    assert _approve(repo) in {0, 1}
    assert not any("gate" in argv for argv in calls)
