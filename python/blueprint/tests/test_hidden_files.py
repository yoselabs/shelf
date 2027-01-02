from __future__ import annotations

import json
import shutil
import time
from datetime import date
from typing import TYPE_CHECKING

import pytest
from blueprint.model import Verdict
from blueprint.runner import run, run_audit
from blueprint.stacks.node import typescript_programs
from blueprint.stacks.node.testing import node_workspace
from hypothesis import given
from hypothesis import strategies as st
from python.blueprint.tests.apply_plan_support import audit_checks, fake_the_cli_tools

from blueprint import adoption_moves, allow_cleanup, grants, hidden_files, render, status

if TYPE_CHECKING:
    from pathlib import Path

    from blueprint.testing import Repo

_ROW = "stack.hidden-files"
_PYPROJECT = '[project]\nname = "x"\nversion = "0"\nrequires-python = ">=3.12"\n'
_TODAY = date(2026, 12, 8)
_HIDDEN = {f"{d}/x.py": "" for d in ("gen", "a", "b", "c", "evals/a/fixture", "evals/b/fixture", "bench")} | {"bench/run_a.py": ""}


def test_undeclared_nested_parts_keep_hidden_file_audits(repo: Repo) -> None:
    node_workspace(repo)
    repo.write("frontend/e2e/biome.json", '{"files":{"includes":["**", "!src/value.ts"]}}')
    hiders = [h for h in hidden_files.found(repo.root) if h.subject == "frontend/e2e/src/value.ts"]
    assert len(hiders) == 1
    row = next(r for r in run(repo.root, concern="stack", env=repo.env).rows if r.id == _ROW)
    assert row.verdict is Verdict.FAILING
    assert "frontend/e2e/src/value.ts" in row.evidence


def _python(repo: Repo, extra: str = "", files: dict[str, str] | None = None) -> None:
    repo.write("pyproject.toml", _PYPROJECT + extra)
    repo.write("uv.lock", "version = 1\n")
    for path, text in (files or {"src/x/__init__.py": "", **_HIDDEN}).items():
        repo.write(path, text)
    repo.commit()


def _problems(repo: Repo) -> list[str]:
    return hidden_files.problems(repo.root, _TODAY)


def _allow(repo: Repo, body: str) -> None:
    repo.write(hidden_files.ALLOW_FILE, f"[allow]\n{body}")
    repo.commit()


@pytest.mark.parametrize("extra", ['[tool.ruff]\nexclude = ["gen"]\n'])
def test_the_row_searches_for_skip_headers_once(repo: Repo, monkeypatch: pytest.MonkeyPatch, extra: str) -> None:
    _python(repo, extra)
    log = repo.bin_dir / "git.log"
    real = shutil.which("git")
    repo.write_executable(str(repo.bin_dir / "git"), f"#!/bin/sh\necho \"$*\" >> '{log}'\nexec '{real}' \"$@\"\n")
    monkeypatch.setenv("PATH", repo.env["PATH"])
    assert [r.id for r in run(repo.root, concern="stack", env=repo.env).rows if r.id == _ROW] == [_ROW]
    assert len([line for line in log.read_text(encoding="utf-8").splitlines() if "grep " in line and "pyrefly:" in line]) == 1


@pytest.mark.parametrize("command", ["pnpm exec tsc --noEmit", "uv run python -I -m blueprint gate folder-types --repo .."])
@pytest.mark.parametrize("checked", [True, False])
@pytest.mark.parametrize("excluded", [True, False])
def test_root_typescript_exclusions_require_the_gate_to_check_each_file(repo: Repo, command: str, *, checked: bool, excluded: bool) -> None:
    repo.declare_module(".")
    repo.write("tsconfig.json", '{"exclude":["backend", "frontend"]}')
    for folder in ("backend", "frontend"):
        repo.write(f"{folder}/tsconfig.json", json.dumps({"include": ["src"], "exclude": ["src/missed.ts"] if excluded else []}))
        repo.write(f"{folder}/src/main.ts", "export {};\n")
        repo.write(f"{folder}/src/missed.ts", "export {};\n")
        repo.write(f"{folder}/mod.just", f"types:\n    {command}\n")
    dependencies = " backend::types frontend::types" if checked else ""
    repo.write("justfile", f"mod backend\nmod frontend\ncheck: types{dependencies}\n\ntypes:\n    pnpm exec tsc --noEmit\n")
    found = [h for h in hidden_files.found(repo.root) if h.kind.startswith("tsconfig")]
    assert {h.subject for h in found} == ({"backend", "frontend"} if not checked or excluded else set())


@pytest.mark.parametrize("option", ["--noCheck", "--noCheck=true", "--showConfig", "--listFilesOnly"])
def test_a_nested_gate_command_that_does_not_check_types_cannot_excuse_an_exclusion(repo: Repo, option: str) -> None:
    repo.declare_module(".")
    repo.write("tsconfig.json", '{"exclude":["backend"]}')
    repo.write("backend/tsconfig.json", "{}")
    repo.write("backend/src/main.ts", "export {};\n")
    repo.write("justfile", f"check:\n    pnpm exec tsc --noEmit\n    pnpm exec tsc -p backend {option}\n")
    assert any(h.subject == "backend" for h in hidden_files.found(repo.root))


def test_the_rendered_node_gate_covers_the_backend_and_frontend_programs(repo: Repo) -> None:
    for folder in (".", "backend", "frontend"):
        repo.declare_module(folder)
        prefix = "" if folder == "." else folder + "/"
        repo.write(prefix + "package.json", "{}")
        repo.write(prefix + "pnpm-lock.yaml", "lockfileVersion: '9.0'\n")
        selection = {"exclude": ["backend", "frontend"]} if folder == "." else {"include": ["src"]}
        repo.write(prefix + "tsconfig.json", json.dumps(selection))
        repo.write(prefix + "src/main.ts", "export {};\n")
    render.write(repo.root)
    assert not [h for h in hidden_files.found(repo.root) if h.kind.startswith("tsconfig")]
    assert not typescript_programs.measure(repo.root)


@pytest.mark.parametrize("setting", [False, True, "inherited"])
@pytest.mark.parametrize("js_checked", [False, True])
def test_typescript_exclusion_keeps_unchecked_javascript_when_its_owner_checks_js(
    repo: Repo, *, setting: bool | str, js_checked: bool
) -> None:
    repo.declare_module(".")
    options = {"extends": "./base.json"} if setting == "inherited" else {"compilerOptions": {"checkJs": setting}}
    repo.write("base.json", '{"compilerOptions":{"checkJs":true}}')
    repo.write("tsconfig.json", json.dumps({**options, "exclude": ["backend"]}))
    repo.write("backend/src/main.ts", "export {};\n")
    repo.write("backend/src/legacy.js", "export {};\n")
    repo.write("backend/tsconfig.json", json.dumps({"compilerOptions": {"checkJs": js_checked}, "include": ["src"]}))
    repo.write("backend/mod.just", "types:\n    pnpm exec tsc --noEmit\n")
    repo.write("justfile", "mod backend\ncheck: types backend::types\n\ntypes:\n    pnpm exec tsc --noEmit\n")
    hidden = any(h.subject == "backend" for h in hidden_files.found(repo.root))
    assert hidden is (setting is not False and not js_checked)


def test_a_repo_that_hides_nothing_has_no_problem(repo: Repo) -> None:
    _python(repo)
    assert _problems(repo) == []


def test_a_ruff_exclude_with_no_reason_is_named(repo: Repo) -> None:
    _python(repo, '[tool.ruff]\nextend-exclude = ["gen/*"]\n')
    [line] = _problems(repo)
    assert "gen/*" in line
    assert "ruff" in line
    assert "blueprint exception add allow <path> --reason <why>" in line


def test_every_ruff_exclude_key_counts(repo: Repo) -> None:
    _python(repo, '[tool.ruff]\nexclude = ["a/*"]\n[tool.ruff.lint]\nexclude = ["b/*"]\n[tool.ruff.format]\nexclude = ["c/*"]\n')
    text = "\n".join(_problems(repo))
    assert all(glob in text for glob in ("a/*", "b/*", "c/*"))


@pytest.mark.parametrize(
    "extra",
    ['[tool.ruff.format]\nexclude = ["*.md"]\n', '[tool.pyrefly]\nproject-excludes = ["**/.[!/.]*"]\n'],
    ids=["documents", "dot-folders-without-code"],
)
def test_an_exclusion_that_hides_no_code_is_not_listed(repo: Repo, extra: str) -> None:
    _python(repo, extra, {"src/x/__init__.py": "", "README.md": "# x\n", ".config/a.toml": ""})
    assert _problems(repo) == []


def test_a_dot_folder_holding_code_is_listed(repo: Repo) -> None:
    _python(repo, '[tool.pyrefly]\nproject-excludes = ["**/.[!/.]*"]\n', {"src/x/__init__.py": "", ".hooks/run.py": ""})
    assert any("**/.[!/.]*" in line for line in _problems(repo))


def test_a_reason_in_the_allow_file_silences_it(repo: Repo) -> None:
    _python(repo, '[tool.ruff]\nextend-exclude = ["gen/*"]\n')
    _allow(repo, '"gen/*" = "generated code, never edited by hand"\n')
    assert _problems(repo) == []


def test_an_allow_key_may_be_a_pattern(repo: Repo) -> None:
    _python(repo, '[tool.ruff]\nextend-exclude = ["evals/a/fixture", "evals/b/fixture"]\n')
    _allow(repo, '"evals/*" = "fixtures are inputs the evals judge"\n')
    assert _problems(repo) == []


def test_an_entry_with_no_reason_fails(repo: Repo) -> None:
    _python(repo, '[tool.ruff]\nextend-exclude = ["gen/*"]\n')
    _allow(repo, '"gen/*" = ""\n')
    assert any("no reason" in line for line in _problems(repo))


def test_an_entry_that_hides_nothing_any_more_fails(repo: Repo) -> None:
    _python(repo)
    _allow(repo, '"gone/*" = "was generated"\n')
    assert any("gone/*" in line and "no longer" in line for line in _problems(repo))


def test_an_entry_past_its_until_fails(repo: Repo) -> None:
    _python(repo, '[tool.ruff]\nextend-exclude = ["gen/*"]\n')
    _allow(repo, '"gen/*" = { reason = "temporary", until = 2026-12-01 }\n')
    assert any("ran out" in line for line in _problems(repo))


def test_a_per_file_ignore_of_all_hides_the_file_but_one_rule_does_not(repo: Repo) -> None:
    _python(repo, '[tool.ruff.lint.per-file-ignores]\n"a/*" = ["ALL"]\n"b/*" = ["S101"]\n')
    [line] = _problems(repo)
    assert "a/*" in line
    assert "b/*" not in line


def test_a_bare_ruff_noqa_header_hides_the_file(repo: Repo) -> None:
    _python(repo, files={"src/x/__init__.py": "", "src/x/old.py": "# ruff: noqa\nimport os\n"})
    [line] = _problems(repo)
    assert "src/x/old.py" in line


def test_a_ruff_noqa_for_named_rules_does_not(repo: Repo) -> None:
    _python(repo, files={"src/x/__init__.py": "", "src/x/old.py": "# ruff: noqa: F401\nimport os\n"})
    assert _problems(repo) == []


def test_a_pyrefly_ignore_errors_header_hides_the_file(repo: Repo) -> None:
    _python(repo, files={"src/x/__init__.py": "", "src/x/old.py": "# pyrefly: ignore-errors\nx: int = 'a'\n"})
    [line] = _problems(repo)
    assert "src/x/old.py" in line


def test_a_pyrefly_exclude_is_listed(repo: Repo) -> None:
    _python(repo, '[tool.pyrefly]\nproject-excludes = ["bench/run_*.py"]\n')
    [line] = _problems(repo)
    assert "bench/run_*.py" in line
    assert "pyrefly" in line


def test_a_file_outside_pyrefly_project_includes_is_listed_by_folder(repo: Repo) -> None:
    _python(
        repo,
        '[tool.pyrefly]\nproject-includes = ["src"]\n',
        {"src/x/__init__.py": "", "tests/test_a.py": "", "tests/test_b.py": "", "conftest.py": ""},
    )
    text = "\n".join(_problems(repo))
    assert "tests/*" in text
    assert "conftest.py" in text
    assert "src" not in text.replace("src/", "")
    assert text.count("tests/*") == 1


def test_the_include_gap_is_justified_like_the_rest(repo: Repo) -> None:
    _python(repo, '[tool.pyrefly]\nproject-includes = ["src"]\n', {"src/x/__init__.py": "", "tests/test_a.py": ""})
    _allow(repo, '"tests/*" = "root tests are outside the type gate by decision"\n')
    assert _problems(repo) == []


def test_a_biome_negation_and_a_tsconfig_exclude_are_listed(repo: Repo) -> None:
    repo.declare_module("ui")
    repo.write("ui/package.json", '{"name":"app"}\n')
    repo.write("ui/biome.json", '{ // comments are legal\n  "files": { "includes": ["src/**", "!tests/fixtures",], },\n}\n')
    repo.write("ui/tsconfig.json", '{"compilerOptions": {}, /* c */ "include": ["src"], "exclude": ["src/legacy"]}\n')
    repo.write("ui/src/a.ts", "export {}\n")
    repo.write("ui/tests/fixtures/f.ts", "export {}\n")
    repo.write("ui/src/legacy/old.ts", "export {}\n")
    repo.commit()
    text = "\n".join(_problems(repo))
    assert "ui/tests/fixtures" not in text
    assert "ui/src/legacy" in text


def test_a_node_file_outside_tsconfig_include_is_listed(repo: Repo) -> None:
    repo.declare_module("ui")
    repo.write("ui/tsconfig.json", '{"include": ["src"]}\n')
    repo.write("ui/src/a.ts", "export {}\n")
    repo.write("ui/scripts/b.ts", "export {}\n")
    repo.commit()
    [line] = _problems(repo)
    assert "ui/scripts/*" in line


def test_a_ts_nocheck_header_hides_the_file(repo: Repo) -> None:
    repo.declare_module("ui")
    repo.write("ui/tsconfig.json", '{"include": ["src"]}\n')
    repo.write("ui/src/a.ts", "// @ts-nocheck\nexport {}\n")
    repo.commit()
    [line] = _problems(repo)
    assert "ui/src/a.ts" in line


def test_the_audit_reads_one_git_grep_not_every_file(repo: Repo) -> None:
    files = {f"src/x/m{i}.py": "x = 1\n" for i in range(300)}
    _python(repo, files={"src/x/__init__.py": "", **files})
    start = time.perf_counter()
    assert _problems(repo) == []
    assert time.perf_counter() - start < 5


def test_the_row_runs_in_the_gate(repo: Repo) -> None:
    _python(repo, '[tool.ruff]\nextend-exclude = ["gen/*"]\n')
    row = {r.id: r for r in run(repo.root, concern="stack", env=repo.env).rows}[_ROW]
    assert row.verdict is Verdict.FAILING
    assert "gen/*" in row.evidence


def test_the_row_passes_when_every_hider_has_a_reason(repo: Repo) -> None:
    _python(repo, '[tool.ruff]\nextend-exclude = ["gen/*"]\n')
    _allow(repo, '"gen/*" = "generated"\n')
    assert {r.id: r for r in run_audit(repo.root, concern="stack", env=repo.env).rows}[_ROW].verdict is Verdict.PASSING


_SEGMENT = st.text(alphabet="abcxyz._-", min_size=1, max_size=6).filter(lambda s: s not in {".", ".."})


@given(path=st.lists(_SEGMENT, min_size=1, max_size=5), pattern=st.text(max_size=20))
def test_reaches_never_raises_and_a_path_reaches_itself_and_what_holds_it(path: list[str], pattern: str) -> None:
    whole = "/".join(path)
    hidden_files.reaches(pattern, whole)
    assert hidden_files.reaches(whole, whole)
    assert hidden_files.reaches(path[0], whole)
    assert hidden_files.reaches("*", path[0])


def test_in_backend_a_dot_dot_exclude_is_named_by_the_repo_folder_it_hides(repo: Repo) -> None:
    repo.write("backend/pyproject.toml", _PYPROJECT + '[tool.ruff]\nextend-exclude = ["../frontend", "gen"]\n')
    repo.write("backend/uv.lock", "version = 1\n")
    repo.write("backend/src/x/__init__.py", "")
    repo.write("backend/gen/x.py", "")
    repo.write("frontend/build_stamp.py", "")
    repo.commit()
    subjects = {h.subject for h in hidden_files.found(repo.root)}
    assert subjects == {"frontend", "backend/gen"}


def _node_ui(repo: Repo, biome: str, files: dict[str, str]) -> None:
    repo.declare_module("ui")
    repo.write("ui/biome.json", biome)
    for path, text in files.items():
        repo.write(f"ui/{path}", text)
    repo.commit()


def test_a_biome_includes_gap_never_lists_a_tool_config_or_a_lock_file(repo: Repo) -> None:
    _node_ui(
        repo,
        '{"files": {"includes": ["src/**"]}}',
        {
            "src/a.ts": "export {}\n",
            "knip.jsonc": "{}\n",
            ".dependency-cruiser.cjs": "module.exports = {}\n",
            "tsconfig.json": "{}\n",
            "package.json": "{}\n",
            "package-lock.json": "{}\n",
            "dev/server.mjs": "export {}\n",
        },
    )
    assert _problems(repo) == [
        "ui/dev/*: biome includes does not reach it; use `blueprint exception add allow <path> --reason <why>`, or remove the ignore"
    ]


def test_a_biome_negation_of_a_lock_file_is_not_listed(repo: Repo) -> None:
    _node_ui(repo, '{"files": {"includes": ["src/**", "!pnpm-lock.yaml"]}}', {"src/a.ts": "export {}\n", "pnpm-lock.yaml": "x: 1\n"})
    assert _problems(repo) == []


@pytest.mark.parametrize("subject", [".beads", ".beads/**", "**/.beads/**"])
def test_biome_tracker_exclusions_need_no_owner_approval_but_other_hidden_paths_do(repo: Repo, subject: str) -> None:
    repo.declare_module(".")
    repo.write("biome.json", '{"files": {"includes": ["**", "!!' + subject + '", "!!.private/**", "!!.beads-backup/**"]}}')
    for folder in (".beads", ".private", ".beads-backup"):
        repo.write(f"{folder}/hooks/run.js", "export {}\n")
    _allow(repo, f'"{subject}" = "tracker state"\n".private/**" = "private"\n".beads-backup/**" = "backup"\n')
    text = (repo.root / "biome.json").read_text()
    adoption_moves.lift_exclusions(repo.root)
    assert f'"!!{subject}"' in (repo.root / "biome.json").read_text()
    repo.write("biome.json", text)
    unsigned = grants.unsigned(repo.root, _TODAY)
    assert not any(f"{subject!r}:" in problem for problem in unsigned), unsigned
    assert subject in hidden_files.redundant(repo.root)
    allow_cleanup.write(repo.root, allow_cleanup.plan(repo.root))
    assert not any(problem.startswith(f"{subject}:") for problem in _problems(repo))
    unsigned = grants.unsigned(repo.root, _TODAY)
    assert any(".private/**" in problem for problem in unsigned)
    assert any(".beads-backup/**" in problem for problem in unsigned)


@pytest.mark.parametrize("config", ["biome.json", "biome.jsonc"])
@pytest.mark.parametrize("negation", ["!", "!!"])
def test_a_nested_biome_exclusion_of_authored_code_needs_a_reason(repo: Repo, config: str, negation: str) -> None:
    _node_ui(repo, '{"files": {"includes": ["**"]}}', {"src/private/a.ts": "export const a: any = 1;\n"})
    repo.write(
        f"ui/src/{config}",
        '{"root": false, "files": {"includes": ["**", "' + negation + 'private/**"]}}',
    )
    assert any("ui/src/private" in problem and "biome" in problem for problem in _problems(repo))


@pytest.mark.parametrize(
    ("suffix", "violation"),
    [
        ("css", "a { color: red; color: blue; }\n"),
        ("cts", "export const a: any = 1;\n"),
        ("mts", "export const a: any = 1;\n"),
        ("json", '{"a": 1, "a": 2}\n'),
        ("js", "debugger;\n"),
    ],
)
def test_a_biome_positive_include_gap_covers_each_authored_language(repo: Repo, suffix: str, violation: str) -> None:
    _node_ui(repo, '{"files": {"includes": ["src/**"]}}', {f"styles/a.{suffix}": violation})
    assert any("ui/styles" in problem and "biome" in problem for problem in _problems(repo))


@pytest.mark.parametrize("negation", ["!", "!!"])
def test_a_biome_negation_of_authored_code_needs_a_reason(repo: Repo, negation: str) -> None:
    _node_ui(
        repo,
        '{"files": {"includes": ["**", "' + negation + 'private/**"]}}',
        {"private/a.ts": "export const a: any = 1;\n"},
    )
    assert any("ui/private" in problem and "biome" in problem for problem in _problems(repo))


def test_an_exclusion_that_matches_no_file_is_not_listed(repo: Repo) -> None:
    repo.write(".gitignore", ".dev/\n")
    repo.write(".dev/cache.py", "")
    _python(repo, '[tool.ruff]\nextend-exclude = ["node_modules", ".dev", "nothing/*"]\n', {"src/x/__init__.py": ""})
    assert _problems(repo) == []


def test_an_allow_entry_for_an_exclusion_that_hides_nothing_is_reported(repo: Repo) -> None:
    repo.write(".gitignore", ".dev/\n")
    _python(repo, '[tool.ruff]\nextend-exclude = [".dev"]\n', {"src/x/__init__.py": ""})
    _allow(repo, '".dev" = "git-ignored dev data"\n')
    assert any(".dev" in line and "no longer hides anything" in line for line in _problems(repo))


@pytest.mark.parametrize(("folder", "name"), [("src", ".secret.py"), ("tools", "x.config.py")])
@pytest.mark.parametrize("suffix", ["", "/*", "/**"])
def test_folder_exclusions_of_unusual_python_names_still_need_the_owners_yes(repo: Repo, folder: str, name: str, suffix: str) -> None:
    subject = folder + suffix
    repo.write("pyproject.toml", _PYPROJECT + f'[tool.ruff]\nexclude = ["{subject}"]\n')
    repo.write("uv.lock", "version = 1\n")
    repo.write(f"{folder}/{name}", "value = 1\n")
    rows = {r.id: r for r in run(repo.root, env=repo.env, today=_TODAY).rows}
    assert rows[_ROW].verdict is Verdict.FAILING, rows[_ROW].evidence
    assert subject in rows[_ROW].evidence
    repo.write(hidden_files.ALLOW_FILE, f'[allow]\n"{subject}" = "handwritten code"\n')
    rows = {r.id: r for r in run(repo.root, env=repo.env, today=_TODAY).rows}
    assert rows[_ROW].verdict is Verdict.PASSING, rows[_ROW].evidence
    assert rows["layout.exceptions-confirmed"].verdict is Verdict.FAILING, rows["layout.exceptions-confirmed"].evidence
    planned = status.judged(repo.root, repo.env, audit=False, concern=None)
    assert not planned.run.allow_deletions


@pytest.mark.parametrize(
    ("record", "proof", "suffix"),
    [
        ('"old exception"', "build", ""),
        ('"old exception"', "build", "/*"),
        ('"old exception"', "build", "/**"),
        ('"old exception"', "generated", ""),
        ('"old exception"', "components", ""),
        ('"old exception"', "unbuilt", ""),
        ('"old exception"', "unlocked", ""),
        ('"old exception"', "unselected", ""),
        ('"old exception"', "ungenerated", ""),
        ('"old exception"', "mixed", ""),
        ('{ reason = "old", decided_by = "owner", confirmed_on = 2026-12-01 }', "build", ""),
        ('{ reason = "old", decided_by = "owner", confirmed_on = 2026-12-01 }', "generated", "/*"),
        ('{ reason = "old", decided_by = "owner", confirmed_on = 2026-12-01 }', "components", "/**"),
    ],
)
def test_hidden_output_needs_no_exception_only_when_the_gate_proves_it(repo: Repo, suffix: str, proof: str, record: str) -> None:
    repo.declare_module("frontend")
    state = (repo.root / ".config/blueprint.toml").read_text(encoding="utf-8")
    repo.write(".config/blueprint.toml", state + 'build = "frontend/dist"\n')
    repo.write("frontend/package.json", "{}\n")
    if proof != "unlocked":
        repo.write("frontend/pnpm-lock.yaml", "lockfileVersion: '9.0'\n")
    if proof != "unbuilt":
        repo.write("frontend/vite.config.ts", "export default {}\n")
    if proof == "unselected":
        repo.declare_module("aaa")
        repo.write("aaa/pnpm-lock.yaml", "lockfileVersion: '9.0'\n")
    output = "src/gen" if proof in {"generated", "ungenerated", "mixed"} else "dist"
    target = "components.json" if proof == "components" else output + suffix
    generated = (
        '[[tool.blueprint.gate.generated]]\nname = "api"\ncommand = "python scripts/api.py --out {out}"\noutputs = ["frontend/src/gen"]\n'
    )
    if proof == "ungenerated":
        generated = generated.replace("{out}", ".")
    repo.write("backend/pyproject.toml", _PYPROJECT + generated)
    repo.write("backend/uv.lock", "version = 1\n")
    repo.write("frontend/biome.json", '{"files": {"includes": ["**", "!' + target + '"]}}\n')
    repo.write("frontend/components.json", "{}\n")
    repo.write(f"frontend/{output}/x.ts", "export {}\n")
    if proof == "mixed":
        target = "src" + suffix
        repo.write("frontend/biome.json", '{"files": {"includes": ["**", "!' + target + '"]}}\n')
        repo.write("frontend/src/handwritten.ts", "export {}\n")
    needed = proof in {"unbuilt", "unlocked", "ungenerated", "mixed"}
    rows = {r.id: r for r in run(repo.root, env=repo.env, today=_TODAY).rows}
    assert rows[_ROW].verdict.is_bad is needed, rows[_ROW].evidence
    repo.write(hidden_files.ALLOW_FILE, '[allow]\n"frontend/' + target + '" = ' + record + "\n")
    rows = {r.id: r for r in run(repo.root, env=repo.env, today=_TODAY).rows}
    assert rows[_ROW].verdict is Verdict.PASSING, rows[_ROW].evidence
    assert rows["layout.exceptions-confirmed"].verdict.is_bad is (needed or "decided_by" in record), rows[
        "layout.exceptions-confirmed"
    ].evidence


def _allow_entries(repo: Repo, spelling: str, newline: str) -> tuple[Path, bytes, bytes]:
    repo.write("pyproject.toml", _PYPROJECT)
    repo.write(".config/mise.toml", "[tools]\n")
    repo.declare_module("frontend")
    state = (repo.root / ".config/blueprint.toml").read_text(encoding="utf-8")
    repo.write(".config/blueprint.toml", state + 'build = "frontend/dist"\n')
    repo.write("frontend/package.json", "{}\n")
    repo.write("frontend/pnpm-lock.yaml", "lockfileVersion: '9.0'\n")
    repo.write("frontend/vite.config.ts", "export default {}\n")
    repo.write("frontend/dist/x.js", "export {}\n")
    repo.write("frontend/src/gen/api.ts", "export {}\n")
    repo.write("frontend/tests/fixtures/sample.ts", "export {}\n")
    repo.write("frontend/src/own.ts", "export {}\n")
    repo.write("frontend/components.json", "{}\n")
    repo.write("frontend/biome.json", '{"files":{"includes":["**", "!dist", "!src/gen", "!components.json", "!src/own.ts"]}}\n')
    repo.write(
        "pyproject.toml",
        _PYPROJECT + ('[[tool.blueprint.gate.generated]]\nname = "api"\ncommand = "echo {out}"\noutputs = ["frontend/src/gen"]\n'),
    )
    prefix = "# café\n[allow] # keep\n"
    dead = (
        '"frontend/src/gen" = "generated"\n'
        '"frontend/dist" = { reason = "old" }\n'
        '"frontend/dist/*" = ""\n'
        '"frontend/components.json" = "config"\n'
        '"frontend/tests/fixtures" = "samples"\n'
    )
    suffix = '\n# keep this comment\n"frontend/src/own.ts" = "owner still needed"\n'
    if spelling == "table":
        dead = (
            '[allow."frontend/src/gen"]\nreason = """generated\n[allow.fake]\n"""\n'
            '[allow."frontend/dist"]\nreason = "old"\n'
            '[allow."frontend/dist/*"]\nreason = ""\n'
            '[allow."frontend/components.json"]\nreason = "config"\n'
            '[allow."frontend/tests/fixtures"]\nreason = "samples"\n'
        )
        suffix = '\n# keep this comment\n[allow."frontend/src/own.ts"]\nreason = "owner still needed"\n'
    elif spelling == "dotted":
        dead = dead.replace(' = "generated"', '.reason = "generated"').replace(' = "config"', '.reason = "config"')
    path = repo.write(hidden_files.ALLOW_FILE, "")
    original = (prefix + dead + suffix).replace("\n", newline).encode()
    path.write_bytes(original)
    return path, original, (prefix + suffix).replace("\n", newline).encode()


def test_apply_deletes_recognised_allow_entries_preserving_every_other_byte(repo: Repo, monkeypatch: pytest.MonkeyPatch) -> None:
    audit_checks(monkeypatch, _ROW, "layout.exceptions-confirmed")
    fake_the_cli_tools(repo, monkeypatch)
    path, original, expected = _allow_entries(repo, "inline", "\r\n")
    planned = status.judged(repo.root, repo.env, audit=False, concern=None)
    found = status.build(repo.root, repo.env, planned.run, planned.fixable)
    assert path.read_bytes() == original
    assert hidden_files.ALLOW_FILE in status.text(found)
    drifted = original.replace(b"# ", b"# changed ", 1)
    path.write_bytes(drifted)
    assert status.apply(repo.root, repo.env, found.digest) == 2
    assert path.read_bytes() == drifted
    path.write_bytes(original)
    assert status.apply(repo.root, repo.env, found.digest) in {0, 1}
    assert path.read_bytes() == expected


@pytest.mark.parametrize(
    ("spelling", "newline"),
    [("inline", "\n"), ("table", "\n"), ("table", "\r\n"), ("dotted", "\n"), ("dotted", "\r\n")],
    ids=["inline-lf", "table-lf", "table-crlf", "dotted-lf", "dotted-crlf"],
)
def test_cleanup_deletes_recognised_allow_entries_preserving_every_other_byte(repo: Repo, spelling: str, newline: str) -> None:
    path, original, expected = _allow_entries(repo, spelling, newline)
    deletions = allow_cleanup.plan(repo.root)
    assert path.read_bytes() == original
    assert [deletion.path for deletion in deletions] == [hidden_files.ALLOW_FILE]
    assert deletions[0].before == original
    assert deletions[0].after == expected
    drifted = original.replace(b"# ", b"# changed ", 1)
    path.write_bytes(drifted)
    assert allow_cleanup.plan(repo.root) != deletions
    assert path.read_bytes() == drifted
    path.write_bytes(original)
    assert allow_cleanup.write(repo.root, deletions) == frozenset({hidden_files.ALLOW_FILE})
    assert path.read_bytes() == expected


@pytest.mark.parametrize(
    "command",
    [
        "pnpm exec tsc --noEmit backend/src/main.ts",
        "pnpm exec tsc -p backend --strict false",
        "pnpm exec tsc -p backend --noImplicitAny=false",
        "pnpm exec tsc -p backend/build.json",
        "pnpm exec tsc -p backend || true",
        "pnpm exec tsc -p backend; true",
        "-pnpm exec tsc -p backend",
        "just types; true",
    ],
)
def test_exclusion_requires_floor_judged_failure_propagating_program(repo: Repo, command: str) -> None:
    repo.declare_module(".")
    repo.write("tsconfig.json", '{"exclude":["backend"]}')
    repo.write("backend/tsconfig.json", "{}")
    repo.write("backend/build.json", "{}")
    repo.write("backend/src/main.ts", "export {};\n")
    repo.write("justfile", f"check:\n    {command}\n\ntypes:\n    pnpm exec tsc -p backend\n")
    assert any(h.subject == "backend" for h in hidden_files.found(repo.root))


@pytest.mark.parametrize("base", ['"missing-package"', '"./invalid.json"'])
def test_unreadable_inherited_config_keeps_the_hider(repo: Repo, base: str) -> None:
    repo.declare_module(".")
    repo.write("tsconfig.json", '{"exclude":["backend"],"extends":' + base + "}")
    repo.write("invalid.json", "{invalid")
    repo.write("backend/src/main.ts", "export {};\n")
    repo.write("justfile", "check:\n    pnpm exec tsc --noEmit\n")
    assert any(h.subject == "backend" for h in hidden_files.found(repo.root))
