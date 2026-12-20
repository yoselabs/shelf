"""A shelf package that was renamed, with its import path moved, moves in one apply (shelf-nbmm.196).

a2kay's `settings-base` -> `layered-config` (`settings_base` -> `layered_config.env`) is the shape: a module folder below the root, the
source key, the dependency string and the `packages/` folder to rename, and an import site in the code. Apply wrote nothing because each
of those was `needs_manual: unsupported edit`. Now the pin move writes the three manifest edits and the engine moves every import it can
prove, in the same transaction; a site it cannot prove waits as a named step, and the whole move with it.
"""

from __future__ import annotations

import hashlib
import sys
from typing import TYPE_CHECKING

import pytest
from blueprint import receipt, receipt_record, shelf_sources, status, upgrade_steps

from packages.blueprint.tests.apply_plan_support import fake_the_cli_tools

if TYPE_CHECKING:
    from pathlib import Path

    from blueprint.testing import Repo

_GIT = 'git = "https://github.com/yoselabs/shelf"'
_AUTO = "stack.shelf-renamed-imports"
_HAND = "stack.shelf-renamed-imports-by-hand"
_CONFIG = "backend/src/app/jobsdk/config.py"


def _manifest(*, key: str = "settings-base", dependency: str = "settings-base", folder: str | None = None) -> str:
    return (
        '[project]\nname = "app"\nversion = "0"\nrequires-python = ">=3.12"\n'
        f'dependencies = ["any-agent", "{dependency}", "pydantic-settings>=2.5,<3"]\n'
        f'[tool.uv.sources]\nany-agent = {{ {_GIT}, subdirectory = "packages/any-agent", tag = "blueprint-v1" }}\n'
        f'{key} = {{ {_GIT}, subdirectory = "packages/{folder or key}", tag = "blueprint-v1" }}\n'
    )


def _uv_that_runs_only_ruff(repo: Repo, *, runs: bool = True) -> None:
    """The repo's `uv run --offline --project <folder> ruff ...` answers with this interpreter's ruff; any other `uv` call exits 1."""
    ruff = f'shift 5; exec {sys.executable} -m ruff "$@"'
    gone = 'echo "error: Project directory $4 does not exist" >&2; exit 2'  # a relative --project is read from uv's own cwd
    probe = '[ "$1 $2 $3 $5" = "run --offline --project ruff" ]'
    body = f'#!/bin/sh\nif {probe} && [ {int(runs)} = 1 ]; then [ -d "$4" ] || {{ {gone}; }}; {ruff}; fi\nexit 1\n'
    (repo.bin_dir / "uv").write_text(body, encoding="utf-8")
    (repo.bin_dir / "uv").chmod(0o755)


@pytest.fixture(autouse=True)
def _the_cli_runs_with_the_repos_fake_tools(repo: Repo, monkeypatch: pytest.MonkeyPatch) -> None:
    _uv_that_runs_only_ruff(repo)
    fake_the_cli_tools(repo, monkeypatch)
    monkeypatch.setattr(shelf_sources, "snapshot_tag", lambda: "blueprint-v2")


def _a2kay(
    repo: Repo, code: str = "from settings_base import SecretsFileModeError, SecretsFileSource\n", manifest: str | None = None
) -> None:
    repo.write("backend/pyproject.toml", manifest or _manifest())
    repo.write("backend/uv.lock", "version = 1\n")
    repo.write(_CONFIG, code)
    repo.write(".config/blueprint.toml", "")
    repo.commit()


def _found(repo: Repo) -> status.Status:
    planned = status.judged(repo.root, repo.env, audit=False, concern=None)
    return status.build(repo.root, repo.env, planned.run, planned.fixable)


def _failing(found: status.Status) -> set[str]:
    return {row.id for row in found.run.rows if row.verdict.is_bad}


def _tree(root: Path) -> dict[str, str]:
    return {
        p.relative_to(root).as_posix(): hashlib.sha256(p.read_bytes()).hexdigest()
        for p in sorted(root.rglob("*"))
        if p.is_file() and ".git/" not in p.as_posix()
    }


def test_the_plan_shows_the_import_edit_and_the_pin_move_is_not_blocked(repo: Repo) -> None:
    _a2kay(repo)
    shown = status.text(_found(repo))
    assert "needs_manual" not in shown
    assert "blocked: shelf pins" not in shown
    assert f"--- a/{_CONFIG}" in shown
    assert "-from settings_base import SecretsFileModeError, SecretsFileSource" in shown
    assert "+from layered_config.env import SecretsFileModeError, SecretsFileSource" in shown
    assert "would write: shelf pins to blueprint-v2" in shown


def test_apply_renames_the_source_the_dependency_and_the_folder_and_moves_the_import_in_one_apply_and_the_second_plan_is_empty(
    repo: Repo,
) -> None:
    _a2kay(repo)
    status.apply(repo.root, repo.env, _found(repo).digest)
    manifest = (repo.root / "backend/pyproject.toml").read_text()
    assert 'dependencies = ["any-agent", "layered-config", "pydantic-settings>=2.5,<3"]' in manifest
    assert f'layered-config = {{ {_GIT}, subdirectory = "packages/layered-config", tag = "blueprint-v2" }}' in manifest
    assert "settings-base" not in manifest
    assert (repo.root / _CONFIG).read_text() == "from layered_config.env import SecretsFileModeError, SecretsFileSource\n"
    again = _found(repo)
    assert not {_AUTO, _HAND} & _failing(again)
    shown = status.text(again)
    assert "shelf pins" not in shown
    assert "settings_base" not in shown


def test_a_dependency_renamed_by_hand_with_the_old_import_left_is_still_red_and_apply_moves_the_import(repo: Repo) -> None:
    _a2kay(repo, manifest=_manifest(key="layered-config", dependency="layered-config"))
    found = _found(repo)
    assert f"fix {_AUTO}" in status.text(found)  # the plan judges what apply leaves: this row is fixed by it
    status.apply(repo.root, repo.env, found.digest)
    assert (repo.root / _CONFIG).read_text().startswith("from layered_config.env import")
    assert _AUTO not in _failing(_found(repo))


def test_a_repo_with_its_own_module_of_that_name_is_left_alone(repo: Repo) -> None:
    _a2kay(repo, manifest=_manifest(key="any-llm", dependency="any-llm"), code="from settings_base import X\n")
    assert not {_AUTO, _HAND} & _failing(_found(repo))


def test_a_site_only_an_agent_can_move_blocks_the_whole_move_with_the_steps_and_writes_nothing(
    repo: Repo, capsys: pytest.CaptureFixture[str]
) -> None:
    _a2kay(repo, code='from settings_base.sub import A\nload = importlib.import_module("settings_base")\n')
    found = _found(repo)
    shown = status.text(found)
    assert _HAND in _failing(found)
    assert f"{_CONFIG}:1 `from settings_base.sub import`: `settings_base.sub` is a submodule" in shown
    assert f'{_CONFIG}:2 `"settings_base"`: a string names the old module' in shown
    assert "blocked: shelf pins" in shown
    assert "needs the step it names" in shown
    before = _tree(repo.root)
    capsys.readouterr()
    assert status.apply(repo.root, repo.env, found.digest) == 2
    assert _tree(repo.root) == before
    assert capsys.readouterr().err.rstrip().endswith("apply: nothing written")


def test_once_the_agent_has_edited_the_sites_the_pin_moves_and_the_rows_are_gone(repo: Repo) -> None:
    _a2kay(repo, code="from settings_base.sub import A\n")
    assert _HAND in _failing(_found(repo))
    (repo.root / _CONFIG).write_text("from layered_config.env.sub import A\nfrom settings_base import B\n", encoding="utf-8")
    repo.commit()
    found = _found(repo)
    assert _HAND not in _failing(found)
    assert "blocked: shelf pins" not in status.text(found)
    status.apply(repo.root, repo.env, found.digest)
    assert (repo.root / _CONFIG).read_text() == "from layered_config.env import B\nfrom layered_config.env.sub import A\n"
    assert not {_AUTO, _HAND} & _failing(_found(repo))


def test_a_failure_after_the_writes_puts_the_python_file_back_with_the_manifest(
    repo: Repo, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    _a2kay(repo)
    before = _tree(repo.root)
    finish = receipt_record.Recorder.finish

    def finish_then_a_late_write(self: receipt_record.Recorder) -> None:
        finish(self)
        for rel in self.kept:
            path = repo.root / rel
            path.write_text(path.read_text(encoding="utf-8") + "\n# written after the receipt\n", encoding="utf-8")
            break

    monkeypatch.setattr(receipt_record.Recorder, "finish", finish_then_a_late_write)
    monkeypatch.setattr(upgrade_steps, "run_process", lambda *_a, **_k: None)
    capsys.readouterr()
    assert status.apply(repo.root, repo.env, _found(repo).digest) != 0
    assert _tree(repo.root) == before
    assert not (repo.root / receipt.FILE).exists()


_UNSORTED_AFTER_MOVE = "from pathlib import Path\n\nfrom pydantic import BaseModel\nfrom settings_base import SecretsFileSource\n"
_SORTED_AFTER_MOVE = "from pathlib import Path\n\nfrom layered_config.env import SecretsFileSource\nfrom pydantic import BaseModel\n"


def test_the_moved_import_lands_in_its_sorted_place_so_the_repos_own_lint_stays_green(repo: Repo) -> None:
    # a2kay on 0.44.2 (shelf-nbmm.201): `from layered_config.env` stayed where `settings_base` was, and ruff failed unsorted-imports.
    _a2kay(repo, _UNSORTED_AFTER_MOVE)
    status.apply(repo.root, repo.env, _found(repo).digest)
    assert (repo.root / _CONFIG).read_text() == _SORTED_AFTER_MOVE


def test_only_the_files_the_rename_touched_are_sorted(repo: Repo) -> None:
    _a2kay(repo, _UNSORTED_AFTER_MOVE)
    untouched = "import sys\nimport os\n"
    repo.write("backend/src/app/other.py", untouched)
    repo.commit()
    status.apply(repo.root, repo.env, _found(repo).digest)
    assert (repo.root / "backend/src/app/other.py").read_text() == untouched


def test_when_ruff_cannot_run_the_apply_puts_everything_back_and_prints_the_command(repo: Repo, capsys: pytest.CaptureFixture[str]) -> None:
    _a2kay(repo, _UNSORTED_AFTER_MOVE)
    _uv_that_runs_only_ruff(repo, runs=False)
    before = _tree(repo.root)
    capsys.readouterr()
    assert status.apply(repo.root, repo.env, _found(repo).digest) != 0
    assert _tree(repo.root) == before
    shown = capsys.readouterr()
    assert (
        "cd backend && uv run --offline --project . ruff check --no-cache --select I --fix-only src/app/jobsdk/config.py"
        in shown.out + shown.err
    )
    assert "cd backend && uv sync --locked" in shown.out + shown.err


def test_the_sort_runs_from_the_repo_when_the_process_stands_in_another_checkout(
    repo: Repo, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    # a2kay on 0.44.3 (shelf-nbmm.202): the pinned engine runs from a scratch checkout with `--repo`; `--project backend` was no folder.
    _a2kay(repo, _UNSORTED_AFTER_MOVE)
    elsewhere = tmp_path / "scratch-checkout"
    elsewhere.mkdir()
    monkeypatch.chdir(elsewhere)
    status.apply(repo.root, repo.env, _found(repo).digest)
    assert (repo.root / _CONFIG).read_text() == _SORTED_AFTER_MOVE
