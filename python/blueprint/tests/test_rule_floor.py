from __future__ import annotations

import json
import re
import subprocess
import tomllib
from datetime import date
from functools import cache
from pathlib import Path
from typing import TYPE_CHECKING

import pytest
from blueprint.concerns.stacks.profile_data import load_profiles
from blueprint.concerns.stacks.stack import judge_role
from blueprint.config_at import read_jsonc
from blueprint.floor import adopt, replaced
from blueprint.model import Context
from blueprint.profile import detect, load_state
from blueprint.testing import run_cli
from hypothesis import given
from hypothesis import strategies as st

from blueprint import (
    adoption_moves,
    code_files,
    comment_ban,
    comment_sources,
    findings,
    findings_baseline,
    floor,
    floor_adoption,
    floor_pins,
    gate_js,
    grants,
    node_lint,
    setting_scan,
    shelf_sources,
    toolchain,
)

if TYPE_CHECKING:
    from blueprint.testing import Repo

FLOOR_TODAY = date(2026, 12, 25)
_SHELF = Path(__file__).resolve().parents[3]
_RUFF = '[tool.ruff]\nextend = ".config/blueprint/ruff.base.toml"\n'
_PYREFLY = '[tool.pyrefly]\nextends = ".config/blueprint/pyrefly.base.toml"\n'
_PROJECT = '[project]\nname = "c"\nversion = "0.1.0"\n\n'


def _consumer(repo: Repo, extra: str = "", *, ruff: str = _RUFF, pyrefly: str = _PYREFLY) -> None:
    for name, text in floor.bases().items():
        repo.write(f".config/blueprint/{name}", text)
    repo.write("pyproject.toml", _PROJECT + ruff + pyrefly + extra)
    repo.write("src/c/__init__.py", "")


def floor_problems(repo: Repo) -> str:
    return "\n".join(floor.problems(repo.root, FLOOR_TODAY))


def approve_floor(repo: Repo, rule: str, file: str) -> None:
    repo.write(
        ".config/blueprint.toml",
        f'[[approval]]\nrule = "{rule}"\nfile = "{file}"\nreason = "why"\ndecided_by = "owner"\nconfirmed_on = 2026-12-25\n',
    )


def test_a_repo_that_extends_the_floor_and_adds_rules_passes(repo: Repo) -> None:
    added = (
        '[tool.ruff.lint]\nextend-select = ["E501"]\n'
        '[tool.ruff.lint.flake8-tidy-imports.banned-api]\n"os.system".msg = "use subprocess.run"\n'
    )
    raised = '[tool.pyrefly.errors]\nexplicit-any = "error"\n'
    _consumer(repo, added + raised)
    assert floor_problems(repo) == ""
    assert grants.unsigned(repo.root, FLOOR_TODAY) == [], "adding a rule needs nobody's yes"


@pytest.mark.parametrize(
    ("table", "said"),
    [
        ('[tool.ruff.lint]\nselect = ["E"]\n', "ruff.lint.select"),
        ('[tool.ruff.lint.per-file-ignores]\n"src/**" = ["ANN"]\n', "per-file-ignores"),
        ('[tool.ruff.lint.extend-per-file-ignores]\n"src/c/__init__.py" = ["ANN"]\n', "ANN"),
        ("[tool.ruff.lint.mccabe]\nmax-complexity = 12\n", "max-complexity"),
        ('[tool.ruff.lint.flake8-tidy-imports.banned-api]\n"os.system" = {}\n', "msg"),
        ("[tool.ruff.lint.flake8-tidy-imports]\nbanned-module-level-imports = []\n", "banned-module-level-imports"),
        ('[tool.shelf-preset]\nruff-select-extra = ["D"]\n', "shelf-preset"),
        ("[tool.ruff]\nline-length = 200\n", "line-length"),
        ("[tool.pyrefly.errors]\nexplicit-any = false\n", "explicit-any"),
        ('[[tool.pyrefly.sub-config]]\nmatches = "src/**"\n', "sub-config"),
        ("[tool.pyrefly]\nuse-ignore-files = true\n", "use-ignore-files"),
    ],
)
def test_every_way_to_weaken_is_refused(repo: Repo, table: str, said: str) -> None:
    ruff, pyrefly, extra = _RUFF, _PYREFLY, table
    for head, is_ruff in (("[tool.ruff]\n", True), ("[tool.pyrefly]\n", False)):
        if table.startswith(head):
            extra = ""
            ruff, pyrefly = (_RUFF + table[len(head) :], _PYREFLY) if is_ruff else (_RUFF, _PYREFLY + table[len(head) :])
    _consumer(repo, extra, ruff=ruff, pyrefly=pyrefly)
    assert said in floor_problems(repo)


@pytest.mark.parametrize(("ruff", "pyrefly"), [("", _PYREFLY), ('[tool.ruff.lint]\nextend-select = ["E501"]\n', _PYREFLY), (_RUFF, "")])
def test_a_config_that_does_not_extend_the_floor_is_refused(repo: Repo, ruff: str, pyrefly: str) -> None:
    _consumer(repo, ruff=ruff, pyrefly=pyrefly)
    assert "extend" in floor_problems(repo)


def test_a_nested_config_must_chain_to_the_floor(repo: Repo) -> None:
    _consumer(repo)
    repo.write("packages/p/pyproject.toml", '[tool.ruff]\nextend = "../../pyproject.toml"\n')
    assert floor_problems(repo) == ""
    repo.write("packages/q/ruff.toml", '[lint]\nextend-select = ["E501"]\n')
    assert "packages/q/ruff.toml" in floor_problems(repo)


def test_a_nested_config_cannot_weaken_either(repo: Repo) -> None:
    _consumer(repo)
    repo.write("packages/p/pyproject.toml", '[tool.ruff]\nextend = "../../pyproject.toml"\n[tool.ruff.lint]\nignore = ["E501"]\n')
    assert "packages/p/pyproject.toml" in floor_problems(repo)


def test_a_python_file_under_no_config_is_refused(repo: Repo) -> None:
    for name, text in floor.bases().items():
        repo.write(f".config/blueprint/{name}", text)
    repo.write("backend/pyproject.toml", _PROJECT + _RUFF.replace('".', '"../.') + _PYREFLY.replace('".', '"../.'))
    repo.write("backend/a.py", "")
    repo.write("tools/b.py", "")
    assert "tools/b.py" in floor_problems(repo)


def test_a_line_length_at_or_below_the_floors_is_free(repo: Repo) -> None:
    _consumer(repo, ruff=_RUFF + "line-length = 100\n")
    assert floor_problems(repo) == ""


def test_one_approved_rule_in_one_file_is_the_exit(repo: Repo) -> None:
    _consumer(repo, '[tool.ruff.lint.extend-per-file-ignores]\n"src/c/__init__.py" = ["ANN"]\n')
    approve_floor(repo, "ignore:ANN", "src/c/__init__.py")
    assert floor_problems(repo) == ""


def test_an_approved_setting_is_the_exit(repo: Repo) -> None:
    _consumer(repo, "[tool.ruff.lint.mccabe]\nmax-complexity = 12\n")
    approve_floor(repo, "floor:ruff.lint.mccabe.max-complexity", "pyproject.toml")
    assert floor_problems(repo) == ""


def test_the_gate_step_fails_on_a_weakened_config(repo: Repo) -> None:
    _consumer(repo, '[tool.ruff.lint]\nignore = ["E501"]\n')
    result = run_cli(["gate", "preset", "--repo", str(repo.root)])
    assert result.returncode == 1
    assert "ruff.lint.ignore" in result.stderr


def _ruff(repo: Repo, *args: str) -> subprocess.CompletedProcess[str]:
    argv = [*toolchain.for_stack("python").argv("ruff", repo.root), "check", "--no-cache", *args]
    return subprocess.run(argv, cwd=repo.root, capture_output=True, text=True, check=False)


def test_the_base_parses_with_the_installed_ruff_without_a_warning_and_relaxes_only_tests(repo: Repo) -> None:
    _consumer(repo)
    repo.write("tests/test_a.py", "assert 1\n")
    repo.write("src/c/a.py", "assert 1\n")
    result = _ruff(repo, "--output-format", "json", "tests/test_a.py", "src/c/a.py")
    assert result.stderr == ""
    found = {(Path(d["filename"]).name, d["code"]) for d in json.loads(result.stdout)}
    assert ("a.py", "S101") in found
    assert ("test_a.py", "S101") not in found


def test_the_base_pyrefly_config_parses_and_a_repo_adds_to_it(repo: Repo) -> None:
    _consumer(repo)
    repo.write("src/c/a.py", "def f(a):\n    return a\n")
    argv = [*toolchain.for_stack("python").argv("pyrefly", repo.root), "check", "--config", "pyproject.toml", "src/c/a.py"]
    result = subprocess.run(argv, cwd=repo.root, capture_output=True, text=True, check=False)
    assert "implicit-any-parameter" in result.stdout + result.stderr


def test_the_render_writes_the_base_files(repo: Repo, tmp_path: Path) -> None:
    repo.write("pyproject.toml", _PROJECT)
    repo.write("src/c/__init__.py", "")
    assert run_cli(["gate", "render", "--repo", str(repo.root)]).returncode == 0
    base = repo.root / ".config/blueprint/ruff.base.toml"
    assert "never edit" in base.read_text().splitlines()[0]
    base.write_text(base.read_text().replace('"CPY001"', '"CPY001", "E501"'))
    assert run_cli(["gate", "render", "--check", "--repo", str(repo.root)]).returncode != 0


def test_a_detection_approval_exempts_shell_detection_only(repo: Repo) -> None:
    _consumer(repo)
    repo.write(
        "probes/ruff.toml",
        'extend = "../.config/blueprint/ruff.base.toml"\n[lint]\nignore = ["E501"]\n[lint.per-file-ignores]\n"x.py" = ["B006"]\n',
    )
    repo.write("probes/x.py", "")
    repo.write("probes/fetch.sh", "#!/bin/sh\nexit 0\n")
    repo.write("probes/prepare.sh", "#!/bin/sh\nexit 0\n")
    assert "shell" in detect(repo.root, load_state(repo.root, FLOOR_TODAY)).stacks
    repo.write(
        ".config/blueprint.toml",
        '[[override]]\nid = "detection"\nscope = "probes"\nreason = "benchmark fetcher"\n'
        'expires = 2999-01-01\ndecided_by = "owner"\nconfirmed_on = 2026-01-01\n',
    )
    assert "shell" not in detect(repo.root, load_state(repo.root, FLOOR_TODAY)).stacks
    assert "probes/ruff.toml: `ruff.lint.ignore`" in floor_problems(repo)
    assert ("setting:ruff.per-file-ignores=x.py:B006", "probes/ruff.toml") in setting_scan.measure(repo.root)


_BIOME = '{"extends": [".config/blueprint/biome.base.json"]}'
_TSC = '{"extends": "./.config/blueprint/tsconfig.base.json", "include": ["src"]}'


def js_consumer(repo: Repo, *, biome: str = _BIOME, tsc: str = _TSC) -> None:
    for name, text in floor.rendered().items():
        repo.write(name, text)
    repo.write("src/a.ts", "export const a = 1;\n")
    if biome:
        repo.write("biome.json", biome)
    if tsc:
        repo.write("tsconfig.json", tsc)


def extended_biome(config: dict[str, object]) -> str:
    return json.dumps({"extends": [".config/blueprint/biome.base.json"], **config})


def _rules(group: str, rule: str, value: object) -> str:
    return extended_biome({"linter": {"rules": {group: {rule: value}}}})


def _options(**flags: object) -> str:
    return json.dumps({"extends": "./.config/blueprint/tsconfig.base.json", "compilerOptions": flags})


def test_a_javascript_repo_that_extends_both_bases_and_adds_passes(repo: Repo) -> None:
    added = extended_biome(
        {
            "files": {"includes": ["src/**"]},
            "formatter": {"lineWidth": 120},
            "linter": {
                "rules": {
                    "style": {"noDefaultExport": "error", "noRestrictedImports": {"level": "error", "options": {"paths": {"a": "b"}}}}
                }
            },
        }
    )
    js_consumer(repo, biome=added, tsc=_options(noImplicitOverride=True, strict=True))
    assert floor_problems(repo) == ""


@pytest.mark.parametrize(
    ("config", "said"),
    [
        (_rules("suspicious", "noExplicitAny", "off"), "noExplicitAny"),
        (_rules("suspicious", "noExplicitAny", {"level": "warn"}), "noExplicitAny"),
        (_rules("complexity", "useMaxParams", {"level": "error", "options": {"max": 9}}), "useMaxParams"),
        (extended_biome({"linter": {"rules": {"recommended": False}}}), "recommended"),
        (extended_biome({"linter": {"rules": {"preset": "none"}}}), "preset"),
        (extended_biome({"linter": {"rules": {"a11y": "off"}}}), "a11y"),
        (extended_biome({"linter": {"enabled": False}}), "linter.enabled"),
        (extended_biome({"linter": {"domains": {"react": "none"}}}), "domains"),
        (extended_biome({"assist": {"enabled": False}}), "assist.enabled"),
        (extended_biome({"formatter": {"enabled": False}}), "formatter.enabled"),
        (extended_biome({"formatter": {"lineWidth": 200}}), "lineWidth"),
        (extended_biome({"formatter": {"indentStyle": "tab"}}), "indentStyle"),
        (extended_biome({"javascript": {"globals": ["x"]}}), "javascript"),
        (extended_biome({"overrides": [{"includes": ["src/**"], "linter": {"rules": {"a11y": {"useAltText": "off"}}}}]}), "useAltText"),
        (extended_biome({"overrides": [{"includes": ["src/a.ts"], "formatter": {"enabled": False}}]}), "formatter"),
    ],
)
def test_every_way_to_weaken_biome_is_refused(repo: Repo, config: str, said: str) -> None:
    js_consumer(repo, biome=config)
    assert said in floor_problems(repo)


@pytest.mark.parametrize("flag", ["strict"])
def test_a_loosened_tsc_option_is_refused(repo: Repo, flag: str) -> None:
    js_consumer(repo, tsc=_options(**{flag: False}))
    assert flag in floor_problems(repo)


@pytest.mark.parametrize(
    "biome", ["{}", '{"extends": "//"}', '{"root": false}', '{"linter": {"enabled": true, "rules": {"recommended": true}}}']
)
def test_a_biome_config_that_does_not_extend_the_base_is_refused(repo: Repo, biome: str) -> None:
    js_consumer(repo, biome=biome)
    assert "biome.base.json" in floor_problems(repo)


def test_a_nested_config_reaches_the_base_through_the_root_one(repo: Repo) -> None:
    js_consumer(repo)
    repo.write("ui/biome.json", '{"root": false, "extends": "//"}')
    repo.write("ui/tsconfig.json", '{"extends": ["../tsconfig.json"]}')
    assert floor_problems(repo) == ""


@pytest.mark.parametrize(
    "tsc", ['{"compilerOptions": {"strict": true}}', '{"extends": "@tsconfig/strictest", "include": ["src"]}', '{"include": ["src"]}']
)
def test_a_tsconfig_that_does_not_extend_the_base_is_refused(repo: Repo, tsc: str) -> None:
    js_consumer(repo, tsc=tsc)
    assert "tsconfig.base.json" in floor_problems(repo)


def test_a_solution_tsconfig_holds_no_options_to_judge(repo: Repo) -> None:
    js_consumer(repo)
    repo.write("tsconfig.solution.json", '{"files": [], "references": [{"path": "."}]}')
    assert floor_problems(repo) == ""


@pytest.mark.parametrize("version", ["2.6.8", "^2.6.11"])
def test_another_biome_version_is_refused_until_approved(repo: Repo, version: str) -> None:
    js_consumer(repo)
    repo.write("package.json", json.dumps({"devDependencies": {"@biomejs/biome": version}}))
    assert "2.6.11" in floor_problems(repo)
    approve_floor(repo, "floor:biome.version", "package.json")
    assert floor_problems(repo) == ""


def test_another_biome_version_in_the_tool_pins_is_refused(repo: Repo) -> None:
    js_consumer(repo)
    repo.write(".config/mise.toml", '[tools]\n"github:biomejs/biome" = { version = "2.6.8", bin = "biome" }\n')
    assert "2.6.11" in floor_problems(repo)


@pytest.mark.parametrize("version", ["2.6.12", "^2.6.12", "~2.7.0"])
def test_a_kept_newer_biome_dependency_passes_the_floor(repo: Repo, version: str) -> None:
    js_consumer(repo)
    repo.write("package.json", json.dumps({"devDependencies": {"@biomejs/biome": version}}))
    assert floor_problems(repo) == ""


def test_a_kept_newer_biome_mise_pin_passes_the_floor(repo: Repo) -> None:
    js_consumer(repo)
    repo.write(".config/mise.toml", '[tools."github:biomejs/biome"]\nversion = "2.6.12"\nbin = "biome"\n')
    assert floor_problems(repo) == ""


def test_one_rule_off_in_one_approved_file_is_the_exit(repo: Repo) -> None:
    override = {"includes": ["src/a.ts"], "linter": {"rules": {"a11y": {"useAltText": "off"}}}}
    js_consumer(repo, biome=extended_biome({"overrides": [override]}))
    approve_floor(repo, "ignore:a11y/useAltText", "src/a.ts")
    assert floor_problems(repo) == ""


def test_the_gate_step_judges_a_repo_with_no_python(repo: Repo) -> None:
    js_consumer(repo, biome=_rules("suspicious", "noExplicitAny", "off"))
    result = run_cli(["gate", "preset", "--repo", str(repo.root)])
    assert result.returncode == 1
    assert "noExplicitAny" in result.stderr


def test_the_render_writes_the_bases_for_a_javascript_repo(repo: Repo) -> None:
    repo.write("js/x.js", "export {};\n")
    repo.write("pyproject.toml", '[project]\nname = "c"\n')
    assert run_cli(["gate", "render", "--repo", str(repo.root)]).returncode == 0
    for name in ("biome.base.json", "tsconfig.base.json"):
        assert (repo.root / ".config/blueprint" / name).is_file()


@cache
def real_biome() -> str:
    found = subprocess.run(["mise", "-C", str(_SHELF), "which", "biome"], capture_output=True, text=True, check=True)
    return found.stdout.strip()


def test_the_pinned_biome_reads_the_base_and_every_finding_is_an_error(repo: Repo) -> None:
    js_consumer(repo)
    repo.write("src/a.ts", "const x = [1].forEach((v) => v);\nexport const a: any = x;\n")
    done = subprocess.run(
        [real_biome(), "ci", "--colors=off", "--reporter=json", "--max-diagnostics=none", "src"],
        cwd=repo.root,
        capture_output=True,
        text=True,
        check=False,
    )
    found = json.loads(done.stdout)
    assert found["summary"]["warnings"] == 0
    assert found["summary"]["infos"] == 0
    assert {"lint/complexity/noForEach", "lint/suspicious/noExplicitAny"} <= {d["category"] for d in found["diagnostics"]}


_FAKE_PNPM = """#!/bin/sh
case "$2" in
biome) echo "{\\"diagnostics\\": [$(cat "$FAKE_BIOME")]}"; [ ! -s "$FAKE_BIOME" ] ;;
tsc) if [ "$3" = --showConfig ]; then echo '{"files":["src/a.ts"]}'; else cat "$FAKE_TSC"; exit 2; fi ;;
esac
"""
_ANY = '{"category": "lint/suspicious/noExplicitAny", "message": "no any", "location": {"path": "src/a.ts", "start": {"line": 1}}}'
_UNFORMATTED = '{"category": "format", "message": "differs", "location": {"path": "src/a.ts", "start": {"line": 0}}}'


def _node_folder(repo: Repo, monkeypatch: pytest.MonkeyPatch, biome: str, tsc: str = "") -> None:
    js_consumer(repo, tsc="")
    repo.write("ui/biome.json", '{"root": false, "extends": "//"}')
    repo.write("ui/tsconfig.json", '{"extends": "../.config/blueprint/tsconfig.base.json"}')
    repo.write("ui/pnpm-lock.yaml", "")
    repo.write("ui/src/a.ts", "export const b = 1;\n")
    repo.declare_module("ui")
    repo.write("../found/biome", biome)
    repo.write("../found/tsc", tsc)
    repo.write_executable("../bin/pnpm", _FAKE_PNPM)
    repo.write_executable("../bin/tsc", "#!/bin/sh\nexit 0\n")
    monkeypatch.setenv("PATH", repo.env["PATH"])
    monkeypatch.setenv("FAKE_BIOME", str(repo.root.parent / "found/biome"))
    monkeypatch.setenv("FAKE_TSC", str(repo.root.parent / "found/tsc"))


def _step(repo: Repo, step: str) -> int:
    return node_lint.run(f"folder-{step}", repo.root, repo.root / "ui")


def _lock(repo: Repo) -> int:
    return findings_baseline.baseline(repo.root, lock_it=True)


def test_findings_are_frozen_per_rule_and_file_and_only_shrink(repo: Repo, monkeypatch: pytest.MonkeyPatch) -> None:
    error = "src/a.ts(1,7): error TS2322: Type 'string' is not assignable to type 'number'.\n"
    _node_folder(repo, monkeypatch, _ANY, error)
    repo.commit()
    assert (_step(repo, "lint"), _step(repo, "types")) == (1, 1)
    assert _lock(repo) == 0
    held = json.loads((repo.root / ".config/rule-floor.json").read_text())
    assert held == {"biome:suspicious/noExplicitAny ui/src/a.ts": 1, "tsc:TS2322 ui/src/a.ts": 1}
    assert (_step(repo, "lint"), _step(repo, "types")) == (0, 0)
    (repo.root.parent / "found/biome").write_text(f"{_ANY},{_ANY}")
    assert _step(repo, "lint") == 1
    (repo.root.parent / "found/biome").write_text("")
    assert _step(repo, "lint") == 1, "a fixed finding leaves the record stale until it is locked"


def test_format_is_never_frozen(repo: Repo, monkeypatch: pytest.MonkeyPatch) -> None:
    _node_folder(repo, monkeypatch, _UNFORMATTED)
    repo.commit()
    _lock(repo)
    assert _step(repo, "lint") == 1


def test_the_node_lint_step_bans_comments_with_no_python_in_the_repo(
    repo: Repo, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    _node_folder(repo, monkeypatch, "")
    repo.write("ui/src/a.ts", "// why\nexport const b = 1;\n")
    assert _step(repo, "lint") == 1
    assert "ui/src/a.ts:1" in capsys.readouterr().out


@pytest.mark.parametrize("loose", [False, True])
@pytest.mark.parametrize("prose", ["", " explanation"])
def test_js_lint_keeps_only_bare_jsdoc_type_imports(repo: Repo, monkeypatch: pytest.MonkeyPatch, *, loose: bool, prose: str) -> None:
    annotation = "/** @type {import('dependency-cruiser').IConfiguration}" + prose + " */\n"
    if loose:
        repo.write("js/config.cjs", annotation + "module.exports = {};\n")
        repo.write_executable("../bin/biome", f'#!/bin/sh\nexec {real_biome()} "$@"\n')
        monkeypatch.setenv("PATH", repo.env["PATH"])
        assert gate_js.js_lint(repo.root, whole=True) == bool(prose)
    else:
        _node_folder(repo, monkeypatch, "")
        repo.write("ui/config.cjs", annotation + "module.exports = {};\n")
        assert _step(repo, "lint") == bool(prose)


def test_js_lint_runs_the_floor_over_loose_files_and_bans_comments(
    repo: Repo, capsys: pytest.CaptureFixture[str], monkeypatch: pytest.MonkeyPatch
) -> None:
    repo.write("js/x.js", "// why\ndebugger;\n")
    repo.commit()
    repo.write_executable("../bin/biome", f'#!/bin/sh\nexec {real_biome()} "$@"\n')
    monkeypatch.setenv("PATH", repo.env["PATH"])
    assert gate_js.js_lint(repo.root, whole=True) == 1
    said = capsys.readouterr().out
    assert "noDebugger" in said
    assert "js/x.js:1" in said


@pytest.mark.parametrize("name", ["biome.base.json", "tsconfig.base.json"])
def test_an_edited_javascript_base_fails_the_render_check(repo: Repo, name: str) -> None:
    repo.write("js/x.js", "export {};\n")
    repo.write("pyproject.toml", _PROJECT)
    assert run_cli(["gate", "render", "--repo", str(repo.root)]).returncode == 0
    base = repo.root / ".config/blueprint" / name
    base.write_text(base.read_text().replace('"error"', '"off"').replace("true", "false"))
    assert run_cli(["gate", "render", "--check", "--repo", str(repo.root)]).returncode != 0


@pytest.mark.parametrize(
    "name",
    [".config/rule-floor.json", ".config/blueprint.toml", ".config/blueprint/biome.base.json", "vitest.config.ts", "vite.config.mjs"],
)
def test_a_changed_scope_js_lint_still_judges_when_only_what_judges_it_changed(
    repo: Repo, capsys: pytest.CaptureFixture[str], monkeypatch: pytest.MonkeyPatch, name: str
) -> None:
    repo.write("js/x.js", "export {};\n")
    repo.write(name, "{}\n" if name.endswith(".json") else "")
    repo.commit()
    repo.git("branch", "start")
    repo.git("branch", "--set-upstream-to=start")
    repo.write("README.md", "x\n")
    repo.write_executable("../bin/biome", "#!/bin/sh\necho '{\"diagnostics\": []}'\n")
    monkeypatch.setenv("PATH", repo.env["PATH"])
    gate_js.js_lint(repo.root, whole=False)
    assert "skipped" in capsys.readouterr().out, "an unrelated change starts nothing"
    repo.write(name, "{ }\n" if name.endswith(".json") else "\n")
    repo.write_executable("../bin/biome", "#!/bin/sh\necho '{\"diagnostics\": []}'\n")
    monkeypatch.setenv("PATH", repo.env["PATH"])
    gate_js.js_lint(repo.root, whole=False)
    assert "skipped" not in capsys.readouterr().out


def _adopted(repo: Repo) -> list[str]:
    for name, text in floor.bases().items():
        repo.write(f".config/blueprint/{name}", text)
    written = adopt.write(repo.root, FLOOR_TODAY)
    assert adopt.write(repo.root, FLOOR_TODAY) == [], "a second run writes nothing"
    return written


def _text(repo: Repo, rel: str) -> str:
    return (repo.root / rel).read_text(encoding="utf-8")


@pytest.mark.parametrize(
    ("before", "kept"),
    [
        (_PROJECT, ""),
        (_PROJECT + "\n[tool.ruff]\nline-length = 100  # ours\n", "line-length = 100  # ours"),
        (_PROJECT + '\n[tool.ruff.lint]\nextend-select = ["E501"]\n', 'extend-select = ["E501"]'),
        (_PROJECT + '\n[tool.pyrefly.errors]\nexplicit-any = "error"\n', 'explicit-any = "error"'),
    ],
)
def test_the_python_manifest_gets_both_lines_and_keeps_its_own(repo: Repo, before: str, kept: str) -> None:
    repo.write("backend/pyproject.toml", before)
    repo.write("backend/a.py", "")
    sample = "backend/evals/x/fixtures/pyproject.toml"
    repo.write(sample, before)
    assert _adopted(repo) == ["backend/pyproject.toml"]
    assert (repo.root / sample).read_bytes() == before.encode()
    after = _text(repo, "backend/pyproject.toml")
    tool = tomllib.loads(after)["tool"]
    assert tool["ruff"]["extend"] == "../.config/blueprint/ruff.base.toml"
    assert tool["pyrefly"]["extends"] == "../.config/blueprint/pyrefly.base.toml"
    assert kept in after
    assert floor.problems(repo.root, FLOOR_TODAY) == []


def test_a_plain_ruff_file_and_a_chain_are_extended_at_the_end(repo: Repo) -> None:
    repo.write("pyproject.toml", _PROJECT + '\n[tool.ruff]\n[tool.pyrefly]\nextends = ".config/blueprint/pyrefly.base.toml"\n')
    repo.write("demo/ruff.toml", '# ours\nextend = "../pyproject.toml"\n')
    repo.write("tools/ruff.toml", '[lint]\nextend-select = ["E501"]\n')
    repo.write("demo/a.py", "")
    repo.write("tools/b.py", "")
    assert _adopted(repo) == ["pyproject.toml", "tools/ruff.toml"]
    assert _text(repo, "demo/ruff.toml") == '# ours\nextend = "../pyproject.toml"\n'
    assert tomllib.loads(_text(repo, "tools/ruff.toml"))["extend"] == "../.config/blueprint/ruff.base.toml"
    assert floor.problems(repo.root, FLOOR_TODAY) == []


@pytest.mark.parametrize(
    ("before", "chain"),
    [
        ('{\n  // ours\n  "linter": { "enabled": true }\n}\n', ["../.config/blueprint/biome.base.json"]),
        ("{}\n", ["../.config/blueprint/biome.base.json"]),
        ('{ "extends": "./mine.json" }\n', ["../.config/blueprint/biome.base.json", "./mine.json"]),
        ('{\n  "extends": [\n    "./mine.json"\n  ]\n}\n', ["../.config/blueprint/biome.base.json", "./mine.json"]),
        ('{ "extends": [] }\n', ["../.config/blueprint/biome.base.json"]),
    ],
)
def test_biome_gets_the_base_before_its_own_configs(repo: Repo, before: str, chain: list[str]) -> None:
    repo.write("ui/biome.jsonc", before)
    repo.write("ui/mine.json", "{}\n")
    repo.write("ui/a.ts", "export {};\n")
    assert "ui/biome.jsonc" in _adopted(repo)
    assert read_jsonc(repo.root / "ui/biome.jsonc")["extends"] == chain
    assert ("// ours" in before) == ("// ours" in _text(repo, "ui/biome.jsonc"))
    assert floor.problems(repo.root, FLOOR_TODAY) == []


@pytest.mark.parametrize(
    ("before", "chain"),
    [
        ('{\n  "compilerOptions": { "strict": true }, // ours\n  "include": ["src"]\n}\n', "../.config/blueprint/tsconfig.base.json"),
        ('{ "extends": "./mine.json", "include": ["src"] }\n', ["../.config/blueprint/tsconfig.base.json", "./mine.json"]),
    ],
)
def test_tsconfig_gets_the_base(repo: Repo, before: str, chain: object) -> None:
    repo.write("ui/tsconfig.json", before)
    repo.write("ui/mine.json", "{}\n")
    repo.write("ui/biome.json", '{ "extends": ["../.config/blueprint/biome.base.json"] }\n')
    repo.write("ui/src/a.ts", "export {};\n")
    assert _adopted(repo) == ["ui/tsconfig.json"]
    assert read_jsonc(repo.root / "ui/tsconfig.json")["extends"] == chain
    assert floor.problems(repo.root, FLOOR_TODAY) == []


def test_a_config_that_already_reaches_the_floor_is_left_alone(repo: Repo) -> None:
    repo.write("ui/biome.json", '{ "extends": ["./near.json"] }\n')
    repo.write("ui/near.json", '{ "extends": ["../.config/blueprint/biome.base.json"] }\n')
    repo.write("ui/a.ts", "export {};\n")
    assert _adopted(repo) == []


_SHAPES = [
    ("biome", "linter", {"ui/biome.json": '{"extends": ["../.config/blueprint/biome.base.json"]}'}, True),
    (
        "biome",
        "linter",
        {"ui/biome.json": '{"extends": "./near.json"}', "ui/near.json": '{"extends": ["../.config/blueprint/biome.base.json"]}'},
        True,
    ),
    ("biome", "linter", {"ui/biome.json": '{"extends": "//"}', "biome.json": '{"extends": [".config/blueprint/biome.base.json"]}'}, True),
    ("biome", "linter", {"ui/biome.jsonc": "{}"}, False),
    ("biome", "linter", {"ui/biome.json": '{"extends": ["./near.json"]}', "ui/near.json": "{}"}, False),
    ("tsconfig", "types", {"ui/tsconfig.json": '{"extends": "../.config/blueprint/tsconfig.base.json"}'}, True),
    (
        "tsconfig",
        "types",
        {"ui/tsconfig.json": '{"extends": "./near"}', "ui/near.json": '{"extends": "../.config/blueprint/tsconfig.base.json"}'},
        True,
    ),
    ("tsconfig", "types", {"ui/tsconfig.json": '{"extends": "./near.json"}', "ui/near.json": "{}"}, False),
]


@pytest.mark.parametrize(("tool", "role", "files", "reached"), _SHAPES)
def test_a_profile_row_and_the_floor_check_read_the_same_chain(
    repo: Repo, tool: str, role: str, files: dict[str, str], *, reached: bool
) -> None:
    for name, text in floor.bases().items():
        repo.write(f".config/blueprint/{name}", text)
    repo.write("ui/package.json", '{"name":"ui"}')
    repo.write("ui/a.ts", "export {};\n")
    for path, text in files.items():
        repo.write(path, text)
    refused = [p for p in floor.problems(repo.root, FLOOR_TODAY) if p.startswith(f"ui/{tool}.") and "does not reach" in p]
    assert (not refused) is reached
    ctx = Context(repo=repo.root, profile=detect(repo.root, load_state(repo.root)), env=dict(repo.env))
    judged = judge_role(ctx, "node", load_profiles()["node"], role, "biome ci tsc", root="ui")
    assert (judged.verdict != "not-set-up") is reached, judged.evidence


_MANIFEST = """[project]
name = "c"
version = "0.1.0"

[tool.ruff]
extend = ".config/blueprint/ruff.base.toml"
extend-exclude = ["vendored"]
format.exclude = ["*.md"]

[tool.ruff.lint]
preview = true
select = [
    "E",
    "PLW1514",
    "XYZ999",
]
ignore = ["E501"]
extend-select = ["E999"]

[tool.ruff.lint.mccabe]
max-complexity = 20

[tool.ruff.lint.flake8-tidy-imports.banned-api]
"os.system".msg = "use subprocess.run"

[tool.pyrefly]
extends = ".config/blueprint/pyrefly.base.toml"
preset = "strict"
project-excludes = [
    "vendored/**",
]

[[tool.pyrefly.sub-config]]
matches = "tests/**"

[[tool.pyrefly.sub-config]]
matches = "more/**"

[tool.shelf-preset]
ruff-select-omitted = []

[tool.other]
kept = true
"""


def _bases(repo: Repo, manifest: str) -> None:
    for name, text in floor.bases().items():
        repo.write(f".config/blueprint/{name}", text)
    repo.write("pyproject.toml", manifest)
    repo.write("src/c/__init__.py", "")


def test_the_settings_the_floor_replaces_go_and_what_only_adds_rules_stays(repo: Repo) -> None:
    _bases(repo, _MANIFEST)
    assert replaced.drop(repo.root, FLOOR_TODAY) == ["pyproject.toml"]
    data = tomllib.loads((repo.root / "pyproject.toml").read_text(encoding="utf-8"))
    ruff = data["tool"]["ruff"]
    assert set(ruff) == {"extend", "lint"}
    assert ruff["lint"]["extend-select"] == ["E999", "XYZ999"]
    assert "select" not in ruff["lint"]
    assert "ignore" not in ruff["lint"]
    assert "preview" not in ruff["lint"]
    assert ruff["lint"].get("mccabe", {}) == {}
    assert ruff["lint"]["flake8-tidy-imports"]["banned-api"]["os.system"]["msg"] == "use subprocess.run"
    assert set(data["tool"]["pyrefly"]) == {"extends"}
    assert "shelf-preset" not in data["tool"]
    assert data["tool"]["other"] == {"kept": True}
    assert floor.problems(repo.root, FLOOR_TODAY) == []


def test_a_biome_setting_below_the_floor_goes_and_the_rest_of_the_file_stays_as_written(repo: Repo) -> None:
    for name, text in floor.bases().items():
        repo.write(f".config/blueprint/{name}", text)
    repo.write(
        "biome.jsonc",
        """{
  "extends": ["./.config/blueprint/biome.base.json"],
  // keep me
  "linter": {
    "rules": {
      "recommended": true,
      "security": { "noDangerouslySetInnerHtml": "off" }
    }
  },
  "overrides": [
    {
      "includes": ["a/*.js"],
      "formatter": { "enabled": false },
      "linter": { "rules": { "style": { "useImportType": "off" } } }
    }
  ]
}
""",
    )
    repo.write("a/x.js", "export const x = 1;\n")
    assert replaced.drop(repo.root, FLOOR_TODAY) == ["biome.jsonc"]
    assert "// keep me" in (repo.root / "biome.jsonc").read_text(encoding="utf-8")
    config = read_jsonc(repo.root / "biome.jsonc")
    assert config["linter"] == {"rules": {"security": {}}}
    assert config["overrides"] == [{"includes": ["a/*.js"], "formatter": {}, "linter": {"rules": {"style": {}}}}]
    assert floor.problems(repo.root, FLOOR_TODAY) == []


@pytest.mark.parametrize(
    ("text", "paths", "left"),
    [
        ('{"a": 1, "b": 2}', ["a"], {"b": 2}),
        ('{"a": 1, "b": 2}', ["b"], {"a": 1}),
        ('{"a": {"b": [1, {"c": "}"}]}}', ["a.b"], {"a": {}}),
        ('{"a": [{"b": 1, "c": 2}, {"b": 3}]}', ["a.b"], {"a": [{"c": 2}, {}]}),
        ('{\n  "a": 1, // why\n  "b": 2\n}\n', ["a"], {"b": 2}),
    ],
)
def test_a_json_member_is_cut_out_with_its_comma(text: str, paths: list[str], left: object) -> None:
    out = replaced.json_without(text, paths)
    assert json.loads(re.sub(r"//[^\n]*", "", out)) == left


_ADOPTING = (
    '[tool.ruff]\nextend = ".config/blueprint/ruff.base.toml"\n\n[tool.ruff.lint]\nignore = ["T201"]\n'
    '\n[tool.ruff.lint.per-file-ignores]\n"tools/*.py" = ["T201"]\n\n'
)


def test_replaced_settings_preserve_fixture_manifests(repo: Repo) -> None:
    before = '[tool.shelf-preset]\nversion = "old"\n'
    samples = ["evals/x/fixtures/pyproject.toml", "tests/fixtures/pyproject.toml"]
    repo.write("pyproject.toml", '[project]\nname = "app"\n' + before)
    for path in samples:
        repo.write(path, before)
    replaced.drop(repo.root, FLOOR_TODAY)
    for path in samples:
        assert (repo.root / path).read_bytes() == before.encode()
    assert "shelf-preset" not in (repo.root / "pyproject.toml").read_text()


_OLD_PIN = (
    '[tool.uv.sources]\nblueprint = { git = "https://github.com/yoselabs/shelf", subdirectory = "packages/blueprint", '
    'tag = "blueprint-v0.1.0" }\n\n'
)
_UNTIDY = "from __future__ import annotations\n\nimport sys\nimport os\n\n# why\nprint(sys.argv)\nexcept_me = 1\n"


def test_the_first_adoption_cuts_replaced_settings_strips_comments_fixes_what_is_safe_and_freezes_the_rest(
    repo: Repo, capsys: pytest.CaptureFixture[str]
) -> None:
    _consumer(repo, pyrefly=_PYREFLY)
    repo.write("pyproject.toml", _PROJECT + _OLD_PIN + _ADOPTING + _PYREFLY)
    repo.write("src/c/app.py", _UNTIDY)
    repo.write("tools/run.py", "import os\n\nprint(os.name)\n")
    repo.commit()
    repo.git("update-ref", "refs/remotes/origin/main", "HEAD")
    repo.git("checkout", "-q", "-b", "work")
    assert floor_adoption.due(repo.root, FLOOR_TODAY)
    said = floor_adoption.run(repo.root, FLOOR_TODAY, repo.env)
    assert said.error == ""
    progress = capsys.readouterr().err
    assert "adopt: extend configs ..." in progress
    assert "adopt: freeze findings ..." in progress
    text = (repo.root / "src/c/app.py").read_text(encoding="utf-8")
    assert "# why" not in text
    assert "import os" not in text
    assert 'ignore = ["T201"]' not in (repo.root / "pyproject.toml").read_text(encoding="utf-8")
    assert "ruff:T201" in (repo.root / findings.RECORD).read_text(encoding="utf-8")
    assert floor.problems(repo.root, FLOOR_TODAY) == []
    assert not floor_adoption.due(repo.root, FLOOR_TODAY)


def test_adoption_announces_the_step_before_it_can_time_out(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    def hanging(repo: Path, today: date) -> list[str]:
        assert "adopt: extend configs ..." in capsys.readouterr().err
        command = "extend configs"
        raise subprocess.TimeoutExpired(command, 300)

    monkeypatch.setattr(adopt, "write", hanging)
    with pytest.raises(subprocess.TimeoutExpired):
        floor_adoption.run(tmp_path, FLOOR_TODAY, {})


def test_a_repo_already_on_this_blueprint_is_not_adopted_again_by_apply(repo: Repo) -> None:
    _consumer(repo, _OLD_PIN.replace("blueprint-v0.1.0", shelf_sources.snapshot_tag()))
    repo.write("src/c/app.py", "# why\nx = 1\n")
    repo.commit()
    assert not floor_adoption.due(repo.root, FLOOR_TODAY)


def test_code_no_ruff_config_covers_gets_a_root_one_that_only_extends_the_floor(repo: Repo) -> None:
    for name, text in floor.bases().items():
        repo.write(f".config/blueprint/{name}", text)
    repo.write("backend/pyproject.toml", _PROJECT + '[tool.ruff]\nextend = "../.config/blueprint/ruff.base.toml"\n')
    repo.write("tools/loose.py", "x = 1\n")
    assert floor_adoption.root_ruff(repo.root, FLOOR_TODAY) == ["ruff.toml"]
    assert (repo.root / "ruff.toml").read_text(encoding="utf-8") == 'extend = ".config/blueprint/ruff.base.toml"\n'
    assert floor_adoption.root_ruff(repo.root, FLOOR_TODAY) == []


def test_a_repo_with_nothing_to_adopt_is_left_alone(repo: Repo) -> None:
    _consumer(repo)
    repo.commit()
    assert not floor_adoption.due(repo.root, FLOOR_TODAY)


_MISE = """[tools]
"github:biomejs/biome" = { version = "2.6.8", bin = "biome" }
"""


def test_adoption_pins_the_missing_tools_and_moves_biome_to_the_floors_version(repo: Repo) -> None:
    repo.write(".config/mise.toml", _MISE)
    repo.write("hooks/run.sh", "#!/bin/sh\necho 1\n")
    repo.fake_tool(repo.bin_dir / "mise", '[{"version": "0.9.0"}, {"version": "0.12.0"}]')
    repo.commit()
    done = floor_pins.write(repo.root, repo.env)
    assert done.error == ""
    tools = tomllib.loads((repo.root / ".config/mise.toml").read_text(encoding="utf-8"))["tools"]
    assert tools["github:biomejs/biome"]["version"] == "2.6.11"
    assert tools["shellcheck"] == "0.12.0"


def test_biome_repinning_preserves_fixture_packages(repo: Repo) -> None:
    before = '{"devDependencies":{"@biomejs/biome":"2.6.8"}}\n'
    samples = ["evals/x/fixtures/package.json", "tests/fixtures/package.json"]
    for path in ["package.json", *samples]:
        repo.write(path, before)
    repo.fake_tool(repo.bin_dir / "pnpm", "")
    assert floor_pins.write(repo.root, repo.env).error == ""
    for path in samples:
        assert (repo.root / path).read_bytes() == before.encode()
    assert (repo.root / "package.json").read_bytes() != before.encode()


def test_adoption_declares_a_module_for_code_no_module_holds(repo: Repo) -> None:
    repo.write(".config/blueprint.toml", '[[module]]\npath = "backend"\nstack = "python"\n')
    repo.write("backend/a.py", "x = 1\n")
    repo.write("backend/gates/read.js", "export const x = 1;\n")
    repo.write("hooks/run", "#!/bin/sh\necho 1\n")
    repo.commit()
    assert floor_adoption.declare_modules(repo.root, FLOOR_TODAY) == [".config/blueprint.toml"]
    held = tomllib.loads((repo.root / ".config/blueprint.toml").read_text(encoding="utf-8"))["module"]
    assert [(m["path"], m["stack"]) for m in held] == [("backend", "python"), ("backend/gates", "node"), ("hooks", "shell")]
    assert floor_adoption.declare_modules(repo.root, FLOOR_TODAY) == []


def test_adoption_declares_only_the_topmost_folder_and_never_two_modules_of_one_name(repo: Repo) -> None:
    repo.write("labs/one/build.js", "export const a = 1;\n")
    repo.write("labs/one/qa/check.js", "export const b = 1;\n")
    repo.write("x/qa/c.js", "export const c = 1;\n")
    repo.write("y/qa/d.js", "export const d = 1;\n")
    repo.commit()
    floor_adoption.declare_modules(repo.root, FLOOR_TODAY)
    held = tomllib.loads((repo.root / ".config/blueprint.toml").read_text(encoding="utf-8"))["module"]
    assert [m["path"] for m in held] == ["labs/one", "x", "y"]
    assert floor_adoption.declare_modules(repo.root, FLOOR_TODAY) == []


@given(
    st.dictionaries(st.text(st.characters(codec="ascii", categories=["L"]), min_size=1, max_size=4), st.integers(), max_size=5), st.data()
)
def test_json_without_leaves_exactly_the_other_members(held: dict[str, int], data: st.DataObject) -> None:
    cut = data.draw(st.lists(st.sampled_from(sorted(held)), unique=True) if held else st.just(list[str]()))
    left = json.loads(replaced.json_without(json.dumps(held, indent=2), cut))
    assert left == {k: v for k, v in held.items() if k not in cut}


def test_adoption_declares_python_at_its_project_and_marks_its_bare_folders(repo: Repo) -> None:
    repo.write("pyproject.toml", '[project]\nname = "c"\nversion = "0.1.0"\n')
    repo.write("src/c/__init__.py", "")
    repo.write("src/c/data/samples.py", "x = 1\n")
    repo.write("src/c/feature/__init__.py", "")
    repo.write("src/c/feature/a.py", "x = 1\n")
    sample = "evals/x/fixtures/src/c/data/samples.py"
    repo.write(sample, "x = 1\n")
    repo.commit()
    floor_adoption.declare_modules(repo.root, FLOOR_TODAY)
    held = tomllib.loads((repo.root / ".config/blueprint.toml").read_text(encoding="utf-8"))["module"]
    assert [m["path"] for m in held] == ["."]
    assert floor_adoption.package_markers(repo.root, FLOOR_TODAY, repo.env) == ["src/c/data/__init__.py"]
    assert (repo.root / sample).read_bytes() == b"x = 1\n"
    assert not (repo.root / sample).with_name("__init__.py").exists()


_GENERATOR = (
    '\n[[tool.blueprint.gate.generated]]\nname = "g"\ncommand = "mkdir -p {out}/gen && echo new > {out}/gen/a.txt"\noutputs = ["gen"]\n'
)
_PYPROJECT = '[project]\nname = "c"\nversion = "0.1.0"\ndependencies = ["pydantic>=2.7,<3"]\n'


def test_fixtures_are_put_back_as_they_were_whatever_a_fixer_did(repo: Repo) -> None:
    repo.write("pyproject.toml", _PYPROJECT)
    repo.write("tests/fixtures/snap.py", "x=1\n")
    repo.commit()
    held = adoption_moves.protected(repo.root)
    repo.write("tests/fixtures/snap.py", "x = 1\n")
    assert adoption_moves.restore(repo.root, held) == ["tests/fixtures/snap.py"]
    assert (repo.root / "tests/fixtures/snap.py").read_text(encoding="utf-8") == "x=1\n"


def test_an_allow_entry_that_hides_nothing_is_deleted(repo: Repo) -> None:
    repo.write(".config/hidden-files/allow.toml", '[allow]\n"*.md" = { reason = "gone" }\n')
    repo.write("a.py", "x = 1\n")
    repo.commit()
    assert adoption_moves.drop_dead_entries(repo.root) == [".config/hidden-files/allow.toml"]
    assert tomllib.loads((repo.root / ".config/hidden-files/allow.toml").read_text(encoding="utf-8")) == {"allow": {}}


def test_a_stale_generated_file_is_written_from_its_generator(repo: Repo) -> None:
    repo.write(
        "pyproject.toml",
        _PYPROJECT + _GENERATOR.replace('outputs = ["gen"]', 'outputs = ["gen", "evals/x/fixtures", "tests/fixtures"]'),
    )
    repo.write("gen/a.txt", "old\n")
    repo.write("gen/left.txt", "old\n")
    samples = ["evals/x/fixtures/a.txt", "tests/fixtures/a.txt"]
    for sample in samples:
        repo.write(sample, "old\n")
    repo.commit()
    assert sorted(adoption_moves.regenerate(repo.root)) == ["gen/a.txt", "gen/left.txt"]
    assert (repo.root / "gen/a.txt").read_text(encoding="utf-8") == "new\n"
    assert not (repo.root / "gen/left.txt").exists()
    for sample in samples:
        assert (repo.root / sample).read_bytes() == b"old\n"


def test_a_biome_negation_that_skips_hand_written_files_is_cut_and_one_for_generated_files_stays(repo: Repo) -> None:
    repo.declare_module("ui")
    repo.write("ui/biome.jsonc", '{\n  // keep\n  "files": { "includes": ["src/**", "!src/fixtures", "!src/gen"] }\n}\n')
    repo.write("ui/src/fixtures/a.json", "{}\n")
    repo.write("ui/src/gen/a.ts", "export const a = 1;\n")
    repo.write(
        "pyproject.toml",
        _PYPROJECT + '\n[[tool.blueprint.gate.generated]]\nname = "g"\ncommand = "true"\noutputs = ["ui/src/gen"]\n',
    )
    repo.write(".config/hidden-files/allow.toml", '[allow]\n"ui/src/fixtures" = { reason = "r" }\n"ui/src/gen" = { reason = "r" }\n')
    repo.commit()
    assert adoption_moves.lift_exclusions(repo.root) == ["ui/biome.jsonc"]
    assert (repo.root / "ui/biome.jsonc").read_text(encoding="utf-8") == (
        '{\n  // keep\n  "files": { "includes": ["src/**", "!src/gen"] }\n}\n'
    )


def test_a_fixture_is_linted_but_its_layout_is_never_judged(repo: Repo) -> None:
    js_consumer(repo)
    repo.write("package.json", '{"name":"app"}\n')
    repo.write("tests/fixtures/parity.json", '{"a":1,\n\n\n     "b":2}\n')
    repo.write("src/fixtures/parity.json", '{"a":1,\n\n\n     "b":2}\n')
    repo.write("src/fixtures/a.js", "export const a   =   1 == 2\n")
    repo.write("src/kept.json", '{"a":1,\n\n\n     "b":2}\n')
    found = node_lint.biome(repo.root, repo.root, [real_biome()], ["src", "tests"])
    assert not found.failed
    assert ("biome:format", "tests/fixtures/parity.json") not in found.lines
    assert ("biome:format", "src/fixtures/parity.json") in found.lines
    assert ("biome:format", "src/kept.json") in found.lines
    assert ("biome:suspicious/noDoubleEquals", "src/fixtures/a.js") in found.lines


def test_a_python_fixture_is_linted_but_never_formatted() -> None:
    assert code_files.laid_out(["tests/fixtures/a.py", "skills/_fixtures/b.py", "src/fixtures_loader.py"]) == [
        "skills/_fixtures/b.py",
        "src/fixtures_loader.py",
    ]


def test_adoption_freezes_an_oversize_file_and_it_only_shrinks(repo: Repo) -> None:
    repo.write("pyproject.toml", '[project]\nname = "c"\nversion = "0.1.0"\n')
    repo.write("src/c/__init__.py", "")
    repo.write("src/c/big.py", "x = 1\n" * 900)
    repo.commit()
    assert floor_adoption.freeze_sizes(repo.root, repo.env) == [".config/ratchets.json"]
    assert "900" in (repo.root / ".config/ratchets.json").read_text(encoding="utf-8")
    repo.write("src/c/big.py", "x = 1\n" * 950)
    assert floor_adoption.freeze_sizes(repo.root, repo.env) == [".config/ratchets.json"]
    assert "900" in (repo.root / ".config/ratchets.json").read_text(encoding="utf-8")


@pytest.mark.parametrize("module", [".", "ui", None])
def test_adoption_never_formats_or_strips_rendered_files(repo: Repo, module: str | None, monkeypatch: pytest.MonkeyPatch) -> None:
    if module is not None:
        prefix = "" if module == "." else f"{module}/"
        repo.write(f"{prefix}package.json", '{"name":"app"}')
        repo.write(f"{prefix}pnpm-lock.yaml", "lockfileVersion: '9.0'\n")
        repo.write(f"{prefix}biome.json", "{}")
        repo.declare_module(module)
        (repo.root / prefix / "node_modules").mkdir()
    repo.write("loose.js", "// authored\nexport const answer = 42;\n")
    rendered = {"biome.base.json": '{"formatter":{"lineWidth":140}}\n', "helper.js": "// rendered\nexport {};\n"}
    for name, text in rendered.items():
        repo.write(f".config/blueprint/{name}", text)
    calls: list[list[str]] = []

    def record_call(_where: Path, argv: list[str]) -> None:
        calls.append(argv)

    monkeypatch.setattr(floor_adoption, "_tool", record_call)
    assert floor_adoption.fix_javascript(repo.root) == ""
    comment_ban.fix(repo.root, comment_sources.code(repo.root), records_published=True)
    for name, text in rendered.items():
        assert (repo.root / ".config/blueprint" / name).read_text() == text
    assert calls
    assert not any(".config/blueprint/" in arg for call in calls for arg in call)


def test_the_shipped_biome_floor_is_stable_under_its_own_formatter(repo: Repo) -> None:
    before = floor.bases()["biome.base.json"]
    repo.write("biome.json", before)
    done = subprocess.run(
        ["biome", "format", "--stdin-file-path=biome.base.json"],
        input=before,
        cwd=repo.root,
        env=repo.env,
        capture_output=True,
        text=True,
        check=False,
        timeout=30,
    )
    assert done.returncode == 0, done.stderr
    assert done.stdout == before
