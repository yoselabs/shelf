from __future__ import annotations

import json
import subprocess
from datetime import date
from functools import cache
from pathlib import Path
from typing import TYPE_CHECKING

import pytest
from blueprint.profile import detect, load_state
from blueprint.stacks.node import gate_js, node_lint
from blueprint.testing import run_cli

from blueprint import findings_baseline, floor, grants, setting_scan, toolchain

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
    annotation = "/**" + prose + " @type {import('dependency-cruiser').IConfiguration} */\n"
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
