"""The write path of `blueprint apply`: write only what is missing; no shelf clone; never overwrite; the rows left stay audit rows."""

from __future__ import annotations

import shutil
import tomllib
from typing import TYPE_CHECKING

import pytest
from blueprint import init, runner, status
from blueprint.config import SettingsConfig

from packages.blueprint.tests.apply_support import apply_plan

if TYPE_CHECKING:
    from pathlib import Path

    from blueprint.testing import Repo

pytestmark = pytest.mark.slow(
    budget=60,
    reason="each run audits with about 30 real tool probes (0.4 s each): 12 s alone, 20 s beside a gate; a fake probe proves nothing",
)

_PYPROJECT = '[project]\nname = "x"\nversion = "0"\nrequires-python = ">=3.12"\n'


def _python_repo(repo: Repo) -> None:
    repo.write("pyproject.toml", _PYPROJECT)
    repo.write("uv.lock", "")


def _init(repo: Repo, *, hooks: bool = False, beads: bool = False) -> int:
    return apply_plan(repo.root, repo.env, hooks=hooks, beads=beads)


def _written(repo: Repo, *, hooks: bool = False, beads: bool = False, root: Path | None = None) -> list[str] | int:
    return init.write_plan(root or repo.root, repo.env, frozenset(), SettingsConfig(beads=beads, no_hooks=not hooks))


def _left(repo: Repo) -> set[str]:
    """The ids of the rows still failing after the write."""
    return {r.id for r in runner.run(repo.root, env=dict(repo.env)).rows if r.verdict.is_bad}


def test_detect_names_the_stacks_and_the_files_it_read_before_anything_is_written(repo: Repo) -> None:
    _python_repo(repo)
    before = {p for p in repo.root.rglob("*") if ".git/" not in p.as_posix()}
    found = status.build(repo.root, repo.env, runner.run(repo.root, env=dict(repo.env)))
    assert "stacks: python-uv (pyproject.toml, uv.lock)" in found.detected[0]
    assert {p for p in repo.root.rglob("*") if ".git/" not in p.as_posix()} == before


def test_it_writes_what_is_missing_and_a_second_run_writes_nothing(repo: Repo) -> None:
    _python_repo(repo)
    assert _init(repo) == 0
    assert (repo.root / ".config/blueprint/base.just").is_file()
    assert "import '.config/blueprint/base.just'" in (repo.root / "justfile").read_text()
    before = {p: p.read_bytes() for p in repo.root.rglob("*") if p.is_file() and ".git/" not in p.as_posix()}
    assert _written(repo) == []
    assert before == {p: p.read_bytes() for p in repo.root.rglob("*") if p.is_file() and ".git/" not in p.as_posix()}


def test_the_preset_tables_are_added_to_pyproject_and_it_stays_valid_toml(repo: Repo) -> None:
    _python_repo(repo)
    _init(repo)
    data = tomllib.loads((repo.root / "pyproject.toml").read_text())
    assert data["tool"]["ruff"]["extend"] == ".config/blueprint/ruff.base.toml"
    assert data["tool"]["pyrefly"]["extends"] == ".config/blueprint/pyrefly.base.toml"
    assert data["tool"]["shelf-size"]
    assert data["project"]["name"] == "x"


def test_an_existing_ruff_file_and_pyrefly_file_are_never_overwritten_or_shadowed(repo: Repo) -> None:
    _python_repo(repo)
    repo.write("ruff.toml", '[lint]\nselect = ["E"]\n')
    repo.write("pyrefly.toml", "# mine\n")
    _init(repo)
    assert (repo.root / "ruff.toml").read_text() == '[lint]\nselect = ["E"]\n'
    assert (repo.root / "pyrefly.toml").read_text() == "# mine\n"
    data = tomllib.loads((repo.root / "pyproject.toml").read_text())
    assert "ruff" not in data.get("tool", {})
    assert "pyrefly" not in data.get("tool", {})


def test_an_existing_pyproject_table_is_kept_exactly_as_written(repo: Repo) -> None:
    mine = _PYPROJECT + '\n[tool.ruff.lint]\nselect = ["E", "F"]  # my own\n'
    repo.write("pyproject.toml", mine)
    repo.write("uv.lock", "")
    _init(repo)
    text = (repo.root / "pyproject.toml").read_text()
    assert text.startswith(mine)
    assert tomllib.loads(text)["tool"]["ruff"]["lint"]["select"] == ["E", "F"]


def test_an_existing_justfile_keeps_its_recipes(repo: Repo) -> None:
    _python_repo(repo)
    repo.write("justfile", "mine:\n    echo mine\n")
    _init(repo)
    assert "mine:\n    echo mine\n" in (repo.root / "justfile").read_text()


def test_no_hooks_installs_no_hook_and_writes_no_hook_config(repo: Repo) -> None:
    _python_repo(repo)
    repo.fake_tool(repo.bin_dir / "prek", "ran")
    (repo.bin_dir / "prek").write_text(f'#!/bin/sh\necho "$@" >> "{repo.bin_dir}/prek.calls"\n')
    _init(repo, hooks=False)
    assert not (repo.root / ".config/pre-commit-config.yaml").exists()
    assert not (repo.root / ".pre-commit-config.yaml").exists()
    assert not (repo.bin_dir / "prek.calls").exists()
    assert any(note.startswith("hooks: off") for note in init.setup_notes(repo.root, repo.env, hooks=False, beads=False))


def test_hooks_write_the_config_and_run_prek_install(repo: Repo) -> None:
    _python_repo(repo)
    repo.fake_tool(repo.bin_dir / "prek", "ran")
    (repo.bin_dir / "prek").write_text(f'#!/bin/sh\necho "$@" >> "{repo.bin_dir}/prek.calls"\n')
    _init(repo, hooks=True)
    assert "gate" in (repo.root / ".config/pre-commit-config.yaml").read_text()
    assert not (repo.root / ".pre-commit-config.yaml").exists()
    assert "install -c .config/pre-commit-config.yaml" in (repo.bin_dir / "prek.calls").read_text().splitlines()


@pytest.mark.slow(
    budget=60,
    reason="a real `prek install` (hooks=True): 18 to 21 s alone here, over the 20 s default; a fake installer proves nothing",
)
def test_an_existing_hook_config_is_kept(repo: Repo) -> None:
    _python_repo(repo)
    repo.write(".pre-commit-config.yaml", "repos: []\n")
    _init(repo, hooks=True)
    assert (repo.root / ".pre-commit-config.yaml").read_text() == "repos: []\n"
    assert not (repo.root / ".config/pre-commit-config.yaml").exists()


@pytest.mark.slow(
    budget=60,
    reason="a real `prek install` (hooks=True): 18 to 21 s alone here, over the 20 s default; a fake installer proves nothing",
)
def test_an_existing_hook_config_in_config_is_kept(repo: Repo) -> None:
    _python_repo(repo)
    repo.write(".config/pre-commit-config.yaml", "repos: []\n")
    _init(repo, hooks=True)
    assert (repo.root / ".config/pre-commit-config.yaml").read_text() == "repos: []\n"
    assert not (repo.root / ".pre-commit-config.yaml").exists()


def test_the_output_ends_with_the_rows_it_could_not_set_up(repo: Repo) -> None:
    _python_repo(repo)
    assert _init(repo) == 0
    assert "stack.python-uv.python-pin" in _left(repo)  # no .python-version: the owner picks the version


def test_a_detected_stack_with_no_profile_is_an_error(
    repo: Repo, capsys: pytest.CaptureFixture[str], monkeypatch: pytest.MonkeyPatch
) -> None:
    _python_repo(repo)
    monkeypatch.setattr(init, "_profiled", lambda _stack: False)
    assert _init(repo) == 2
    assert "python-uv has no profile" in capsys.readouterr().err
    assert not (repo.root / "justfile").exists()


def test_a_repo_with_no_detectable_stack_is_an_error_that_writes_nothing(repo: Repo, capsys: pytest.CaptureFixture[str]) -> None:
    repo.write("notes.txt", "hello\n")
    assert _init(repo) == 2
    assert "no stack" in capsys.readouterr().err
    assert not (repo.root / "docs").exists()


def test_it_runs_from_the_installed_package_with_no_shelf_clone(tmp_path: Path) -> None:
    import inspect  # noqa: PLC0415

    source = inspect.getsource(init)
    assert "tools/onboard" not in source
    assert "SHELF_HOME" not in source


def _fake(repo: Repo, name: str, version_out: str, log: bool = True) -> None:
    calls = repo.bin_dir / f"{name}.calls"
    body = f'#!/bin/sh\necho "$@" >> "{calls}"\n' if log else "#!/bin/sh\n"
    (repo.bin_dir / name).write_text(body + f'case "$1" in --version|version) echo "{version_out}";; esac\n')
    (repo.bin_dir / name).chmod(0o755)


def test_beads_is_suggested_not_demanded(repo: Repo) -> None:
    _python_repo(repo)
    _init(repo)
    notes = "\n".join(init.setup_notes(repo.root, repo.env, hooks=False, beads=False))
    assert "beads = true" in notes


def test_beads_opt_in_runs_bd_init_without_hooks_and_the_suggestion_goes(repo: Repo) -> None:
    _python_repo(repo)
    _fake(repo, "bd", "bd version 1.3.1 (abc)")
    assert _init(repo, beads=True) == 0
    assert (repo.bin_dir / "bd.calls").read_text().splitlines()[0] == "init --skip-hooks"
    notes = "\n".join(init.setup_notes(repo.root, repo.env, hooks=False, beads=True))
    assert "beads = true" not in notes


def test_beads_opt_in_in_a_linked_worktree_never_runs_bd_init_it_would_write_into_the_main_checkout(repo: Repo, tmp_path: Path) -> None:
    """2026-12-15: bd init from a worktree created .beads in the main checkout and auto-committed editor files there."""
    _python_repo(repo)
    repo.commit()
    linked = tmp_path / "linked"
    repo.git("worktree", "add", "-b", "feature", str(linked))
    _fake(repo, "bd", "bd version 1.3.1 (abc)")
    written = _written(repo, beads=True, root=linked)
    assert isinstance(written, list)
    assert any("linked worktree" in row for row in written)
    assert not (repo.bin_dir / "bd.calls").exists() or "init" not in (repo.bin_dir / "bd.calls").read_text()


def test_without_the_flag_bd_is_never_run(repo: Repo) -> None:
    _python_repo(repo)
    _fake(repo, "bd", "bd version 1.3.1 (abc)")
    _init(repo)
    assert not (repo.bin_dir / "bd.calls").exists()


def test_mise_toml_is_written_from_the_versions_of_the_tools_on_path(repo: Repo) -> None:
    _python_repo(repo)
    _fake(repo, "uv", "uv 0.13.0 (abc 2026-01-01)")
    _fake(repo, "mise", "2026.1.1")
    _init(repo)
    data = tomllib.loads((repo.root / ".config" / "mise.toml").read_text())
    assert data["tools"]["uv"] == "0.13.0"
    assert (repo.bin_dir / "mise.calls").read_text().splitlines()[-1] == "lock"


def test_a_labelled_release_is_pinned_whole_not_truncated(repo: Repo) -> None:
    _python_repo(repo)
    _fake(repo, "uv", "uv 0.13.0-rc.1 (abc 2026-01-01)")
    _init(repo)
    assert tomllib.loads((repo.root / ".config" / "mise.toml").read_text())["tools"]["uv"] == "0.13.0-rc.1"


def test_unicode_digits_or_a_bare_pair_are_no_version_to_pin(repo: Repo) -> None:
    _python_repo(repo)
    _fake(repo, "uv", "uv \uff10.\uff11\uff13.\uff10 and 0.13 (abc)")
    _init(repo)
    written = repo.root / ".config" / "mise.toml"
    assert "uv" not in (tomllib.loads(written.read_text())["tools"] if written.exists() else {})


def test_an_existing_mise_toml_in_dot_config_is_kept(repo: Repo) -> None:
    _python_repo(repo)
    repo.write(".config/mise.toml", '[tools]\nuv = "0.9.0"\n')
    _fake(repo, "uv", "uv 0.13.0 (abc)")
    _init(repo)
    assert (repo.root / ".config" / "mise.toml").read_text() == '[tools]\nuv = "0.9.0"\n'
    assert not (repo.root / "mise.toml").exists()


def test_an_existing_mise_toml_is_kept(repo: Repo) -> None:
    _python_repo(repo)
    repo.write("mise.toml", '[tools]\nuv = "0.9.0"\n')
    _fake(repo, "uv", "uv 0.13.0 (abc)")
    _init(repo)
    assert (repo.root / "mise.toml").read_text() == '[tools]\nuv = "0.9.0"\n'


def test_a_tool_whose_version_cannot_be_read_stays_a_left_row(repo: Repo) -> None:
    _python_repo(repo)
    (repo.bin_dir / "git").symlink_to(shutil.which("git") or "git")
    repo.env["PATH"] = str(repo.bin_dir)
    _init(repo)
    assert not (repo.root / ".config" / "mise.toml").exists()
    assert "stack.tool-pins" in _left(repo)


def test_init_writes_no_compose_policy_for_a_repo_that_is_not_deployed(repo: Repo) -> None:
    # shelf-rabg: nothing runs policy/compose.rego in a repo that deploys nothing, and its rows are not applicable there.
    repo.write("compose.yml", "services:\n  db:\n    image: postgres:17\n")
    _init(repo)
    assert not (repo.root / "policy/compose.rego").exists()


def test_init_writes_the_compose_policy_for_a_deployed_repo(repo: Repo) -> None:
    # The deployed repo's architecture and tests rows read policy/*.rego, so it is the one repo init still writes it for.
    repo.write("compose.yml", "services:\n  db:\n    image: postgres:17\n")
    repo.write("docs/blueprint/blueprint.toml", '[profile]\nkind = "infrastructure"\ntraits = ["deployed"]\n')
    _init(repo)
    assert (repo.root / "policy/compose.rego").is_file()


def test_a_fresh_uv_package_gets_none_of_the_shelfs_own_dev_deps_or_paths(repo: Repo) -> None:
    """shelf-z1j: the old onboarding copied the shelf's dev group, its package paths and `source = [packages, tools]` into a consumer."""
    repo.write("pyproject.toml", _PYPROJECT + '\n[build-system]\nrequires = ["uv_build>=0.13.0,<0.14.0"]\nbuild-backend = "uv_build"\n')
    repo.write("uv.lock", "")
    _init(repo)
    data = tomllib.loads((repo.root / "pyproject.toml").read_text())
    assert "dependency-groups" not in data
    assert "coverage" not in data["tool"]
    written = "".join(p.read_text() for p in (repo.root / ".config/blueprint").glob("*.just")) + (repo.root / "justfile").read_text()
    for shelf_only in ("catalog", "use-cases", "ledger", "conftest.py", "packages tools"):
        assert shelf_only not in written
    assert not (repo.root / "packages").exists()
    assert not (repo.root / "tools").exists()


def test_a_repo_without_a_python_project_is_told_the_gate_needs_one_before_anything_is_written(repo: Repo) -> None:
    """2026-12-15: a node-only repo got a gate whose first run died with `No module named gate_runner`; init said nothing."""
    repo.write("package.json", '{"name": "x", "version": "1.0.0", "private": true}\n')
    notes = "\n".join(init.setup_notes(repo.root, repo.env, hooks=False, beads=False))
    assert "needs:" in notes
    assert "No module named gate_runner" in notes
    _python_repo(repo)
    again = "\n".join(init.setup_notes(repo.root, repo.env, hooks=False, beads=False))
    assert "needs:" not in again


def test_the_needs_line_checks_the_project_folder_the_gate_names(repo: Repo) -> None:
    """2026-12-18 (shelf-nbmm.142): backend/pyproject.toml existed and the gate runs `uv run --project backend`; the line still fired."""
    repo.write("backend/pyproject.toml", _PYPROJECT)
    repo.write("backend/uv.lock", "")
    assert "needs:" not in "\n".join(init.setup_notes(repo.root, repo.env, hooks=False, beads=False))


def test_hooks_in_a_module_folder_name_the_project_so_they_run_from_the_root(repo: Repo) -> None:
    repo.write("backend/pyproject.toml", _PYPROJECT)
    repo.write("backend/uv.lock", "")
    repo.fake_tool(repo.bin_dir / "prek", "ran")
    _init(repo, hooks=True)
    config = (repo.root / ".config/pre-commit-config.yaml").read_text()
    entries = [ln.strip() for ln in config.splitlines() if ln.strip().startswith("entry: uv run")]
    assert entries == [
        "entry: uv run --project backend --frozen blueprint gate hook",
        (
            "entry: uv run --project backend --frozen python -m gate_runner pre-push --gate check "
            "-- uv run --project backend --frozen just check"
        ),
    ]
    assert "five `uv run` starts" in config
