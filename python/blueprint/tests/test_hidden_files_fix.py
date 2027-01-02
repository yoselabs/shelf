from __future__ import annotations

import shutil
from datetime import date
from pathlib import Path
from typing import TYPE_CHECKING

import pytest
from blueprint.errors import BlueprintError
from blueprint.model import Verdict
from blueprint.runner import run
from blueprint.stacks.node.testing import node_workspace
from python.blueprint.tests.apply_plan_support import audit_checks, fake_the_cli_tools

from blueprint import adoption_moves, allow_cleanup, apply, hidden_files, hidden_files_fix, status

if TYPE_CHECKING:
    from blueprint.testing import Repo

_ROW = "stack.hidden-files"
_PYPROJECT = '[project]\nname = "x"\nversion = "0"\nrequires-python = ">=3.12"\n'


def test_undeclared_nested_part_gets_its_biome_widening(repo: Repo) -> None:
    node_workspace(repo)
    repo.write("frontend/e2e/biome.json", '{"files":{"includes":["src/**"]}}')
    repo.write("frontend/e2e/helpers/run.ts", "export {};\n")
    edits = hidden_files_fix.edits(repo.root)
    assert "frontend/e2e/biome.json" in edits
    assert '"helpers/**"' in edits["frontend/e2e/biome.json"]('{"files":{"includes":["src/**"]}}')


pytestmark = pytest.mark.usefixtures("_audit_the_hidden_files_row")


@pytest.fixture
def _audit_the_hidden_files_row(monkeypatch: pytest.MonkeyPatch) -> None:
    audit_checks(monkeypatch, _ROW)


def _ui(repo: Repo, biome: str) -> None:
    repo.declare_module("ui")
    repo.write("ui/biome.jsonc", biome)
    for path in ("src/a.ts", "dev/server.mjs", "tests/a_checks.mjs"):
        repo.write(f"ui/{path}", "export {}\n")
    repo.commit()


def _apply(repo: Repo, *, yes: bool) -> apply.Result:
    return apply.apply(repo.root, _ROW, yes=yes, env=repo.env)


def test_biome_includes_gain_the_code_folders_it_did_not_reach(repo: Repo) -> None:
    _ui(repo, '{\n  "files": {\n    "includes": ["src/**", "!src/gen"]\n  }\n}\n')
    shown = _apply(repo, yes=False)
    assert "dev/**" in shown.diff
    assert "tests/**" in shown.diff
    assert "dev/**" not in (repo.root / "ui/biome.jsonc").read_text(encoding="utf-8")
    assert _apply(repo, yes=True).applied is True
    text = (repo.root / "ui/biome.jsonc").read_text(encoding="utf-8")
    assert text.index('"dev/**"') < text.index('"!src/gen"')
    assert hidden_files.problems(repo.root, date(2026, 12, 20)) == []


@pytest.mark.parametrize("folder", ["ui", "ui/src"])
def test_apply_widens_biome_includes_to_authored_css(repo: Repo, folder: str) -> None:
    _ui(repo, '{"files": {"includes": ["src/**", "dev/**", "tests/**"]}}')
    config = f"{folder}/biome.jsonc"
    repo.write(config, '{"root": false, "files": {"includes": ["**/*.ts", "**/*.mjs"]}}')
    repo.write(f"{folder}/styles/theme.css", "a { color: red; color: blue; }\n")
    assert any("styles" in line for line in hidden_files.problems(repo.root, date(2026, 12, 20)))
    assert _apply(repo, yes=True).applied is True
    assert hidden_files.problems(repo.root, date(2026, 12, 20)) == []


def test_a_ruff_exclude_naming_a_node_folder_is_dropped_so_its_python_is_linted(repo: Repo) -> None:
    repo.write("backend/pyproject.toml", _PYPROJECT + '[tool.ruff]\nextend-exclude = ["../frontend", "gen", "node_modules"]\n')
    repo.write("backend/uv.lock", "version = 1\n")
    repo.write("backend/src/x/__init__.py", "")
    repo.write("backend/gen/x.py", "")
    repo.write("frontend/package.json", "{}\n")
    repo.write("frontend/build_stamp.py", "")
    repo.declare_module("frontend")
    repo.commit()
    assert _apply(repo, yes=True).applied is True
    text = (repo.root / "backend/pyproject.toml").read_text(encoding="utf-8")
    assert "frontend" not in text
    assert "node_modules" not in text
    assert '"gen"' in text


def test_dropping_the_only_entry_of_a_replacing_exclude_removes_the_key_so_ruffs_defaults_stay(repo: Repo) -> None:
    repo.write("backend/pyproject.toml", _PYPROJECT + '[tool.ruff]\nexclude = ["../frontend"]\nline-length = 100\n')
    repo.write("backend/uv.lock", "version = 1\n")
    repo.write("backend/src/x/__init__.py", "")
    repo.write("frontend/package.json", "{}\n")
    repo.write("frontend/build_stamp.py", "")
    repo.declare_module("frontend")
    repo.commit()
    assert _apply(repo, yes=True).applied is True
    text = (repo.root / "backend/pyproject.toml").read_text(encoding="utf-8")
    assert "exclude" not in text
    assert "line-length = 100" in text


def test_a_hidden_folder_the_fix_has_no_rule_for_is_left_alone(repo: Repo) -> None:
    repo.write("pyproject.toml", _PYPROJECT + '[tool.ruff]\nextend-exclude = ["gen"]\n')
    repo.write("uv.lock", "version = 1\n")
    repo.write("src/x/__init__.py", "")
    repo.write("gen/x.py", "")
    repo.commit()
    assert _apply(repo, yes=True).applied is False


def test_the_includes_array_is_written_compactly_for_biome_to_lay_out(repo: Repo) -> None:
    long = '["src/**", "!src/generated/api", "!src/generated/schemas", "!src/vendor/legacy"]'
    _ui(repo, f'{{\n  "files": {{\n    "includes": {long}\n  }}\n}}\n')
    assert _apply(repo, yes=True).applied is True
    text = (repo.root / "ui/biome.jsonc").read_text(encoding="utf-8")
    assert f'"includes": ["dev/**", "tests/**", {long[1:]}' in text


@pytest.mark.parametrize("newline", ["\n", "\r\n"])
def test_apply_deletes_stale_allow_entries_preserving_the_live_entries_and_comments(
    repo: Repo, monkeypatch: pytest.MonkeyPatch, newline: str
) -> None:
    fake_the_cli_tools(repo, monkeypatch)
    repo.write("pyproject.toml", _PYPROJECT + '[tool.ruff]\nexclude = ["live"]\n')
    repo.write("uv.lock", "version = 1\n")
    repo.write("live/x.py", "value = 1\n")
    repo.write(".config/mise.toml", "[tools]\n")
    prefix = "# café\n[allow]\n"
    dead = '"backend/**/.[!/.]*" = "old data"\n'
    suffix = '\n# keep this\n"live" = "still needed"\n'
    path = repo.write(hidden_files.ALLOW_FILE, "")
    before = (prefix + dead + suffix).replace("\n", newline).encode()
    path.write_bytes(before)
    row = next(r for r in run(repo.root, env=repo.env).rows if r.id == _ROW)
    assert row.verdict is Verdict.FAILING
    assert "no longer hides anything" in row.evidence
    assert "blueprint apply" in row.evidence
    planned = status.judged(repo.root, repo.env, audit=False, concern=None)
    found = status.build(repo.root, repo.env, planned.run, planned.fixable)
    assert planned.run.allow_deletions[0].ids == ("backend/**/.[!/.]*",)
    assert "backend/**/.[!/.]*" in status.text(found)
    assert path.read_bytes() == before
    assert status.apply(repo.root, repo.env, found.digest) in {0, 1}
    assert path.read_bytes() == (prefix + suffix).replace("\n", newline).encode()


@pytest.mark.parametrize("failure", ["ruff", "pyrefly", "biome", "typescript", "unreadable", "missing-module", "ls-files", "grep"])
def test_allow_cleanup_keeps_every_entry_when_the_hidden_file_scan_cannot_complete(
    repo: Repo, monkeypatch: pytest.MonkeyPatch, failure: str
) -> None:
    repo.write("pyproject.toml", _PYPROJECT + '[tool.ruff]\nexclude = ["live"]\n')
    repo.write("uv.lock", "version = 1\n")
    repo.write("live/x.py", "value = 1\n")
    repo.write("components.json", "{}\n")
    path = repo.write(hidden_files.ALLOW_FILE, '[allow]\n"live" = "needed"\n"gone" = "old"\n"components.json" = "config"\n')
    if failure in {"ruff", "pyrefly"}:
        repo.write(f"{failure}.toml", "[not valid\n")
    elif failure in {"biome", "typescript"}:
        repo.declare_module("ui")
        repo.write("ui/biome.json" if failure == "biome" else "ui/tsconfig.json", "{not valid\n")
    elif failure == "missing-module":
        repo.declare_module("missing")
    elif failure == "unreadable":
        repo.write("ruff.toml", 'exclude = ["live"]\n')
        read = Path.read_text

        def cannot_read_tool_config(at: Path, encoding: str | None = None, errors: str | None = None) -> str:
            if at.name == "ruff.toml":
                message = "tool config is unreadable"
                raise PermissionError(message)
            return read(at, encoding=encoding, errors=errors)

        monkeypatch.setattr(Path, "read_text", cannot_read_tool_config)
    else:
        real = shutil.which("git")
        repo.write_executable(str(repo.bin_dir / "git"), f'#!/bin/sh\nif [ "$1" = "{failure}" ]; then exit 128; fi\nexec \'{real}\' "$@"\n')
        monkeypatch.setenv("PATH", repo.env["PATH"])
    before = path.read_bytes()
    assert allow_cleanup.plan(repo.root) == ()
    assert path.read_bytes() == before


@pytest.mark.parametrize("untrusted", ["state-problem", "missing-module", "ls-files", "grep", "not-git"])
def test_untrusted_listings_keep_the_existing_hiders_without_allow_deletions(
    repo: Repo, monkeypatch: pytest.MonkeyPatch, untrusted: str
) -> None:
    repo.write("pyproject.toml", _PYPROJECT + '[tool.ruff]\nexclude = ["live"]\n')
    repo.write("live/x.py", "value = 1\n")
    repo.write("components.json", "{}\n")
    repo.write(hidden_files.ALLOW_FILE, '[allow]\n"live" = "needed"\n"gone" = "old"\n"components.json" = "config"\n')
    at = repo.root
    if untrusted == "state-problem":
        repo.declare_module(".", "python-uv")
    elif untrusted == "missing-module":
        repo.declare_module("missing")
    elif untrusted == "not-git":
        at = repo.root.parent / "plain"
        shutil.copytree(repo.root, at, ignore=shutil.ignore_patterns(".git"))
    else:
        real = shutil.which("git")
        repo.write_executable(
            str(repo.bin_dir / "git"), f'#!/bin/sh\nif [ "$1" = "{untrusted}" ]; then exit 128; fi\nexec \'{real}\' "$@"\n'
        )
        monkeypatch.setenv("PATH", repo.env["PATH"])
    hiders = hidden_files.found(at)
    if untrusted in {"state-problem", "missing-module", "grep"}:
        assert any(h.subject == "live" for h in hiders)
    else:
        assert hiders == []
    observed = hidden_files.scan(at)
    assert observed.error == ""
    assert observed.unused == frozenset()
    assert observed.redundant == frozenset()
    assert "blueprint apply" not in "; ".join(hidden_files.problems(at, date(2026, 12, 20)))
    path = at / hidden_files.ALLOW_FILE
    before = path.read_bytes()
    assert allow_cleanup.write(at, allow_cleanup.plan(at)) == frozenset()
    assert path.read_bytes() == before


def test_two_python_services_keep_the_existing_row_behavior_and_allow_entries(repo: Repo) -> None:
    repo.write(".config/blueprint.toml", '[profile]\nstacks = ["python-uv"]\n')
    for folder in ("one", "two"):
        repo.declare_module(folder, "python")
        repo.write(f"{folder}/pyproject.toml", _PYPROJECT + '[tool.ruff]\nexclude = ["gen"]\n')
        repo.write(f"{folder}/uv.lock", "version = 1\n")
        repo.write(f"{folder}/gen/x.py", "value = 1\n")
    row = next(r for r in run(repo.root, env=repo.env).rows if r.id == _ROW)
    assert row.verdict is Verdict.PASSING
    path = repo.write(hidden_files.ALLOW_FILE, '# keep\n[allow]\n"one/gen" = "generated data"\n')
    before = path.read_bytes()
    row = next(r for r in run(repo.root, env=repo.env).rows if r.id == _ROW)
    assert row.verdict is Verdict.FAILING
    assert "no longer hides anything; blueprint exception no <id> removes its entry" in row.evidence
    assert "blueprint apply" not in row.evidence
    assert allow_cleanup.write(repo.root, allow_cleanup.plan(repo.root)) == frozenset()
    assert path.read_bytes() == before


@pytest.mark.parametrize("changed", ["broken-scan", "live-entry"])
def test_writing_allow_cleanup_refuses_a_failed_scan_or_a_newly_live_entry(repo: Repo, changed: str) -> None:
    repo.write("pyproject.toml", _PYPROJECT)
    repo.write("uv.lock", "version = 1\n")
    path = repo.write(hidden_files.ALLOW_FILE, '[allow]\n"gone" = "old"\n')
    before = path.read_bytes()
    deletions = allow_cleanup.plan(repo.root)
    assert deletions
    if changed == "broken-scan":
        repo.write("ruff.toml", "[not valid\n")
    else:
        repo.write("gone/x.py", "value = 1\n")
        repo.write("ruff.toml", 'exclude = ["gone"]\n')
    with pytest.raises(BlueprintError):
        allow_cleanup.write(repo.root, deletions)
    assert path.read_bytes() == before


def test_allow_cleanup_accepts_entries_already_removed_by_floor_adoption(repo: Repo) -> None:
    repo.write("pyproject.toml", _PYPROJECT)
    repo.write("uv.lock", "version = 1\n")
    repo.write("frontend/package.json", "{}\n")
    repo.declare_module("frontend")
    path = repo.write(hidden_files.ALLOW_FILE, '[allow]\n"frontend/*" = "old exclusion"\n')
    deletions = allow_cleanup.plan(repo.root)
    assert deletions[0].ids == ("frontend/*",)
    assert adoption_moves.drop_dead_entries(repo.root) == [hidden_files.ALLOW_FILE]
    before = path.read_bytes()
    allow_cleanup.write(repo.root, deletions)
    assert path.read_bytes() == before
