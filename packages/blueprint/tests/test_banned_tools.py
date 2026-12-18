"""The banned-tools rows: npm/yarn -> pnpm, pip/poetry/pipenv -> uv, mypy/ty -> pyrefly (owner decision 2026-11-28). The data is
`concerns/tools/banned_tools.toml`; these tests run it against fixtures, one scream per tool with what replaces it."""

from __future__ import annotations

from datetime import date
from typing import TYPE_CHECKING

import pytest
from blueprint.model import FixedBy, Verdict
from blueprint.runner import run

if TYPE_CHECKING:
    from blueprint.testing import Repo

PNPM, UV, PYREFLY, LOCKED = "tools.pnpm-only", "tools.uv-only", "tools.pyrefly-only", "tools.locked-tools"
PY = '[project]\nname = "app"\nversion = "0"\nrequires-python = ">=3.12"\n'


def _row(repo: Repo, row_id: str):
    rows = {r.id: r for r in run(repo.root, concern="tools", env=repo.env, today=date(2026, 12, 1)).rows}
    return rows.get(row_id)


def _node(repo: Repo, lock: str = "pnpm-lock.yaml", manager: str = "pnpm@10.0.0") -> None:
    repo.write("package.json", f'{{"name":"ui","packageManager":"{manager}"}}')
    if lock:
        repo.write(lock, "")


def _python(repo: Repo, extra: str = "") -> None:
    repo.write("pyproject.toml", PY + extra)
    repo.write("uv.lock", "version = 1\n")


def test_pnpm_passes(repo: Repo) -> None:
    _node(repo)
    repo.write("justfile", "check:\n    pnpm install --frozen-lockfile\n    pnpm exec vitest run\n")
    row = _row(repo, PNPM)
    assert row is not None
    assert row.verdict is Verdict.PASSING, row.evidence


@pytest.mark.parametrize(("lock", "name"), [("package-lock.json", "npm"), ("yarn.lock", "yarn")])
def test_a_foreign_node_lockfile_fails_with_the_replacement(repo: Repo, lock: str, name: str) -> None:
    _node(repo, lock=lock)
    row = _row(repo, PNPM)
    assert row is not None
    assert row.verdict is Verdict.FAILING
    assert f"you use {name}" in row.evidence
    assert lock in row.evidence
    assert "use pnpm" in row.evidence + row.remediation


def test_a_package_manager_that_is_not_pnpm_fails(repo: Repo) -> None:
    _node(repo, manager="npm@11.19.0")
    row = _row(repo, PNPM)
    assert row is not None
    assert row.verdict is Verdict.FAILING
    assert "npm@11.19.0" in row.evidence


def test_npm_in_a_recipe_fails_naming_the_line_but_a_comment_does_not(repo: Repo) -> None:
    _node(repo)
    repo.write("justfile", "# we left npm ci behind\ncheck:\n    npm ci\n    npx vitest\n")
    row = _row(repo, PNPM)
    assert row is not None
    assert row.verdict is Verdict.FAILING
    assert "justfile:3" in row.evidence
    assert "justfile:1" not in row.evidence


def test_a_line_that_only_echoes_a_hint_is_no_use(repo: Repo) -> None:
    _python(repo)
    repo.write("scripts/hint.sh", '#!/bin/sh\necho "pip install alfworld"\n')
    row = _row(repo, UV)
    assert row is not None
    assert row.verdict is Verdict.PASSING, row.evidence


@pytest.mark.parametrize(
    ("path", "text", "needle"),
    [
        ("poetry.lock", "", "poetry"),
        ("Pipfile", "", "pipenv"),
        ("Pipfile.lock", "{}", "pipenv"),
        ("requirements.txt", "requests\n", "pip"),
        ("requirements-dev.txt", "pytest\n", "pip"),
        ("Dockerfile", "FROM python\nRUN pip install -r requirements.txt\n", "pip"),
        ("justfile", "setup:\n    python -m pip install -e .\n", "pip"),
        ("scripts/boot.sh", "#!/bin/sh\npoetry install\n", "poetry"),
        ("justfile", "x:\n    pipenv run pytest\n", "pipenv"),
    ],
)
def test_pip_poetry_pipenv_evidence_fails_with_use_uv(repo: Repo, path: str, text: str, needle: str) -> None:
    _python(repo)
    repo.write(path, text)
    if path == "requirements.txt" or path.startswith("requirements-"):
        (repo.root / "uv.lock").unlink()
    row = _row(repo, UV)
    assert row is not None
    assert row.verdict is Verdict.FAILING, row.evidence
    assert f"you use {needle}" in row.evidence
    assert "use uv" in row.evidence + row.remediation


def test_a_requirements_file_beside_uv_lock_is_an_export_not_an_install_source(repo: Repo) -> None:
    _python(repo)
    repo.write("requirements.txt", "requests==2.0\n")
    row = _row(repo, UV)
    assert row is not None
    assert row.verdict is Verdict.PASSING, row.evidence


def test_uv_pip_is_uv(repo: Repo) -> None:
    _python(repo)
    repo.write("justfile", "x:\n    uv pip install -e .\n")
    row = _row(repo, UV)
    assert row is not None
    assert row.verdict is Verdict.PASSING, row.evidence


def test_tool_poetry_table_fails(repo: Repo) -> None:
    repo.write("pyproject.toml", PY + '\n[tool.poetry]\nname = "app"\n')
    row = _row(repo, UV)
    assert row is not None
    assert row.verdict is Verdict.FAILING
    assert "[tool.poetry]" in row.evidence


@pytest.mark.parametrize(
    ("files", "needle", "tool"),
    [
        ({"pyproject.toml": PY + "\n[tool.mypy]\nstrict = true\n"}, "[tool.mypy]", "mypy"),
        ({"pyproject.toml": PY, "mypy.ini": "[mypy]\n"}, "mypy.ini", "mypy"),
        ({"pyproject.toml": PY + "\n[tool.ty.rules]\nx = 1\n"}, "[tool.ty]", "ty"),
        ({"pyproject.toml": PY + '\n[dependency-groups]\ndev = ["mypy>=1", "pytest"]\n'}, "mypy", "mypy"),
        ({"pyproject.toml": PY + '\n[dependency-groups]\ndev = ["ty>=0.1", "pytest"]\n'}, "dependency ty", "ty"),
        ({"pyproject.toml": PY, "justfile": "x:\n    uv run mypy src\n"}, "justfile:2", "mypy"),
        ({"pyproject.toml": PY, "justfile": "x:\n    uvx ty check\n"}, "justfile:2", "ty"),
    ],
)
def test_mypy_and_ty_fail_with_use_pyrefly(repo: Repo, files: dict[str, str], needle: str, tool: str) -> None:
    for path, text in files.items():
        repo.write(path, text)
    row = _row(repo, PYREFLY)
    assert row is not None
    assert row.verdict is Verdict.FAILING, row.evidence
    assert f"you use {tool}" in row.evidence
    assert needle in row.evidence
    assert "use pyrefly" in row.evidence + row.remediation
    assert "ty is not" not in row.evidence  # pyrefly is the replacement for both


def test_a_dependency_named_like_ty_but_not_ty_passes(repo: Repo) -> None:
    repo.write("pyproject.toml", PY + '\n[dependency-groups]\ndev = ["typing-extensions", "pytest", "ty-client"]\n')
    row = _row(repo, PYREFLY)
    assert row is not None
    assert row.verdict is Verdict.PASSING, row.evidence


def test_a_waiver_is_the_only_way_out(repo: Repo) -> None:
    _node(repo, lock="package-lock.json")
    repo.write(
        ".config/blueprint.toml",
        '[[tool.blueprint.waivers]]\nid = "tools.pnpm-only"\nreason = "vendor build needs npm"\n'
        'since = "2026-11-28"\nuntil = "2026-12-20"\n',
    )
    row = _row(repo, PNPM)
    assert row is not None
    assert row.verdict is Verdict.PASSING
    assert "waived until 2026-12-20" in row.evidence


def test_the_rows_apply_only_to_their_stacks(repo: Repo) -> None:
    repo.write("README.md", "# nothing\n")
    assert _row(repo, PNPM) is None
    assert _row(repo, UV) is None
    assert _row(repo, PYREFLY) is None


def test_a_git_ignored_requirements_file_is_not_the_repos_and_does_not_fail_uv_only(repo: Repo) -> None:
    """2026-12-15: a git-ignored client workspace failed `tools.uv-only` in the main checkout only, and its waiver then read as unused."""
    _python(repo)
    repo.write(".gitignore", "client-workspace/\n")
    repo.write("client-workspace/requirements.txt", "requests\n")
    repo.git("add", "-A")
    row = _row(repo, UV)
    assert row is not None
    assert row.verdict is Verdict.PASSING
    repo.write("svc/requirements.txt", "requests\n")
    failing_row = _row(repo, UV)
    assert failing_row is not None
    assert failing_row.verdict is Verdict.FAILING


BASE_UI = "tools.base-ui"
_UI = '{"name":"ui","packageManager":"pnpm@10.0.0","dependencies":{%s}}'


def test_radix_primitives_get_a_promote_base_ui_warning_naming_the_package(repo: Repo) -> None:
    """Owner 2026-12-16 (ADR 0041): Base UI is the engine to promote; Radix under a component layer is the move-to-Base-UI case."""
    repo.write("package.json", _UI % '"@radix-ui/react-dialog":"1.0.0"')
    row = _row(repo, BASE_UI)
    assert row is not None
    assert row.verdict is Verdict.FAILING
    assert row.fixed_by is FixedBy.OWNER
    assert "dependency @radix-ui/react-dialog in package.json" in row.evidence
    assert "Base UI" in row.remediation


@pytest.mark.parametrize("deps", ['"@base-ui/react":"1.0.0"', '"@base-ui/react":"1.0.0","shadcn":"2.0.0"', '"react":"19.0.0"'])
def test_base_ui_with_or_without_shadcn_and_a_repo_without_radix_pass(repo: Repo, deps: str) -> None:
    """shadcn is styled code copied over an engine: on Base UI it is the goal, not a hit."""
    repo.write("package.json", _UI % deps)
    row = _row(repo, BASE_UI)
    assert row is not None
    assert row.verdict is Verdict.PASSING


@pytest.mark.parametrize(
    ("recipe", "tool", "remedy"),
    [
        ('uv tool run "ruff@$(just pin ruff)" check .', "uv tool run", "uv run --locked"),
        ("uvx ruff@0.9.1 format --check .", "uvx", "uv run --locked"),
        ("uv tool install ruff", "uv tool install", "uv run --locked"),
        ("pipx run codespell", "pipx", "uv run --locked"),
        ("npx biome check .", "npx", "pnpm exec"),
        ("pnpm dlx knip", "pnpm dlx", "pnpm exec"),
    ],
)
def test_a_gate_recipe_that_runs_a_tool_from_outside_the_lock_fails_naming_the_remedy(
    repo: Repo, recipe: str, tool: str, remedy: str
) -> None:
    """Owner 2026-12-18 (.17): a tool is a locked dev dependency; fetching it at gate time writes global state and needs a network."""
    _python(repo)
    repo.write("justfile", f"lint:\n    {recipe}\n")
    row = _row(repo, LOCKED)
    assert row is not None
    assert row.verdict is Verdict.FAILING
    assert f"you use {tool}" in row.evidence
    assert "justfile:2" in row.evidence
    assert remedy in row.remediation


def test_locked_tools_pass_and_a_comment_or_an_echo_runs_nothing(repo: Repo) -> None:
    _python(repo)
    repo.write("justfile", '# uvx was here\nlint:\n    uv run --locked ruff check .\n    echo "uvx ruff"\n')
    row = _row(repo, LOCKED)
    assert row is not None
    assert row.verdict is Verdict.PASSING, row.evidence


def test_the_locked_tools_row_is_waivable(repo: Repo) -> None:
    _python(repo)
    repo.write("justfile", "lint:\n    uvx ruff check .\n")
    repo.write(
        ".config/blueprint.toml",
        '[[tool.blueprint.waivers]]\nid = "tools.locked-tools"\nreason = "one-off migration"\nsince = "2026-12-01"\nuntil = "2026-12-20"\n',
    )
    row = _row(repo, LOCKED)
    assert row is not None
    assert row.verdict is Verdict.PASSING
