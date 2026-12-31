from __future__ import annotations

import os
import shutil
import tomllib
from datetime import date
from typing import TYPE_CHECKING

import pytest
from blueprint.config import SettingsConfig
from python.blueprint.tests.apply_support import apply_plan

from blueprint import floor, floor_adoption, init, runner, status

if TYPE_CHECKING:
    from pathlib import Path

    from blueprint.testing import Repo


_PYPROJECT = '[project]\nname = "x"\nversion = "0"\nrequires-python = ">=3.12"\n'
pytestmark = pytest.mark.usefixtures("_dependency_commands")


@pytest.fixture
def _dependency_commands(repo: Repo) -> None:
    for tool in ("uv", "pnpm"):
        path = repo.bin_dir / tool
        path.write_text("#!/bin/sh\nexit 0\n", encoding="utf-8")
        path.chmod(0o755)


def _python_repo(repo: Repo) -> None:
    repo.write("pyproject.toml", _PYPROJECT)
    repo.write("uv.lock", "")


def test_node_apply_creates_a_hidden_pin_project_and_reuses_it(repo: Repo) -> None:
    repo.write("package.json", '{"name":"web","dependencies":{"express":"5"}}')
    written = _written(repo)
    assert isinstance(written, list)
    manifest = repo.root / ".config/checks/pyproject.toml"
    data = tomllib.loads(manifest.read_text())
    assert "blueprint" in data["dependency-groups"]["dev"]
    assert data["tool"]["uv"]["sources"]["blueprint"]["tag"].startswith("blueprint-v")
    assert not (repo.root / "checks").exists()
    assert "uv run --project .config/checks " in (repo.root / ".config/blueprint/base.just").read_text()
    assert _written(repo) == []


def _init(repo: Repo, *, hooks: bool = False, beads: bool = False) -> int:
    return apply_plan(repo.root, repo.env, hooks=hooks, beads=beads)


def _written(repo: Repo, *, hooks: bool = False, beads: bool = False, root: Path | None = None) -> list[str] | int:
    return init.write_plan(root or repo.root, repo.env, frozenset(), SettingsConfig(beads=beads, no_hooks=not hooks))


def _left(repo: Repo) -> set[str]:
    return {r.id for r in runner.run(repo.root, env=dict(repo.env)).rows if r.verdict.is_bad}


def test_detect_names_the_stacks_and_the_files_it_read_before_anything_is_written(repo: Repo) -> None:
    _python_repo(repo)
    before = {p for p in repo.root.rglob("*") if ".git/" not in p.as_posix()}
    found = status.build(repo.root, repo.env, runner.run(repo.root, env=dict(repo.env)))
    assert "stacks: python-uv (pyproject.toml, uv.lock)" in found.detected[0]
    assert {p for p in repo.root.rglob("*") if ".git/" not in p.as_posix()} == before


def test_the_hook_install_plan_discloses_the_shared_git_directory(repo: Repo) -> None:
    _python_repo(repo)
    steps = init.plan_steps(repo.root, ("python-uv",), repo.env, hooks=True, beads=False, drift=[])
    step = next(step for step in steps if step.startswith("the hook config"))
    assert "shared git directory" in step
    assert "every worktree" in step
    assert "coordinator" in step
    assert not (repo.root / ".config/pre-commit-config.yaml").exists()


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


def test_an_existing_ruff_file_and_pyrefly_file_keep_their_lines_and_gain_the_floor_and_are_never_shadowed(repo: Repo) -> None:
    _python_repo(repo)
    repo.write("ruff.toml", '[lint]\nselect = ["E"]\n')
    repo.write("pyrefly.toml", "# mine\n")
    repo.write("a.py", "")
    _init(repo)
    assert (repo.root / "ruff.toml").read_text() == 'extend = ".config/blueprint/ruff.base.toml"\n[lint]\nselect = ["E"]\n'
    assert (repo.root / "pyrefly.toml").read_text() == "# mine\n"
    data = tomllib.loads((repo.root / "pyproject.toml").read_text())
    assert "ruff" not in data.get("tool", {})
    assert data["tool"]["pyrefly"] == {"extends": ".config/blueprint/pyrefly.base.toml"}, "the gate reads pyrefly from the manifest"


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


def test_an_existing_hook_config_is_kept(repo: Repo) -> None:
    _python_repo(repo)
    repo.write(".pre-commit-config.yaml", "repos: []\n")
    _init(repo, hooks=True)
    assert (repo.root / ".pre-commit-config.yaml").read_text() == "repos: []\n"
    assert not (repo.root / ".config/pre-commit-config.yaml").exists()


def test_an_existing_hook_config_in_config_is_kept(repo: Repo) -> None:
    _python_repo(repo)
    repo.write(".config/pre-commit-config.yaml", "repos: []\n")
    _init(repo, hooks=True)
    assert (repo.root / ".config/pre-commit-config.yaml").read_text() == "repos: []\n"
    assert not (repo.root / ".pre-commit-config.yaml").exists()


def test_the_output_ends_with_the_rows_it_could_not_set_up(repo: Repo) -> None:
    _python_repo(repo)
    assert _init(repo) == 0
    assert "stack.python-uv.python-pin" in _left(repo)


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


def _fake(repo: Repo, name: str, version_out: str, log: bool = True) -> None:
    calls = repo.bin_dir / f"{name}.calls"
    body = f'#!/bin/sh\necho "$@" >> "{calls}"\n' if log else "#!/bin/sh\n"
    (repo.bin_dir / name).write_text(body + f'case "$1" in --version|version) echo "{version_out}";; esac\n')
    (repo.bin_dir / name).chmod(0o755)


def test_beads_opt_in_runs_bd_init_without_hooks_and_the_suggestion_goes(repo: Repo) -> None:
    _python_repo(repo)
    repo.write("pyproject.toml", _PYPROJECT + '[dependency-groups]\ndev = ["blueprint"]\n')
    _fake(repo, "bd", "bd version 1.3.1 (abc)")
    assert _init(repo, beads=True) == 0
    assert (repo.bin_dir / "bd.calls").read_text().splitlines()[0] == "init --skip-hooks"
    notes = "\n".join(init.setup_notes(repo.root, repo.env, hooks=False, beads=True))
    assert "beads = true" not in notes


def test_beads_opt_in_in_a_linked_worktree_never_runs_bd_init_it_would_write_into_the_main_checkout(repo: Repo, tmp_path: Path) -> None:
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
    repo.write("pyproject.toml", _PYPROJECT + '[dependency-groups]\ndev = ["blueprint"]\n')
    _fake(repo, "bd", "bd version 1.3.1 (abc)")
    _init(repo)
    assert not (repo.bin_dir / "bd.calls").exists()


def test_mise_toml_is_written_from_the_versions_of_the_tools_on_path(repo: Repo) -> None:
    _python_repo(repo)
    repo.write("pyproject.toml", _PYPROJECT + '[dependency-groups]\ndev = ["blueprint"]\n')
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
    repo.write("pyproject.toml", _PYPROJECT + '[dependency-groups]\ndev = ["blueprint"]\n')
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
    repo.write("pyproject.toml", _PYPROJECT + '[dependency-groups]\ndev = ["blueprint"]\n')
    (repo.bin_dir / "git").symlink_to(shutil.which("git") or "git")
    repo.env["PATH"] = str(repo.bin_dir)
    _init(repo)
    assert not (repo.root / ".config" / "mise.toml").exists()
    assert "stack.tool-pins" in _left(repo)


def test_init_writes_no_compose_policy_for_a_repo_that_is_not_deployed(repo: Repo) -> None:
    repo.write("compose.yml", "services:\n  db:\n    image: postgres:17\n")
    _init(repo)
    assert not (repo.root / "policy/compose.rego").exists()


def test_init_runs_the_engine_policy_without_copying_it_for_a_deployed_repo(repo: Repo) -> None:
    repo.write("compose.yml", "services:\n  db:\n    image: postgres:17\n")
    repo.write("docs/blueprint/blueprint.toml", '[profile]\nkind = "infrastructure"\ntraits = ["deployed"]\n')
    _init(repo)
    assert not (repo.root / "policy/compose.rego").exists()
    assert "blueprint.compose_safety" in (repo.root / ".config/blueprint/images.just").read_text()


def test_a_fresh_uv_package_gets_gate_dependencies_without_the_shelfs_own_paths(repo: Repo) -> None:
    repo.write("pyproject.toml", _PYPROJECT + '\n[build-system]\nrequires = ["uv_build>=0.13.0,<0.14.0"]\nbuild-backend = "uv_build"\n')
    repo.write("uv.lock", "")
    _init(repo)
    data = tomllib.loads((repo.root / "pyproject.toml").read_text())
    assert any(dep.startswith("gate-runner==") for dep in data["dependency-groups"]["dev"])
    assert data["tool"]["coverage"]["run"] == {"source": ["src"], "data_file": ".cache/coverage"}
    assert data["tool"]["blueprint"]["test"]["floor"] == 65
    written = "".join(p.read_text() for p in (repo.root / ".config/blueprint").glob("*.just")) + (repo.root / "justfile").read_text()
    for shelf_only in ("catalog", "use-cases", "ledger", "conftest.py", "packages tools"):
        assert shelf_only not in written
    assert not (repo.root / "packages").exists()
    assert not (repo.root / "tools").exists()


def test_a_repo_without_a_python_project_is_told_the_gate_needs_one_before_anything_is_written(repo: Repo) -> None:
    repo.write("package.json", '{"name": "x", "version": "1.0.0", "private": true}\n')
    notes = "\n".join(init.setup_notes(repo.root, repo.env, hooks=False, beads=False))
    assert "needs:" in notes
    assert "No module named gate_runner" in notes
    _python_repo(repo)
    again = "\n".join(init.setup_notes(repo.root, repo.env, hooks=False, beads=False))
    assert "needs:" not in again


def test_the_needs_line_checks_the_project_folder_the_gate_names(repo: Repo) -> None:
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
        "entry: uv run --project backend --frozen blueprint task-sync",
        "entry: uv run --project backend --frozen blueprint task-sync",
        "entry: uv run --project backend --frozen blueprint gate hook",
        (
            "entry: uv run --project backend --frozen python -m gate_runner pre-push --gate check "
            "-- uv run --project backend --frozen just check"
        ),
    ]
    assert "five `uv run` starts" in config


def test_configs_below_the_root_gain_the_floor_and_a_second_apply_writes_nothing(repo: Repo) -> None:
    repo.write("backend/pyproject.toml", _PYPROJECT + "[tool.ruff]\nline-length = 100\n")
    repo.write("backend/uv.lock", "")
    repo.write("backend/a.py", "")
    repo.write("ui/package.json", '{"name":"ui"}')
    repo.write("ui/biome.json", "{}\n")
    repo.write("ui/a.ts", "export {};\n")
    repo.declare_module("ui")
    repo.declare_module("backend", "python")
    assert _init(repo) == 0
    assert tomllib.loads((repo.root / "backend/pyproject.toml").read_text())["tool"]["ruff"]["line-length"] == 100
    assert floor.problems(repo.root, date(2026, 12, 25)) == []
    assert _written(repo) == []


_ADOPTION_DAY = date(2026, 12, 25)
_PROJECT = '[project]\nname = "c"\nversion = "0.1.0"\n\n'
_PYREFLY = '[tool.pyrefly]\nextends = ".config/blueprint/pyrefly.base.toml"\n'
_ADOPTING = '[tool.ruff]\nextend = ".config/blueprint/ruff.base.toml"\n\n[tool.ruff.lint]\nignore = ["T201"]\n\n'
_OLD_PIN = (
    '[tool.uv.sources]\nblueprint = { git = "https://github.com/yoselabs/shelf", subdirectory = "packages/blueprint", '
    'tag = "blueprint-v0.1.0" }\n\n'
)


def _consumer(repo: Repo) -> None:
    for name, text in floor.bases().items():
        repo.write(f".config/blueprint/{name}", text)
    repo.write("src/c/__init__.py", "")


_GENERATED = (
    '[[tool.blueprint.gate.generated]]\nname = "api"\ncommand = "mkdir -p {out}/web/src && cp schema.ts {out}/web/src/gen.ts"\n'
    'outputs = ["web/src/gen.ts"]\n\n'
)
_PNPM = '#!/bin/sh\nif [ "$1 $2" = "run build" ]; then mkdir -p dist && cp src/gen.ts dist/gen.js; fi\n'


@pytest.mark.parametrize("committed", [False, True])
def test_adoption_rebuilds_only_uncommitted_outputs_after_regenerating_sources(
    repo: Repo, tmp_path_factory: pytest.TempPathFactory, monkeypatch: pytest.MonkeyPatch, *, committed: bool
) -> None:
    _consumer(repo)
    repo.write("pyproject.toml", _PROJECT + _OLD_PIN + _ADOPTING + _PYREFLY + _GENERATED)
    repo.write(".config/blueprint.toml", '[[module]]\npath = "web"\nstack = "node"\nbuild = "web/dist"\n')
    repo.write("web/package.json", '{"name": "web"}\n')
    repo.write("web/pnpm-lock.yaml", "")
    repo.write("web/vite.config.ts", "export default {};\n")
    repo.write("web/src/gen.ts", "export const api = 1;\n")
    repo.write("schema.ts", "export const api = 2;\n")
    repo.write(".gitignore", "node_modules/\n" + ("" if committed else "web/dist/\n"))
    if committed:
        repo.write("web/dist/gen.js", "export const api = 1;\n")
    repo.commit()
    (repo.root / "web" / "node_modules").mkdir()
    tools = tmp_path_factory.mktemp("tools")
    for name, script in (("pnpm", _PNPM), ("tsc", "#!/bin/sh\n")):
        (tools / name).write_text(script, encoding="utf-8")
        (tools / name).chmod(0o755)
    monkeypatch.setenv("PATH", f"{tools}{os.pathsep}{os.environ['PATH']}")
    assert floor_adoption.run(repo.root, _ADOPTION_DAY, repo.env).error == ""
    expected = "export const api = 1;\n" if committed else "export const api = 2;\n"
    assert (repo.root / "web/dist/gen.js").read_text(encoding="utf-8") == expected


_CONTRACTS = """[tool.importlinter]
root_package = "c"

[[tool.importlinter.contracts]]
name = "core never imports web"
type = "forbidden"
source_modules = ["c.core"]
forbidden_modules = ["c.web"]

[[tool.importlinter.contracts]]
name = "no cycles"
type = "acyclic_siblings"
ancestors = ["c"]

"""


def _hidden_debt(repo: Repo) -> None:
    _consumer(repo)
    repo.write("pyproject.toml", _PROJECT + _OLD_PIN + _ADOPTING + _PYREFLY + _CONTRACTS)
    for name in ("core/__init__.py", "web/__init__.py", "data/d.py"):
        repo.write(f"src/c/{name}", "")
    repo.write("src/c/web/view.py", "import c.core.samples.s\n")
    repo.write("src/c/core/samples/s.py", "import c.web.view\n")
    repo.commit()


_EXPOSED = "src/c/core/samples/__init__.py newly breaks import contract"


def test_the_plan_names_the_contracts_a_package_marker_newly_breaks_and_writes_nothing(repo: Repo) -> None:
    _hidden_debt(repo)
    said = "\n".join(init.plan_steps(repo.root, ("python-uv",), repo.env, hooks=False, beads=False))
    assert f"{_EXPOSED} `core never imports web`" in said
    assert f"{_EXPOSED} `no cycles`" in said
    assert "src/c/data/__init__.py newly" not in said
    assert not (repo.root / "src/c/core/samples/__init__.py").exists()


def test_the_adoption_keeps_the_marker_and_names_the_contract_it_newly_breaks(repo: Repo, capsys: pytest.CaptureFixture[str]) -> None:
    _hidden_debt(repo)
    repo.write("pyproject.toml", _PROJECT + _ADOPTING + _PYREFLY + _CONTRACTS)
    repo.commit()
    assert floor_adoption.apply(repo.root, repo.env, _ADOPTION_DAY) == ""
    assert f"{_EXPOSED} `core never imports web`" in capsys.readouterr().out
    assert (repo.root / "src/c/core/samples/__init__.py").is_file()
