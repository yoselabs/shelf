"""`gate.just-comment-paths`: a backticked path in a justfile comment must exist (shelf-zc4m.10).

Comment drift, a consumer, 2026-12: a `ui-test` comment named `ui/vite.config.ts` while the thresholds lived in `ui/vitest.config.ts`.
Strict on purpose: only a backticked token with a `/` and a known extension or trailing `/` counts; a glob, a URL, a flag, a placeholder,
a command, a bare file name, a gitignored (generated) path and a bare word never do.
"""

from __future__ import annotations

import shutil
import subprocess
from typing import TYPE_CHECKING

import pytest
from blueprint import render
from blueprint.model import Context, Finding, Profile, Verdict
from blueprint.runner import judge_row

if TYPE_CHECKING:
    from blueprint.testing import Repo

ROW = "gate.just-comment-paths"
needs_just = pytest.mark.skipif(shutil.which("just") is None, reason="just is not installed")


def _finding(repo: Repo) -> Finding:
    """The row's own function over the repo: no audit of the other rows, which is what made these files slow."""
    return judge_row(ROW, Context(repo.root, Profile("library", (), (), (), None), env=repo.env)).finding


def _row(repo: Repo) -> tuple[Verdict, str]:
    row = _finding(repo)
    return row.verdict, f"{row.evidence} {row.remediation}"


def _commented(repo: Repo, comment: str) -> tuple[Verdict, str]:
    repo.write("justfile", f"# {comment}\ncheck:\n    true\n")
    return _row(repo)


def test_a_comment_naming_a_missing_file_fails_with_the_path_and_the_line(repo: Repo) -> None:
    repo.write("ui/vitest.config.ts", "export default {}\n")
    verdict, evidence = _commented(repo, "thresholds live in `ui/vite.config.ts`")
    assert verdict is Verdict.FAILING
    assert "ui/vite.config.ts" in evidence
    assert "justfile:1" in evidence


def test_an_existing_path_passes(repo: Repo) -> None:
    repo.write("ui/vitest.config.ts", "export default {}\n")
    assert _commented(repo, "thresholds live in `ui/vitest.config.ts`")[0] is Verdict.PASSING


def test_an_existing_folder_with_a_trailing_slash_passes_and_a_missing_one_fails(repo: Repo) -> None:
    repo.write("docs/x.md", "x\n")
    assert _commented(repo, "see `docs/`")[0] is Verdict.PASSING
    assert _commented(repo, "see `docz/`")[0] is Verdict.FAILING


@pytest.mark.parametrize(
    "comment",
    [
        "every `*.py` and `src/**/*.ts`",
        "see `https://example.com/a/b.html`",
        "run `uv run pytest`",
        "pass `--config`",
        "write `.config/blueprint/modules/<folder>.just`",
        "the log is `$TMPDIR/out.log`",
        "set `{{ dir }}/x.toml`",
        "from `~/.config/x.toml`",
        "at `/etc/hosts.conf`",
        "a word `pass/fail` or `lint`",
        "an example name `queue.py` or `missing.toml` has no folder",
        "an unquoted path ui/missing.ts is not read",
        "a double-backtick ``ui/missing.ts`` span is a snippet, not a path",
    ],
)
def test_a_glob_url_command_flag_placeholder_or_word_passes(repo: Repo, comment: str) -> None:
    assert _commented(repo, comment)[0] is Verdict.PASSING


def test_a_gitignored_path_is_generated_and_passes(repo: Repo) -> None:
    subprocess.run(["git", "init", "-q"], cwd=repo.root, check=True)
    repo.write(".gitignore", "coverage.xml\ndist/\n")
    assert _commented(repo, "writes `coverage.xml` and `dist/app.js`")[0] is Verdict.PASSING


def test_a_comment_inside_a_recipe_body_counts(repo: Repo) -> None:
    repo.write("justfile", "check:\n    # reads `ui/nope.toml`\n    true\n")
    verdict, evidence = _row(repo)
    assert verdict is Verdict.FAILING
    assert "ui/nope.toml" in evidence


def test_a_shebang_line_is_not_a_comment(repo: Repo) -> None:
    repo.write("justfile", "check:\n    #!/usr/bin/env bash\n    true\n")
    assert _row(repo)[0] is Verdict.PASSING


def test_an_imported_part_is_read(repo: Repo) -> None:
    repo.write("justfile", "import 'part.just'\n")
    repo.write("part.just", "# reads `ui/nope.toml`\ncheck:\n    true\n")
    assert _row(repo)[0] is Verdict.FAILING


@needs_just
def test_a_module_comment_resolves_from_the_repo_root_then_the_module_folder(repo: Repo) -> None:
    repo.write("justfile", "mod ui\ncheck:\n    true\n")
    repo.write("ui/mod.just", "# the app in `src/app.ts`, and `ui/package.json`\nlint:\n    true\n")
    repo.write("ui/src/app.ts", "x\n")
    repo.write("ui/package.json", "{}\n")
    assert _row(repo)[0] is Verdict.PASSING
    repo.write("ui/mod.just", "# the app in `src/gone.ts`\nlint:\n    true\n")
    verdict, evidence = _row(repo)
    assert verdict is Verdict.FAILING
    assert "ui/mod.just:1" in evidence


@needs_just
def test_a_part_a_module_imports_from_another_folder_keeps_the_module_folder(repo: Repo) -> None:
    repo.write("justfile", "mod ui\ncheck:\n    true\n")
    repo.write("ui/mod.just", "import '../.config/ui.just'\n")
    repo.write(".config/ui.just", "# in `src/app.ts`\nlint:\n    true\n")
    repo.write("ui/src/app.ts", "x\n")
    assert _row(repo)[0] is Verdict.PASSING


def test_a_comment_above_a_recipe_with_a_working_directory_names_paths_inside_it(repo: Repo) -> None:
    """a consumer's justfile (2026-12-04): `evals/` above a recipe that runs in `backend` is `backend/evals/`, a false finding before."""
    repo.write("backend/evals/README.md", "x\n")
    repo.write("backend/tests/conftest.py", "x\n")
    repo.write(
        "justfile",
        "# the evals (`evals/`), the fakes in `tests/conftest.py`\n[group('gate')]\n[working-directory('backend')]\ntest:\n"
        "    # and `tests/conftest.py` again\n    true\n",
    )
    assert _row(repo)[0] is Verdict.PASSING
    repo.write("justfile", "# the evals (`evals/`)\ncheck:\n    true\n")
    assert _row(repo)[0] is Verdict.FAILING


def test_a_repo_with_no_gate_is_not_judged(repo: Repo) -> None:
    assert _row(repo)[0] is not Verdict.FAILING


def test_the_rendered_parts_pass(repo: Repo) -> None:
    repo.write("justfile", "import '.config/blueprint/base.just'\n")
    render.write(repo.root)
    verdict, evidence = _row(repo)
    assert verdict is not Verdict.FAILING, evidence


@needs_just
def test_the_rendered_parts_of_a_backend_and_frontend_repo_pass(repo: Repo) -> None:
    repo.write("backend/pyproject.toml", '[project]\nname = "a"\nversion = "0"\nrequires-python = ">=3.12"\n')
    repo.write("backend/uv.lock", "version = 1\n")
    repo.write("frontend/package.json", '{"name": "web", "scripts": {"test": "vitest run"}, "devDependencies": {"vitest": "1"}}')
    repo.write("frontend/pnpm-lock.yaml", "")
    repo.write("frontend/tsconfig.json", "{}")
    repo.write("justfile", "import '.config/blueprint/base.just'\n")
    render.write(repo.root)
    verdict, evidence = _row(repo)
    assert verdict is not Verdict.FAILING, evidence
