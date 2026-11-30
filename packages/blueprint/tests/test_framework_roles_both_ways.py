"""Godot and Unity: each role passes on a project set up the profile's way and does not pass on one that is not."""

from __future__ import annotations

from typing import TYPE_CHECKING

import pytest
from blueprint.model import Verdict
from blueprint.runner import run

if TYPE_CHECKING:
    from collections.abc import Callable

    from blueprint.testing import Repo

_NOT_PASSING = {Verdict.FAILING, Verdict.NOT_SET_UP}
_NOTHING_RUNS = "check:\n\ttrue\n"


def _rows(repo: Repo, stack: str) -> dict[str, Verdict]:
    rows = run(repo.root, concern="framework", env=repo.env).rows
    return {r.id: r.verdict for r in rows if r.id.startswith(f"framework.{stack}.")}


def _godot(repo: Repo) -> None:
    repo.write("src/Game/project.godot", 'config/features=PackedStringArray("4.7", "C#")\n')
    repo.write("src/Game/Game.csproj", '<Project Sdk="Godot.NET.Sdk/4.7.2"></Project>\n')
    repo.write(".gitignore", ".godot/\n")
    repo.write(".gitattributes", "* text=auto eol=lf\n*.png filter=lfs diff=lfs merge=lfs -text\n")
    repo.write(".pre-commit-config.yaml", "git lfs push\ngodot-uid\n")
    repo.write("Directory.Build.props", "GodotSharp\n")
    repo.write(".editorconfig", "CA1822\nCA2213\nCA2227\nIDISP004\nVSTHRD100\n")
    repo.write(
        "justfile",
        "check:\n\tgit check-attr filter\n\tgodot --build-solutions\n\tgrep ERROR: import.log\n\tdotnet build\n",
    )


_GODOT_ROLES = ("framework-version", "project-hygiene", "binary-assets", "build", "architecture", "hooks")


def test_a_godot_project_set_up_the_profiles_way_passes_its_file_and_gate_roles(repo: Repo) -> None:
    _godot(repo)
    rows = _rows(repo, "godot")
    assert {role: rows[f"framework.godot.{role}"] for role in _GODOT_ROLES} == dict.fromkeys(_GODOT_ROLES, Verdict.PASSING)


@pytest.mark.parametrize(
    ("role", "break_it"),
    [
        ("framework-version", lambda r: r.write("src/Game/Game.csproj", "<Project/>\n")),
        ("project-hygiene", lambda r: r.write(".gitignore", "*.log\n")),
        ("binary-assets", lambda r: r.write(".gitattributes", "* text=auto eol=lf\n")),
        ("build", lambda r: r.write("justfile", _NOTHING_RUNS)),
        ("architecture", lambda r: r.write("Directory.Build.props", "<Project/>\n")),
        ("hooks", lambda r: r.write(".pre-commit-config.yaml", "git lfs push\n")),
    ],
)
def test_each_godot_role_stops_passing_when_its_setup_is_taken_away(repo: Repo, role: str, break_it: Callable[[Repo], None]) -> None:
    _godot(repo)
    break_it(repo)
    assert _rows(repo, "godot")[f"framework.godot.{role}"] in _NOT_PASSING


def _unity(repo: Repo) -> None:
    repo.write("Game/ProjectSettings/ProjectVersion.txt", "m_EditorVersion: 6000.3.2f1\n")
    repo.write("Game/Packages/packages-lock.json", '{"dependencies": {}}\n')
    repo.write("Game/ProjectSettings/EditorSettings.asset", "m_SerializationMode: 2\n")
    repo.write("Game/ProjectSettings/VersionControlSettings.asset", "m_Mode: Visible Meta Files\n")
    repo.write(".gitignore", "Library/\nUserSettings/\n")
    repo.write(".gitattributes", "* text=auto eol=lf\n*.png filter=lfs diff=lfs merge=lfs -text\n")
    repo.write("tools/unity_integrity.py", "")
    repo.write(".pre-commit-config.yaml", "unity-integrity\n")
    repo.write("Game/Assets/Tests/Game.Tests.asmdef", '{"references": ["UnityEngine.TestRunner"]}\n')
    repo.write(
        "justfile",
        "check:\n\tpython3 tools/unity_integrity.py Game\n\tunity -batchmode -quit\n"
        "\tunity -batchmode -runTests -testPlatform EditMode\n\tunity -executeMethod Game.EditorTools.CiValidate.Run\n",
    )


_UNITY_ROLES = ("framework-version", "project-hygiene", "binary-assets", "build", "tests", "surface-integrity", "hooks")


def test_a_unity_project_set_up_the_profiles_way_passes_its_file_and_gate_roles(repo: Repo) -> None:
    _unity(repo)
    rows = _rows(repo, "unity")
    assert {role: rows[f"framework.unity.{role}"] for role in _UNITY_ROLES} == dict.fromkeys(_UNITY_ROLES, Verdict.PASSING)


@pytest.mark.parametrize(
    ("role", "break_it"),
    [
        ("project-hygiene", lambda r: r.write(".gitignore", "*.log\n")),
        ("binary-assets", lambda r: r.write(".gitattributes", "* text=auto eol=lf\n")),
        ("build", lambda r: r.write("justfile", _NOTHING_RUNS)),
        ("tests", lambda r: r.write("justfile", _NOTHING_RUNS)),
        ("surface-integrity", lambda r: r.write("justfile", _NOTHING_RUNS)),
        ("hooks", lambda r: r.write(".pre-commit-config.yaml", "other\n")),
    ],
)
def test_each_unity_role_stops_passing_when_its_setup_is_taken_away(repo: Repo, role: str, break_it: Callable[[Repo], None]) -> None:
    _unity(repo)
    break_it(repo)
    assert _rows(repo, "unity")[f"framework.unity.{role}"] in _NOT_PASSING
