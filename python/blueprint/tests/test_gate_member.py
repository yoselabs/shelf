from __future__ import annotations

import json
from typing import TYPE_CHECKING

import pytest
from gate_runner.scope import member_invocation

from blueprint import gate_member, gate_test, gate_units

if TYPE_CHECKING:
    from pathlib import Path

    from blueprint.testing import Repo


def _workspace(root: Path) -> Path:
    folder = root / "python"
    folder.mkdir()
    (folder / "pyproject.toml").write_text('[tool.uv.workspace]\nmembers = ["*"]\nexclude = ["excluded"]\n')
    for name in ("one", "two", "excluded"):
        member = folder / name
        (member / "src").mkdir(parents=True)
        (member / "pyproject.toml").write_text(f'[project]\nname = "{name}"\nversion = "0"\n')
    return folder


@pytest.mark.parametrize(
    ("invoked", "expected"),
    [
        (".", None),
        ("python", None),
        ("docs", None),
        ("python/one", "one"),
        ("python/one/src", "one"),
        ("python/excluded", None),
        ("python/ones", None),
    ],
)
def test_only_declared_workspace_members_narrow_the_invocation(tmp_path: Path, invoked: str, expected: str | None) -> None:
    folder = _workspace(tmp_path)
    assert gate_member.selected(folder, {"GATE_INVOKED_FROM": str(tmp_path / invoked)}) == expected


def test_a_single_project_with_package_folders_is_unaffected(tmp_path: Path) -> None:
    (tmp_path / "pyproject.toml").write_text('[project]\nname = "app"\n')
    (tmp_path / "packages/one").mkdir(parents=True)
    (tmp_path / "packages/one/pyproject.toml").write_text('[project]\nname = "one"\n')
    assert gate_member.selected(tmp_path, {"GATE_INVOKED_FROM": str(tmp_path / "packages/one")}) is None


@pytest.mark.parametrize("where", ["python/one", "python/one/tests", "python", "python/tools/x", ".", "typescript/x"])
def test_recipe_and_runner_member_selection_agree(tmp_path: Path, where: str) -> None:
    folder = _workspace(tmp_path)
    invoked = tmp_path / where
    assert (gate_member.selected(folder, {"GATE_INVOKED_FROM": str(invoked)}) is not None) == member_invocation(tmp_path, invoked)


def test_member_format_and_file_selection_use_only_member_sources(repo: Repo) -> None:
    repo.write("pyproject.toml", '[tool.uv.workspace]\nmembers = ["one", "two"]\n')
    for name in ("one", "two"):
        repo.write(f"{name}/pyproject.toml", f'[project]\nname = "{name}"\nversion = "0"\n')
        repo.write(f"{name}/src/{name}/__init__.py", "value=  1\n")
    assert gate_member.files(repo.root, "one") == ["one/src/one/__init__.py"]
    assert gate_member.format_(repo.root, "one") == 0
    assert (repo.root / "one/src/one/__init__.py").read_text() == "value = 1\n"
    assert (repo.root / "two/src/two/__init__.py").read_text() == "value=  1\n"


@pytest.mark.parametrize("args", [None, "-m slow", "-k foo", "two/tests"])
def test_member_tests_keep_the_normal_suite_keys_and_explicit_overrides(tmp_path: Path, args: str | None) -> None:
    folder = _workspace(tmp_path)
    seen: list[tuple[list[str], str | None]] = []
    plan = "one/tests\tkey-one\ntwo/tests\tkey-two\n"

    def execute(cmd: list[str], *, cwd: Path, stdin: str | None, env: dict[str, str]) -> tuple[int, str]:
        seen.append((cmd, stdin))
        assert "GATE_INVOKED_FROM" not in env
        if stdin is None and args is None:
            assert "--all" in cmd
        return 0, plan if stdin is None else ""

    assert (
        gate_test.run(
            folder,
            env={"GATE_INVOKED_FROM": str(folder / "one/src")},
            receipts=tmp_path / "receipts.json",
            lease_root=tmp_path / "leases",
            pytest_args=args,
            whole=False,
            execute=execute,
            cache=tmp_path / "cache",
        )
        == 0
    )
    expected = (
        gate_units.with_settings("one/tests\tkey-one\n", gate_units.read_config(folder))
        if args is None
        else "two/tests\t\n"
        if args == "two/tests"
        else "one/tests\t\n"
    )
    assert seen[-1][1] == expected
    assert not any("one/tests" in word for word in seen[-1][0])


def test_release_tests_from_a_member_keep_the_workspace_floor(tmp_path: Path) -> None:
    folder = _workspace(tmp_path)
    with (folder / "pyproject.toml").open("a") as handle:
        handle.write('\n[tool.blueprint.test]\nfloor = 80\nmarks = "not slow"\n')
    seen: list[tuple[list[str], str | None]] = []

    def execute(cmd: list[str], *, cwd: Path, stdin: str | None, env: dict[str, str]) -> tuple[int, str]:
        seen.append((cmd, stdin))
        if stdin is not None:
            assert "COVERAGE_FILE" in env
        return 0, "one/tests\tkey-one\ntwo/tests\tkey-two\n" if stdin is None else ""

    assert (
        gate_test.run(
            folder,
            env={"GATE_INVOKED_FROM": str(folder / "one")},
            receipts=None,
            lease_root=None,
            whole=True,
            execute=execute,
            cache=tmp_path / "cache",
        )
        == 0
    )
    assert seen[1][1] == "one/tests\t\ntwo/tests\t\n"
    assert any("--cov" in word for cmd, _ in seen for word in cmd)


def test_member_slow_pass_uses_only_the_members_normal_key(tmp_path: Path) -> None:
    folder = _workspace(tmp_path)
    with (folder / "pyproject.toml").open("a") as handle:
        handle.write('\n[tool.blueprint.test]\nmarks = "not slow"\n')
    seen: list[str | None] = []

    def execute(cmd: list[str], *, cwd: Path, stdin: str | None, env: dict[str, str]) -> tuple[int, str]:
        seen.append(stdin)
        return 0, "one/tests\tkey-one\ntwo/tests\tkey-two\n" if stdin is None else ""

    assert (
        gate_test.run(
            folder,
            env={"GATE_INVOKED_FROM": str(folder / "one")},
            receipts=None,
            lease_root=None,
            whole=False,
            execute=execute,
            cache=tmp_path / "cache",
        )
        == 0
    )
    passes = json.loads(str(seen[-1]))
    assert len(passes) == 2
    assert all(p["plan"].startswith("one/tests\tkey-one-") and "two/tests" not in p["plan"] for p in passes)


def test_member_suite_uses_the_root_receipt_command_cwd_and_key(tmp_path: Path) -> None:
    folder = _workspace(tmp_path)
    calls: list[tuple[list[str], Path, str]] = []

    def execute(cmd: list[str], *, cwd: Path, stdin: str | None, env: dict[str, str]) -> tuple[int, str]:
        if stdin is None:
            return 0, "one/tests\tkey-one\ntwo/tests\tkey-two\n"
        calls.append((cmd, cwd, stdin))
        return 0, ""

    for invoked, args in ((folder, None), (folder / "one", None), (folder, "one")):
        assert (
            gate_test.run(
                folder,
                env={"GATE_INVOKED_FROM": str(invoked)},
                receipts=tmp_path / "receipts.json",
                lease_root=tmp_path / "leases",
                whole=False,
                execute=execute,
                cache=tmp_path / "cache",
                pytest_args=args,
            )
            == 0
        )
    root, member, named = calls
    assert root[:2] == member[:2]
    assert member[2] == root[2].splitlines(keepends=True)[0]
    assert named == member
