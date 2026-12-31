from __future__ import annotations

from typing import TYPE_CHECKING

import pytest
from blueprint.fixes.shelf_dependency import add_shelf_dependency
from blueprint.model import Context, Profile
from blueprint.shelf_dependency import has_dependency

from blueprint import shelf_sources

if TYPE_CHECKING:
    from pathlib import Path


@pytest.mark.parametrize("package", ["any-dev", "any-tasks"])
@pytest.mark.parametrize("folder", [".", "backend"])
def test_missing_dependency_is_added_from_the_snapshot_and_locked_as_a_tag(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, package: str, folder: str
) -> None:
    monkeypatch.setattr(shelf_sources, "snapshot_tag", lambda: "blueprint-v9")
    profile = Profile("app", (), (), ("python-uv",), None, stack_roots=(("python-uv", folder),))
    ctx = Context(tmp_path, profile, env={})
    path = tmp_path / ctx.py("pyproject.toml")
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text('[project]\nname = "app"\nversion = "0"\n')
    fix = add_shelf_dependency(ctx, package)
    assert fix is not None
    where: list[str] = [] if folder == "." else ["--directory", folder]
    reference = f"{package} @ git+https://github.com/yoselabs/shelf@blueprint-v9#subdirectory=python/{package}"
    assert fix.commands == [["uv", "add", *where, "--group", "dev", reference]]
    assert fix.after == [["uv", "lock", *where]]
    source = f'{package} = {{ git = "https://github.com/yoselabs/shelf", subdirectory = "python/{package}", rev = "blueprint-v9" }}\n'
    pinned = fix.edits[ctx.py("pyproject.toml")](source)
    assert pinned == source.replace('rev = "blueprint-v9"', 'tag = "blueprint-v9"')
    assert fix.edits[ctx.py("pyproject.toml")](pinned) == pinned
    assert path.read_text() == '[project]\nname = "app"\nversion = "0"\n'


@pytest.mark.parametrize("package", ["any-dev", "any-tasks"])
@pytest.mark.parametrize("spec", ["{package}", "{package}>=0.1", "{module}[testing]>=0.1"])
def test_held_dependency_needs_no_fix_even_without_a_session_spec(tmp_path: Path, package: str, spec: str) -> None:
    profile = Profile("app", (), (), ("python-uv",), None)
    ctx = Context(tmp_path, profile, env={})
    name = spec.format(package=package, module=package.replace("-", "_"))
    (tmp_path / "pyproject.toml").write_text(
        f'[dependency-groups]\ndev = ["pytest", "{name}"]\n[tool.uv.sources]\n'
        f'{package} = {{ git = "https://github.com/yoselabs/shelf", tag = "blueprint-v9" }}\n'
    )
    assert has_dependency(ctx, "pyproject.toml", package)
    assert add_shelf_dependency(ctx, package) is None


@pytest.mark.parametrize("package", ["any-dev", "any-tasks"])
@pytest.mark.parametrize(
    "manifest",
    [
        '[dependency-groups]\ndev = ["{package}"]\n',
        '[project]\ndependencies = ["{package}"]\n',
        '[dependency-groups]\ndev = ["pytest"]\n',
        '[dependency-groups]\ndev = ["{package}"]\n[tool.uv.sources]\n{package} = {{ path = "../local" }}\n',
    ],
)
def test_dependency_requires_both_the_dev_group_and_a_git_source(tmp_path: Path, package: str, manifest: str) -> None:
    ctx = Context(tmp_path, Profile("app", (), (), ("python-uv",), None), env={})
    (tmp_path / "pyproject.toml").write_text(manifest.format(package=package))
    assert not has_dependency(ctx, "pyproject.toml", package)
    assert add_shelf_dependency(ctx, package) is not None


@pytest.mark.parametrize("package", ["any-dev", "any-tasks"])
def test_without_a_python_manifest_there_is_no_fix(tmp_path: Path, package: str) -> None:
    ctx = Context(tmp_path, Profile("app", (), (), (), None), env={})
    assert add_shelf_dependency(ctx, package) is None
