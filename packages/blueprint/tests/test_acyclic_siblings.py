from __future__ import annotations

import configparser
from itertools import pairwise
from typing import TYPE_CHECKING

import pytest
from blueprint.__main__ import main
from blueprint.import_cycles import cycles
from blueprint.model import Verdict
from blueprint.runner import run
from blueprint.tools.importlinter import read_config
from hypothesis import given, settings
from hypothesis import strategies as st

if TYPE_CHECKING:
    from blueprint.testing import Repo

_ROW = "stack.python-uv.acyclic-siblings"
_PROJECT = '[project]\nname = "x"\nrequires-python = ">=3.12"\n'
_OTHER = '[tool.importlinter]\nroot_package = "app"\n[[tool.importlinter.contracts]]\nname = "l"\ntype = "forbidden"\n'


def _contract(*ancestors: str, kind: str = "acyclic_siblings") -> str:
    listed = ", ".join(f'"{a}"' for a in ancestors)
    return f'{_OTHER}[[tool.importlinter.contracts]]\nname = "c"\ntype = "{kind}"\nancestors = [{listed}]\n'


def _row(repo: Repo, pyproject: str, *packages: str, folder: str = ""):
    repo.write(f"{folder}pyproject.toml", _PROJECT + pyproject)
    repo.write(f"{folder}uv.lock", "")
    for package in packages:
        repo.write(f"{folder}src/{package}/__init__.py", "")
    repo.commit()
    return next(r for r in run(repo.root, concern="stack", env=repo.env).rows if r.id == _ROW)


@pytest.mark.parametrize("ancestors", [("app",), ("app", "tools"), ("*",)])
def test_a_contract_naming_the_service_package_passes(repo: Repo, ancestors: tuple[str, ...]) -> None:
    assert _row(repo, _contract(*ancestors), "app").verdict is Verdict.PASSING


def test_no_contract_fails_and_prints_the_one_to_add(repo: Repo) -> None:
    row = _row(repo, _OTHER, "app")
    assert row.verdict is Verdict.FAILING
    assert '[[tool.importlinter.contracts]]\nname = "no import cycles between siblings"\ntype = "acyclic_siblings"\n' in row.remediation
    assert 'ancestors = ["app"]' in row.remediation


@pytest.mark.parametrize("ancestors", [("other",), ("app.core",), ("app_migrations",), ("ap",)])
def test_a_contract_over_another_package_fails(repo: Repo, ancestors: tuple[str, ...]) -> None:
    row = _row(repo, _contract(*ancestors), "app")
    assert row.verdict is Verdict.FAILING
    assert "app" in row.evidence


def test_each_package_of_a_service_needs_cover_and_only_the_missing_one_is_named(repo: Repo) -> None:
    row = _row(repo, _contract("app"), "app", "app_migrations")
    assert row.verdict is Verdict.FAILING
    assert row.evidence == "no `acyclic_siblings` contract in pyproject.toml covers app_migrations"
    assert 'ancestors = ["app_migrations"]' in row.remediation


def test_a_service_in_a_subfolder_is_judged_by_its_own_pyproject(repo: Repo) -> None:
    row = _row(repo, _OTHER, "app", folder="backend/")
    assert row.verdict is Verdict.FAILING
    assert "backend/pyproject.toml" in row.evidence


def test_the_ini_form_of_the_contract_is_read(repo: Repo) -> None:
    repo.write(
        ".importlinter", "[importlinter]\nroot_package = app\n[importlinter:contract:c]\ntype = acyclic_siblings\nancestors =\n    app\n"
    )
    assert _row(repo, "", "app").verdict is Verdict.PASSING


def test_no_import_linter_config_is_the_architecture_rows_finding(repo: Repo) -> None:
    assert _row(repo, "", "app").verdict is Verdict.NOT_APPLICABLE


_WORKSPACE = '[tool.uv.workspace]\nmembers = ["packages/*"]\n'


def _member(repo: Repo) -> None:
    repo.write("packages/lib/pyproject.toml", _PROJECT)
    repo.write("packages/lib/src/lib/__init__.py", "")


def test_a_uv_workspace_root_without_a_config_has_nothing_to_cover(repo: Repo) -> None:
    _member(repo)
    assert _row(repo, _WORKSPACE).verdict is Verdict.NOT_APPLICABLE


def test_a_uv_workspace_roots_config_covers_every_members_package(repo: Repo) -> None:
    _member(repo)
    row = _row(repo, _WORKSPACE + _OTHER.replace('"app"', '"lib"'))
    assert row.verdict is Verdict.FAILING
    assert row.evidence == "no `acyclic_siblings` contract in pyproject.toml covers lib"


def test_a_uv_workspace_root_naming_every_members_package_passes(repo: Repo) -> None:
    _member(repo)
    assert _row(repo, _WORKSPACE + _contract("lib").replace('root_package = "app"', 'root_package = "lib"')).verdict is Verdict.PASSING


def _cycles(repo: Repo, modules: dict[str, str], capsys: pytest.CaptureFixture[str]) -> tuple[int, str]:
    repo.write("pyproject.toml", _PROJECT + '[tool.importlinter]\nroot_package = "app"\n')
    for name, text in modules.items():
        repo.write(f"src/app/{name}.py", text)
    repo.commit()
    code = main(["gate", "cycles", "--repo", str(repo.root)])
    return code, capsys.readouterr().out


@pytest.mark.parametrize(
    ("modules", "cycle"),
    [
        ({"__init__": "from app.held import x\ny = 1\n", "held": "from app import y\nx = 1\n"}, "app.held -> app"),
        ({"__init__": "", "a": "from app.b import x\ny = 1\n", "b": "from app.a import y\nx = 1\n"}, "app.a -> app.b"),
        (
            {
                "__init__": "",
                "a": "from typing import TYPE_CHECKING\nif TYPE_CHECKING:\n    from app.b import X\ny = 1\n",
                "b": "from app.a import y\nX = int\n",
            },
            "app.a -> app.b",
        ),
        ({"__init__": "", "a": "def f():\n    from app import b\n", "b": "from app import a\n"}, "app.b -> app.a"),
    ],
)
def test_the_gate_step_refuses_a_cycle_between_modules(
    repo: Repo, capsys: pytest.CaptureFixture[str], modules: dict[str, str], cycle: str
) -> None:
    code, out = _cycles(repo, modules, capsys)
    assert code == 1
    assert cycle in out


def test_the_gate_step_passes_modules_that_import_one_way(repo: Repo, capsys: pytest.CaptureFixture[str]) -> None:
    code, _ = _cycles(repo, {"__init__": "from app.held import x\n", "held": "from app import leaf\nx = 1\n", "leaf": ""}, capsys)
    assert code == 0


_CLEAN = _contract("app")
_ROOT = 'root_package = "app"\n'


@pytest.mark.parametrize(
    ("pyproject", "named"),
    [
        (_CLEAN + 'ignore_imports = ["app.a -> app.b"]\n', "ignore_imports"),
        (_CLEAN + 'ignore_imports = "app.a -> app.b"\n', "ignore_imports"),
        (_CLEAN + 'skip_descendants = ["app.a"]\n', "skip_descendants"),
        (_CLEAN + "depth = 0\n", "depth"),
        (_CLEAN + "depth = 9\n", "depth"),
        (_CLEAN.replace(_ROOT, _ROOT + "exclude_type_checking_imports = true\n"), "exclude_type_checking_imports"),
        (_CLEAN.replace(_ROOT, _ROOT + 'contract_types = ["acyclic_siblings: app.lax.Contract"]\n'), "contract_types"),
        (_contract("*").replace(_ROOT, 'root_package = "other"\n'), "root_package"),
        (_contract("**").replace(_ROOT, 'root_packages = ["other"]\n'), "root_package"),
        (_contract("*").replace(_ROOT, _ROOT + 'root_packages = ["other"]\n'), "root_package"),
        (_CLEAN + '[[tool.importlinter.contracts]]\nname = "d"\ntype = "acyclic_siblings"\nancestors = ["app"]\ndepth = 1\n', "depth"),
    ],
)
def test_a_tools_own_escape_from_the_cycle_contract_fails(repo: Repo, pyproject: str, named: str) -> None:
    row = _row(repo, pyproject, "app")
    assert row.verdict is Verdict.FAILING
    assert named in row.evidence
    assert "blueprint exception add approval" in row.remediation
    assert "owner" in row.remediation


@pytest.mark.parametrize(
    "pyproject",
    [
        _CLEAN + "depth = 10\nignore_imports = []\nskip_descendants = []\n",
        _CLEAN.replace(_ROOT, _ROOT + "exclude_type_checking_imports = false\n"),
        _CLEAN.replace('type = "forbidden"\n', 'type = "forbidden"\nignore_imports = ["app.a -> app.b"]\n'),
    ],
)
def test_settings_that_narrow_nothing_pass(repo: Repo, pyproject: str) -> None:
    assert _row(repo, pyproject, "app").verdict is Verdict.PASSING


_INI_CLEAN = "[importlinter]\nroot_package = app\n[importlinter:contract:c]\ntype = acyclic_siblings\nancestors = app\n"


@pytest.mark.parametrize(
    ("name", "text", "named"),
    [
        (".importlinter", _INI_CLEAN + "ignore_imports =\n    app.a -> app.b\n", "ignore_imports"),
        (".importlinter", _INI_CLEAN + "depth = 1\n", "depth"),
        (".importlinter", _INI_CLEAN.replace("app\n[", "app\nexclude_type_checking_imports = True\n["), "exclude_type_checking_imports"),
        (".importlinter", _INI_CLEAN.replace("[importlinter:contract:c]", "[decoy]"), "covers app"),
        (
            ".importlinter",
            _INI_CLEAN.replace("app\n[", "app\ncontract_types =\n    other: app.lax.Other\n    acyclic_siblings: app.lax.Contract\n["),
            "contract_types",
        ),
        ("setup.cfg", _INI_CLEAN + "skip_descendants = app.a\n", "skip_descendants"),
    ],
)
def test_the_ini_forms_are_judged_as_import_linter_reads_them(repo: Repo, name: str, text: str, named: str) -> None:
    repo.write(name, text)
    row = _row(repo, _CLEAN, "app")
    assert row.verdict is Verdict.FAILING
    assert named in row.evidence
    assert name in row.evidence


def test_an_ini_file_the_tool_cannot_parse_is_named(repo: Repo) -> None:
    repo.write("setup.cfg", "no section header\n")
    row = _row(repo, _CLEAN, "app")
    assert row.verdict is Verdict.FAILING
    assert "setup.cfg" in row.evidence


def test_a_setup_cfg_without_import_linter_leaves_pyproject_in_charge(repo: Repo) -> None:
    repo.write("setup.cfg", "[metadata]\nname = x\n")
    assert _row(repo, _CLEAN, "app").verdict is Verdict.PASSING


@pytest.mark.parametrize("arguments", ["--contract layers", "--config other.toml", "other.ini", "rules/arch", "--no-logo rules"])
def test_a_gate_that_runs_a_chosen_part_of_the_contracts_fails(repo: Repo, arguments: str) -> None:
    repo.write("justfile", f"check:\n    uv run lint-imports {arguments}\n")
    row = _row(repo, _CLEAN, "app")
    assert row.verdict is Verdict.FAILING
    assert arguments.rsplit(maxsplit=1)[-1 if arguments.startswith("--no") else 0] in row.evidence


@pytest.mark.parametrize(
    "arguments",
    ["--cache-dir {{ justfile_directory() }}/.cache/import_linter", "--no-cache --verbose 2>&1", "> .cache/arch.log 2> .cache/err.log"],
)
def test_the_whole_run_passes(repo: Repo, arguments: str) -> None:
    repo.write("justfile", f"check:\n    uv run lint-imports {arguments}\n")
    assert _row(repo, _CLEAN, "app").verdict is Verdict.PASSING


@settings(derandomize=True, max_examples=200)
@given(st.text() | st.lists(st.sampled_from(["[importlinter]", "[importlinter:c]", "[x]", "a = b", " c", "%(d)s"])).map("\n".join))
def test_read_config_parses_any_ini_text_or_raises_the_parsers_error(text: str) -> None:
    try:
        found = read_config(lambda _: text, lambda _: {}, "")
    except configparser.Error:
        return
    assert found is None or found.file == "setup.cfg"


_NODES = st.sampled_from(["a", "b", "c", "d", "e"])


@settings(derandomize=True, max_examples=200, deadline=None)
@given(st.sets(st.tuples(_NODES, _NODES).filter(lambda e: e[0] != e[1])))
def test_cycles_reports_only_closed_import_chains_and_none_only_when_acyclic(edges: set[tuple[str, str]]) -> None:
    graph = {node: {b for a, b in edges if a == node} for node in "abcde"}
    found = cycles(graph)
    for chain in found:
        assert chain[0] == chain[-1]
        assert all(b in graph[a] for a, b in pairwise(chain))
    remaining = dict(graph)
    while sinks := [n for n, out in remaining.items() if not out & remaining.keys()]:
        for n in sinks:
            del remaining[n]
    assert bool(found) == bool(remaining)


def test_an_excluded_folder_of_a_flat_workspace_is_no_member_to_cover(repo: Repo) -> None:
    repo.write("base/pyproject.toml", _PROJECT)
    repo.write("base/src/base/__init__.py", "")
    repo.write("tools/pyproject.toml", _PROJECT)
    repo.write("tools/helper/__init__.py", "")
    workspace = '[tool.uv.workspace]\nmembers = ["*"]\nexclude = ["tools"]\n'
    assert _row(repo, workspace + _contract("base").replace('root_package = "app"', 'root_package = "base"')).verdict is Verdict.PASSING
