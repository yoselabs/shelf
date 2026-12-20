"""A direct shelf Git requirement moves with the shared snapshot, in the same transaction as the sources."""

from __future__ import annotations

import tomllib
from typing import TYPE_CHECKING

import pytest
from blueprint import plan
from blueprint.migration_apply import prepare_patch
from blueprint.model import Profile
from blueprint.runner import Run

if TYPE_CHECKING:
    from pathlib import Path

    from blueprint.migration import MigrationPlan

URL = "https://github.com/yoselabs/shelf"
OLD = "blueprint-v0.43.12"
TARGET = "blueprint-v0.44.0"
PACKAGES = ("atomic-io", "child-env", "stream-proc", "process-lock")
OVERRIDES = "\n".join(f'    "{name} @ git+{URL}@{OLD}#subdirectory=packages/{name}",' for name in PACKAGES)
MANIFEST = f"""[project]
dependencies = ["gate-runner>=1"]

[tool.uv]
override-dependencies = [
    # carried baseline
{OVERRIDES}
]
constraint-dependencies = ["child-env @ git+{URL}@{OLD}#subdirectory=packages/child-env ; python_version >= '3.12'"]

[tool.uv.sources]
gate-runner = {{ git = "{URL}", tag = "{OLD}", subdirectory = "packages/gate-runner" }}

[dependency-groups]
dev = ["stream-proc[extra] @ git+{URL}@{OLD}#subdirectory=packages/stream-proc"]
"""


def _plan(repo: Path) -> MigrationPlan:
    return plan.build(Run(Profile("library", (), (), (), None), "set", (), ()), repo=repo, target=TARGET)


def _write(repo: Path, text: str) -> None:
    (repo / "pyproject.toml").write_text(text, encoding="utf-8")


def test_shelf_git_requirements_move_with_the_sources_and_the_second_plan_is_empty(tmp_path: Path) -> None:
    _write(tmp_path, MANIFEST)
    first = _plan(tmp_path)
    assert [e for e in first.entries if e.status == "blocked"] == []
    selectors = {e.selector for e in first.entries if e.status == "ready"}
    assert {f"tool.uv.override-dependencies[{n}]" for n in range(4)} <= selectors
    assert {"tool.uv.constraint-dependencies[0]", "dependency-groups.dev[0]", "tool.uv.sources.gate-runner.tag"} <= selectors
    patched = prepare_patch(tmp_path, first, first.digest)["pyproject.toml"]
    assert patched == MANIFEST.replace(OLD, TARGET)
    (tmp_path / "pyproject.toml").write_text(patched, encoding="utf-8")
    assert tomllib.loads(patched)["tool"]["uv"]["override-dependencies"][0].endswith(f"@{TARGET}#subdirectory=packages/atomic-io")
    assert _plan(tmp_path).entries == ()


def test_requirement_markers_extras_and_spacing_survive_the_move(tmp_path: Path) -> None:
    _write(
        tmp_path, f"[project]\ndependencies = [\"child-env[x]@git+{URL}@{OLD}#subdirectory=packages/child-env;python_version>='3.12'\"]\n"
    )
    first = _plan(tmp_path)
    patched = prepare_patch(tmp_path, first, first.digest)["pyproject.toml"]
    assert patched == (tmp_path / "pyproject.toml").read_text().replace(OLD, TARGET)


@pytest.mark.parametrize(
    ("requirement", "needle"),
    [
        ("any-widget @ git+https://github.com/someone/any-widget@v1", "not the shelf repository"),
        (f"child-env @ git+{URL}@main#subdirectory=packages/child-env", "not a blueprint-v snapshot tag"),
        (f"child-env @ git+{URL}@child-env-v0.2.0#subdirectory=packages/child-env", "not a blueprint-v snapshot tag"),
        (f"child-env @ git+{URL}@{OLD}#subdirectory=packages/other", "subdirectory must be packages/child-env"),
        (f"child-env @ git+{URL}@{OLD}", "subdirectory must be packages/child-env"),
        (f"child-env @ {URL}/archive/main.zip", "not a git+ requirement"),
    ],
)
def test_a_requirement_that_cannot_move_is_blocked_with_its_name_and_fix(tmp_path: Path, requirement: str, needle: str) -> None:
    _write(tmp_path, f'[tool.uv]\noverride-dependencies = ["{requirement}"]\n')
    (entry,) = [e for e in _plan(tmp_path).entries if e.kind != "runtime" and e.id != "release-impact"]
    assert entry.status == "blocked"
    assert entry.selector == "tool.uv.override-dependencies[0]"
    assert entry.before == requirement
    assert needle in entry.reason
    assert requirement.split(maxsplit=1)[0] in entry.reason
    assert "fix:" in entry.reason
    assert "separately reviewed source proposal" not in entry.reason


def test_requirements_already_at_the_target_produce_no_entries(tmp_path: Path) -> None:
    _write(tmp_path, MANIFEST.replace(OLD, TARGET))
    assert _plan(tmp_path).entries == ()
