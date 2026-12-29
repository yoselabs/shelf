from __future__ import annotations

import shutil
import subprocess
import sys
import tomllib
from typing import TYPE_CHECKING

import pytest
from blueprint.migration_apply import prepare_patch
from blueprint.model import Profile
from blueprint.tally import Run

from blueprint import pin_blockers, plan, shelf_snapshot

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


def _moved_snapshot(tmp_path: Path, manifest: str, expected: str) -> None:
    installed = shelf_snapshot.INVENTORY.parent.parent
    copied = tmp_path / "engine" / "blueprint"
    shutil.copytree(installed, copied, ignore=shutil.ignore_patterns("__pycache__"))
    inventory = copied / "data/release_inventory.json"
    inventory.write_text(
        inventory.read_text(encoding="utf-8").replace('"subdirectory":"packages/', '"subdirectory":"python/'), encoding="utf-8"
    )
    consumer = tmp_path / "consumer"
    consumer.mkdir()
    _write(consumer, manifest)
    script = (
        "from pathlib import Path\n"
        "from blueprint import plan\n"
        "from blueprint.migration_apply import prepare_patch\n"
        "from blueprint.model import Profile\n"
        "from blueprint.tally import Run\n"
        "root = Path.cwd()\n"
        f"target = {TARGET!r}\n"
        "run = Run(Profile('library', (), (), (), None), 'set', (), ())\n"
        "first = plan.build(run, repo=root, target=target)\n"
        "assert not [e for e in first.entries if e.status == 'blocked'], first.entries\n"
        "patched = prepare_patch(root, first, first.digest)['pyproject.toml']\n"
        f"assert patched == {expected!r}, patched\n"
        "(root / 'pyproject.toml').write_text(patched)\n"
        "assert plan.build(run, repo=root, target=target).entries == ()\n"
    )
    done = subprocess.run(
        [sys.executable, "-c", script],
        cwd=consumer,
        env={"PYTHONPATH": str(copied.parent)},
        capture_output=True,
        text=True,
        check=False,
        timeout=60,
    )
    assert done.returncode == 0, done.stdout + done.stderr


def test_upgrade_moves_sources_and_direct_requirements_to_inventory_paths(tmp_path: Path) -> None:
    _moved_snapshot(tmp_path, MANIFEST, MANIFEST.replace(OLD, TARGET).replace("packages/", "python/"))


def test_renamed_package_uses_the_new_names_inventory_directory(tmp_path: Path) -> None:
    manifest = (
        '[project]\ndependencies=["any-gate"]\n[tool.uv.sources]\n'
        f'any-gate = {{git="{URL}", tag="{OLD}", subdirectory="packages/any-gate"}}\n'
    )
    _moved_snapshot(tmp_path, manifest, manifest.replace("any-gate", "gate-runner").replace(OLD, TARGET).replace("packages/", "python/"))


def test_shelf_git_requirements_move_with_the_sources_and_the_second_plan_is_empty(tmp_path: Path) -> None:
    _write(tmp_path, MANIFEST)
    first = _plan(tmp_path)
    assert [e for e in first.entries if e.status == "blocked"] == []
    selectors = {e.selector for e in first.entries if e.status == "ready"}
    assert {f"tool.uv.override-dependencies[{n}]" for n in range(4)} <= selectors
    assert {"tool.uv.constraint-dependencies[0]", "dependency-groups.dev[0]", "tool.uv.sources.gate-runner.tag"} <= selectors
    patched = prepare_patch(tmp_path, first, first.digest)["pyproject.toml"]
    assert patched == MANIFEST.replace(OLD, TARGET).replace("packages/", "python/")
    (tmp_path / "pyproject.toml").write_text(patched, encoding="utf-8")
    assert tomllib.loads(patched)["tool"]["uv"]["override-dependencies"][0].endswith(f"@{TARGET}#subdirectory=python/atomic-io")
    assert _plan(tmp_path).entries == ()


def test_requirement_markers_extras_and_spacing_survive_the_move(tmp_path: Path) -> None:
    _write(
        tmp_path, f"[project]\ndependencies = [\"child-env[x]@git+{URL}@{OLD}#subdirectory=packages/child-env;python_version>='3.12'\"]\n"
    )
    first = _plan(tmp_path)
    patched = prepare_patch(tmp_path, first, first.digest)["pyproject.toml"]
    assert patched == (tmp_path / "pyproject.toml").read_text().replace(OLD, TARGET).replace("packages/", "python/")


@pytest.mark.parametrize(
    ("requirement", "needle"),
    [
        ("any-widget @ git+https://github.com/someone/any-widget@v1", "not the shelf repository"),
        (f"child-env @ git+{URL}@main#subdirectory=packages/child-env", "not a blueprint-v snapshot"),
        (f"child-env @ git+{URL}@{OLD}#subdirectory=packages/other", "subdirectory must be python/child-env"),
        (f"child-env @ git+{URL}@{OLD}", "subdirectory must be python/child-env"),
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
    _write(tmp_path, MANIFEST.replace(OLD, TARGET).replace("packages/", "python/"))
    assert _plan(tmp_path).entries == ()


PER_PACKAGE = {"a2effect": "a2effect-v0.6.0", "verb-cli": "verb-cli-v0.10.0", "verbs": "verbs-v0.7.0"}


def _ogy(**tags: str) -> str:
    held = {**PER_PACKAGE, **tags}
    sources = "\n".join(f'{name} = {{ git = "{URL}", tag = "{tag}", subdirectory = "packages/{name}" }}' for name, tag in held.items())
    sources += f'\nchild-env = {{ git = "{URL}", tag = "{OLD}", subdirectory = "packages/child-env" }}'
    overrides = "\n".join(
        f'    "{name} @ git+{URL}@{tag}#subdirectory=packages/{name}",'
        for name, tag in {**held, "child-env": OLD}.items()
        if name != "verbs"
    )
    return f"[project]\ndependencies = []\n[tool.uv]\noverride-dependencies = [\n{overrides}\n]\n[tool.uv.sources]\n{sources}\n"


def test_every_source_on_a_per_package_tag_moves_onto_the_snapshot_and_the_second_plan_is_empty(tmp_path: Path) -> None:
    _write(tmp_path, _ogy())
    first = _plan(tmp_path)
    assert [e for e in first.entries if e.status == "blocked"] == []
    patched = prepare_patch(tmp_path, first, first.digest)["pyproject.toml"]
    assert not any(f"{name}-v" in patched for name in PER_PACKAGE)
    assert patched.count(f'tag = "{TARGET}"') == 4
    assert patched.count(f"@{TARGET}#") == 3
    _write(tmp_path, patched)
    assert _plan(tmp_path).entries == ()


def test_a_package_behind_the_snapshot_blocks_the_move_naming_it_and_the_step(tmp_path: Path) -> None:
    _write(tmp_path, _ogy(verbs="verbs-v99.1.0"))
    entries = _plan(tmp_path).entries
    roots = [e for e in entries if e.status == "blocked" and "; blocked by " not in e.reason]
    assert [e.selector for e in roots] == ["tool.uv.sources.verbs.tag"]
    reason = roots[0].reason
    assert "verbs is pinned at 99.1.0" in reason
    assert f"{TARGET} carries verbs 0.7.0" in reason
    assert "step: release verbs >= 99.1.0" in reason
    assert "waiver" in reason
    assert "migrate to the replacement" not in pin_blockers.message(entries)
    assert "mixed tags" not in pin_blockers.message(entries)
    assert not any(e.status == "ready" for e in entries if e.kind == "dependency")


def test_a_per_package_pin_for_a_package_the_snapshot_lacks_is_named(tmp_path: Path) -> None:
    _write(
        tmp_path,
        f'[tool.uv.sources]\nany-ghost = {{ git = "{URL}", tag = "any-ghost-v1.0.0", subdirectory = "packages/any-ghost" }}\n',
    )
    (entry,) = [e for e in _plan(tmp_path).entries if e.status == "blocked"]
    assert f"{TARGET} carries no package any-ghost" in entry.reason


def test_a_per_package_tag_of_another_package_is_named(tmp_path: Path) -> None:
    _write(tmp_path, f'[tool.uv]\noverride-dependencies = ["child-env @ git+{URL}@verbs-v0.7.0#subdirectory=packages/child-env"]\n')
    (entry,) = [e for e in _plan(tmp_path).entries if e.status == "blocked"]
    assert "names package verbs, not child-env" in entry.reason
