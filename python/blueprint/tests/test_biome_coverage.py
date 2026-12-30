from __future__ import annotations

import json
import subprocess
from typing import TYPE_CHECKING

import pytest
from blueprint.floor import replaced
from python.blueprint.tests.test_rule_floor import FLOOR_TODAY, approve_floor, extended_biome, floor_problems, js_consumer, real_biome

from blueprint import hidden_files, hidden_files_fix

if TYPE_CHECKING:
    from blueprint.testing import Repo


def _biome_categories(repo: Repo) -> set[str]:
    done = subprocess.run(
        [real_biome(), "ci", "--colors=off", "--reporter=json", "--max-diagnostics=none", "src"],
        cwd=repo.root,
        capture_output=True,
        text=True,
        check=False,
    )
    report = json.loads(done.stdout)
    categories = {str(row["category"]) for row in report["diagnostics"]}
    assert not any(category.startswith(("configuration", "internal", "parse")) for category in categories), done.stderr
    return categories


@pytest.mark.parametrize(
    ("suffix", "violation", "category"),
    [
        ("css", "a { color: red; color: blue; }\n", "lint/suspicious/noDuplicateProperties"),
        ("cts", "export const a: any = 1;\n", "lint/suspicious/noExplicitAny"),
        ("mts", "export const a: any = 1;\n", "lint/suspicious/noExplicitAny"),
    ],
)
def test_real_biome_positive_includes_hide_authored_languages(repo: Repo, suffix: str, violation: str, category: str) -> None:
    js_consumer(repo)
    repo.write(f"src/private/a.{suffix}", violation)
    assert category in _biome_categories(repo)
    repo.write("biome.json", extended_biome({"files": {"includes": ["src/a.ts"]}}))
    assert category not in _biome_categories(repo)


@pytest.mark.parametrize("config", ["biome.json", "biome.jsonc"])
@pytest.mark.parametrize("nested", [False, True])
@pytest.mark.parametrize("negation", ["!", "!!"])
def test_real_biome_exclusions_hide_a_planted_error(repo: Repo, config: str, negation: str, *, nested: bool) -> None:
    js_consumer(repo)
    repo.write("src/private/a.ts", "export const a: any = 1;\n")
    assert "lint/suspicious/noExplicitAny" in _biome_categories(repo)
    folder = "src/" if nested else ""
    if not nested and config == "biome.jsonc":
        (repo.root / "biome.json").unlink()
    pattern = "private/**" if nested else "src/private/**"
    repo.write(
        folder + config,
        json.dumps(
            {
                "root": not nested,
                "extends": ["../.config/blueprint/biome.base.json" if nested else ".config/blueprint/biome.base.json"],
                "files": {"includes": ["**", negation + pattern]},
            }
        ),
    )
    assert "lint/suspicious/noExplicitAny" not in _biome_categories(repo)


@pytest.mark.parametrize(
    ("setting", "expected"),
    [
        ({"files": {"maxSize": 1}}, "biome.files.maxSize"),
        ({"vcs": {"enabled": True, "clientKind": "git", "useIgnoreFile": True}}, "biome.vcs"),
    ],
    ids=["size-limit", "gitignore"],
)
def test_a_setting_that_hides_a_planted_biome_error_needs_floor_approval(repo: Repo, setting: dict[str, object], expected: str) -> None:
    js_consumer(repo)
    repo.write("src/a.ts", "export const a: any = 1;\n")
    assert "lint/suspicious/noExplicitAny" in _biome_categories(repo)
    repo.commit()
    repo.write(".gitignore", "src/a.ts\n")
    repo.write("biome.json", extended_biome(setting))
    assert "lint/suspicious/noExplicitAny" not in _biome_categories(repo)
    assert expected in floor_problems(repo)
    approve_floor(repo, f"floor:{expected}", "biome.json")
    assert expected not in floor_problems(repo)


@pytest.mark.parametrize(
    "setting",
    [{"files": {"maxSize": 1}}, {"vcs": {"enabled": True, "clientKind": "git", "useIgnoreFile": True}}],
)
def test_apply_removes_unapproved_biome_filters(repo: Repo, setting: dict[str, object]) -> None:
    js_consumer(repo, biome=extended_biome(setting))
    repo.write("src/a.ts", "export const a = 1;\n")
    repo.commit()
    repo.write(".gitignore", "src/a.ts\n")
    assert floor_problems(repo)
    assert "biome.json" in replaced.drop(repo.root, FLOOR_TODAY)
    assert floor_problems(repo) == ""


@pytest.mark.parametrize("ignored", ["dist/a.ts", "src/a.txt", "untracked.ts"])
def test_biome_gitignore_is_preserved_without_ignored_tracked_readable_files(repo: Repo, ignored: str) -> None:
    body = extended_biome({"vcs": {"enabled": True, "clientKind": "git", "useIgnoreFile": True}})
    js_consumer(repo, biome=body)
    if ignored != "untracked.ts":
        repo.write(ignored, "")
        repo.commit()
    repo.write(".gitignore", ignored + "\n")
    repo.write("untracked.ts", "")
    if ignored == "dist/a.ts":
        (repo.root / ignored).unlink()
        repo.git("rm", "--cached", ignored)
    assert "biome.vcs" not in floor_problems(repo)
    replaced.drop(repo.root, FLOOR_TODAY)
    assert (repo.root / "biome.json").read_text() == body


def test_apply_repairs_disabled_lint_and_assist_and_css_outside_ui_includes(repo: Repo) -> None:
    js_consumer(repo, biome=extended_biome({"linter": {"enabled": False}, "assist": {"enabled": False}}))
    repo.declare_module("ui")
    repo.write(
        "ui/biome.json",
        json.dumps({"root": False, "extends": "//", "files": {"includes": ["src/**/*.ts", "*.json"]}, "assist": {"enabled": False}}),
    )
    repo.write("ui/src/ui/theme.css", "a { color: red; color: blue; }\n")
    assert "linter.enabled" in floor_problems(repo)
    assert "assist.enabled" in floor_problems(repo)
    assert hidden_files.problems(repo.root, FLOOR_TODAY)
    assert replaced.drop(repo.root, FLOOR_TODAY)
    for path, edit in hidden_files_fix.edits(repo.root).items():
        target = repo.root / path
        target.write_text(edit(target.read_text(encoding="utf-8")), encoding="utf-8")
    assert floor_problems(repo) == ""
    assert hidden_files.problems(repo.root, FLOOR_TODAY) == []
