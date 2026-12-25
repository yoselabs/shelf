"""The hidden-files audit: each ignore that keeps a file out of the lint and type gates is listed; one with no written reason is flagged.

Replaces the blind-spots gate step (canary copies of every tracked file: ~26 s a run, rerun on any `*.py` change). The audit reads config
and one `git grep`; it runs only inside `/blueprint` audit, never in `just check`.
"""

from __future__ import annotations

import time
from datetime import date
from typing import TYPE_CHECKING

import pytest
from blueprint import hidden_files
from blueprint.model import Verdict
from blueprint.runner import run, run_audit
from hypothesis import given
from hypothesis import strategies as st

if TYPE_CHECKING:
    from blueprint.testing import Repo

_ROW = "stack.hidden-files"
_PYPROJECT = '[project]\nname = "x"\nversion = "0"\nrequires-python = ">=3.12"\n'
_TODAY = date(2026, 12, 8)
# files the excluded globs of the tests below really hide: an exclusion matching no file hides nothing and is never listed
_HIDDEN = {f"{d}/x.py": "" for d in ("gen", "a", "b", "c", "evals/a/fixture", "evals/b/fixture", "bench")} | {"bench/run_a.py": ""}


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


def test_a_repo_that_hides_nothing_has_no_problem(repo: Repo) -> None:
    _python(repo)
    assert _problems(repo) == []


def test_a_ruff_exclude_with_no_reason_is_named(repo: Repo) -> None:
    _python(repo, '[tool.ruff]\nextend-exclude = ["gen/*"]\n')
    [line] = _problems(repo)
    assert "gen/*" in line
    assert "ruff" in line
    assert hidden_files.ALLOW_FILE in line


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
    """A python tool's exclusion counts only when it reaches a file the interpreter would load."""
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
    assert "src" not in text.replace("src/", "")  # the included folder is not a problem
    assert text.count("tests/*") == 1  # one line a folder, not one a file


def test_the_include_gap_is_justified_like_the_rest(repo: Repo) -> None:
    _python(repo, '[tool.pyrefly]\nproject-includes = ["src"]\n', {"src/x/__init__.py": "", "tests/test_a.py": ""})
    _allow(repo, '"tests/*" = "root tests are outside the type gate by decision"\n')
    assert _problems(repo) == []


def test_a_biome_negation_and_a_tsconfig_exclude_are_listed(repo: Repo) -> None:
    repo.declare_module("ui")
    repo.write("ui/biome.json", '{ // comments are legal\n  "files": { "includes": ["src/**", "!tests/fixtures",], },\n}\n')
    repo.write("ui/tsconfig.json", '{"compilerOptions": {}, /* c */ "include": ["src"], "exclude": ["src/legacy"]}\n')
    repo.write("ui/src/a.ts", "export {}\n")
    repo.write("ui/tests/fixtures/f.ts", "export {}\n")
    repo.write("ui/src/legacy/old.ts", "export {}\n")
    repo.commit()
    text = "\n".join(_problems(repo))
    assert "ui/tests/fixtures" in text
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
    hidden_files.reaches(pattern, whole)  # an arbitrary pattern, valid glob or not, is answered, never an exception
    assert hidden_files.reaches(whole, whole)
    assert hidden_files.reaches(path[0], whole)  # the folder holding it
    assert hidden_files.reaches("*", path[0])


def test_in_backend_a_dot_dot_exclude_is_named_by_the_repo_folder_it_hides(repo: Repo) -> None:
    """shelf-nbmm.92: ruff in `backend/` reads `../frontend` as the repo's `frontend`; the audit names that, so one allow entry fits."""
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
    """D2c: biome's own config, knip's, a dotfile config and a lock file are not hidden code."""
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
        "ui/dev/*: biome includes does not reach it; write its reason in " + hidden_files.ALLOW_FILE + ", or remove the ignore"
    ]


def test_a_biome_negation_of_a_lock_file_is_not_listed(repo: Repo) -> None:
    _node_ui(repo, '{"files": {"includes": ["src/**", "!pnpm-lock.yaml"]}}', {"src/a.ts": "export {}\n", "pnpm-lock.yaml": "x: 1\n"})
    assert _problems(repo) == []


def test_an_exclusion_that_matches_no_file_is_not_listed(repo: Repo) -> None:
    """D2c: `node_modules` and a git-ignored `.dev` hide no tracked file."""
    repo.write(".gitignore", ".dev/\n")
    repo.write(".dev/cache.py", "")
    _python(repo, '[tool.ruff]\nextend-exclude = ["node_modules", ".dev", "nothing/*"]\n', {"src/x/__init__.py": ""})
    assert _problems(repo) == []


def test_an_allow_entry_for_an_exclusion_that_hides_nothing_is_reported(repo: Repo) -> None:
    repo.write(".gitignore", ".dev/\n")
    _python(repo, '[tool.ruff]\nextend-exclude = [".dev"]\n', {"src/x/__init__.py": ""})
    _allow(repo, '".dev" = "git-ignored dev data"\n')
    assert any(".dev" in line and "no longer hides anything" in line for line in _problems(repo))
