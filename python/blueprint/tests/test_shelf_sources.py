from __future__ import annotations

import tomllib
from importlib import metadata
from pathlib import Path
from typing import TYPE_CHECKING

import pytest
from blueprint.model import Verdict
from blueprint.runner import run
from python.blueprint.tests.apply_support import apply_plan

from blueprint import init, shelf_sources

if TYPE_CHECKING:
    from blueprint.testing import Repo

_ID = "stack.shelf-sources"
_URL = "https://github.com/yoselabs/shelf"


def _src(name: str, tag: str, url: str = _URL) -> str:
    return f'{name} = {{ git = "{url}", subdirectory = "packages/{name}", tag = "{tag}" }}\n'


def _pyproject(*sources: str, overrides: str = "") -> str:
    return '[project]\nname = "x"\nversion = "0"\nrequires-python = ">=3.12"\n\n[tool.uv.sources]\n' + "".join(sources) + overrides


def _row(repo: Repo) -> tuple[Verdict, str]:
    row = next(r for r in run(repo.root, concern="stack", env=repo.env).rows if r.id == _ID)
    return row.verdict, row.evidence


def test_sources_at_one_tag_and_one_spelling_pass(repo: Repo) -> None:
    repo.write("pyproject.toml", _pyproject(_src("any-a", "blueprint-v0.7.0"), _src("any-b", "blueprint-v0.7.0")))
    assert _row(repo)[0] is Verdict.PASSING


def test_mixed_tags_fail_naming_the_snapshot_tag(repo: Repo) -> None:
    repo.write("pyproject.toml", _pyproject(_src("any-a", "any-a-v0.2.0"), _src("any-b", "any-b-v0.1.0")))
    verdict, evidence = _row(repo)
    assert verdict is Verdict.FAILING
    assert shelf_sources.snapshot_tag() in evidence


def test_a_dot_git_spelling_fails(repo: Repo) -> None:
    repo.write("pyproject.toml", _pyproject(_src("any-a", "t"), _src("any-b", "t", _URL + ".git")))
    verdict, evidence = _row(repo)
    assert verdict is Verdict.FAILING
    assert "any-b" in evidence
    assert "any-a" not in evidence.split(";")[0]


def test_an_override_that_re_pins_a_shelf_package_fails(repo: Repo) -> None:
    pins = '\n[tool.uv]\noverride-dependencies = ["any-a>=0.1", "other>=1"]\n'
    repo.write("pyproject.toml", _pyproject(_src("any-a", "t"), overrides=pins))
    verdict, evidence = _row(repo)
    assert verdict is Verdict.FAILING
    assert "re-pins the shelf package any-a" in evidence
    assert "other" not in evidence


def test_a_repo_with_no_shelf_source_is_not_concerned(repo: Repo) -> None:
    repo.write("pyproject.toml", _pyproject())
    assert _row(repo)[0] is Verdict.NOT_APPLICABLE


@pytest.mark.parametrize(("name", "url"), [("any-agent", _URL), ("any-gate", _URL), ("any-agent", _URL + ".git")])
def test_apply_preserves_existing_pins(repo: Repo, name: str, url: str) -> None:
    repo.write("pyproject.toml", _pyproject())
    repo.write("uv.lock", "")
    apply_plan(repo.root, repo.env, hooks=False, beads=False)
    path = repo.root / "pyproject.toml"
    held = path.read_bytes().replace(
        b"[tool.uv.sources]\n",
        ("[tool.uv.sources]\n" + _src(name, "blueprint-v0.1", url) + _src("any-b", "blueprint-v0.1")).encode(),
    )
    path.write_bytes(held)
    apply_plan(repo.root, repo.env, hooks=False, beads=False)
    assert path.read_bytes() == held


def test_a_renamed_shelf_package_fails_naming_its_new_name(repo: Repo) -> None:
    repo.write("pyproject.toml", _pyproject(_src("any-gate", "blueprint-v0.7.0"), _src("any-b", "blueprint-v0.7.0")))
    verdict, evidence = _row(repo)
    assert verdict is Verdict.FAILING
    assert "any-gate was renamed gate-runner" in evidence


def test_a_renamed_package_whose_import_moved_names_the_import_edit(repo: Repo) -> None:
    repo.write("pyproject.toml", _pyproject(_src("settings-base", "blueprint-v0.7.0"), _src("any-b", "blueprint-v0.7.0")))
    _, evidence = _row(repo)
    assert "edit imports: `settings_base` -> `layered_config.env`" in evidence


def test_a_rename_without_an_import_row_names_no_import_edit() -> None:
    assert shelf_sources.import_edit("any-gate") == ""


def test_every_import_row_belongs_to_a_renamed_package_and_names_an_existing_module() -> None:
    root = shelf_sources.TABLE.parents[3]
    for old, moved in shelf_sources.renamed_imports().items():
        assert old in shelf_sources.renamed()
        module = root / shelf_sources.renamed()[old] / "src" / Path(*moved["new"].split("."))
        assert module.with_suffix(".py").is_file() or (module / "__init__.py").is_file()


def test_a_removed_package_held_at_its_own_tag_is_not_a_second_snapshot(repo: Repo) -> None:
    repo.write("pyproject.toml", _pyproject(_src("any-a", "blueprint-v0.7.0"), _src("argparse-mcp", "argparse-mcp-v0.1.0")))
    verdict, evidence = _row(repo)
    assert verdict is Verdict.FAILING
    assert "argparse-mcp was removed at 0.32.0 (use verbs)" in evidence
    assert "2 tags" not in evidence


def test_a_removed_package_alone_is_still_named_and_no_tag_complaint_follows(repo: Repo) -> None:
    repo.write("pyproject.toml", _pyproject(_src("argparse-mcp", "argparse-mcp-v0.1.0")))
    _, evidence = _row(repo)
    assert "no tag" not in evidence
    assert "argparse-mcp was removed" in evidence


def test_init_drift_ignores_a_removed_package_held_at_its_own_tag(repo: Repo) -> None:
    repo.write("pyproject.toml", _pyproject(_src("argparse-mcp", "argparse-mcp-v0.1.0")))
    steps = init.plan_steps(repo.root, (), repo.env, hooks=False, beads=False)
    assert not any("existing shelf pins differ" in step for step in steps)


def test_audit_remediation_directs_pin_changes_to_the_bare_report(repo: Repo) -> None:
    repo.write("pyproject.toml", _pyproject(_src("any-a", "any-a-v1"), _src("any-b", "any-b-v2")))
    row = next(r for r in run(repo.root, concern="stack", env=repo.env).rows if r.id == _ID)
    assert "bare `blueprint`" in row.remediation
    assert "blueprint init" not in row.remediation


def test_override_remediation_names_the_manifest_edit(repo: Repo) -> None:
    repo.write(
        "pyproject.toml",
        _pyproject(_src("any-agent", "blueprint-v1"), overrides='\n[tool.uv]\noverride-dependencies = ["any-agent>=1"]\n'),
    )
    row = next(r for r in run(repo.root, concern="stack", env=repo.env).rows if r.id == _ID)
    assert "pyproject.toml" in row.remediation
    assert "override-dependencies" in row.remediation
    assert "remove" in row.remediation


def test_the_map_has_no_name_that_is_both_renamed_and_removed() -> None:
    table = tomllib.loads(shelf_sources.TABLE.read_text())
    assert not set(table["renamed"]) & set(table["removed"])


def test_the_snapshot_tag_comes_from_the_checkouts_pyproject_when_blueprint_is_not_installed(monkeypatch: pytest.MonkeyPatch) -> None:

    def missing(_name: str) -> str:
        raise metadata.PackageNotFoundError

    monkeypatch.setattr(metadata, "version", missing)
    version = tomllib.loads((Path(shelf_sources.__file__).parents[2] / "pyproject.toml").read_text())["project"]["version"]
    assert shelf_sources.blueprint_version() == version
    assert version in shelf_sources.snapshot_tag()
