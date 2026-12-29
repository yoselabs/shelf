from __future__ import annotations

import json
from typing import TYPE_CHECKING

import pytest
from blueprint.model import Verdict
from blueprint.readonly_allowlist import render_allow
from blueprint.runner import run

from blueprint import apply, tool_manifest

if TYPE_CHECKING:
    from blueprint.testing import Repo

_ROW = "agents.gate-allowlist"
_SETTINGS = ".claude/settings.json"
_CHECK = ("Bash(just check)", "Bash(uv run just check)")
_PYTHON = (*_CHECK, "Bash(just test *)", "Bash(uv run just test *)")


def _gate_verdict(repo: Repo, row: str = _ROW) -> Verdict:
    return {r.id: r.verdict for r in run(repo.root, concern="agents", env=repo.env).rows}[row]


@pytest.mark.parametrize(
    ("stacks", "expected"),
    [((), _CHECK), (("node",), _CHECK), (("python",), _PYTHON), (("python-uv",), _PYTHON), (("python-uv", "node"), _PYTHON)],
)
def test_gate_rules_are_exact_and_stack_scoped(stacks: tuple[str, ...], expected: tuple[str, ...]) -> None:
    assert tool_manifest.gate_allow(stacks) == expected
    assert not any(tool_manifest.widened(rule) for rule in expected)


@pytest.mark.long
@pytest.mark.parametrize(
    ("project", "folder"), [(None, "."), ("pyproject.toml", "."), ("uv.lock", "."), ("pyproject.toml", "python"), ("uv.lock", "python")]
)
def test_gate_apply_appends_only_missing_rules_and_keeps_settings(repo: Repo, project: str | None, folder: str) -> None:
    if folder != ".":
        repo.write(".config/blueprint.toml", f'[[module]]\npath = "{folder}"\nstack = "python"\n')
    if project is not None:
        repo.write(f"{folder}/pyproject.toml", '[project]\nname = "app"\nversion = "0"\n')
    if project == "uv.lock":
        repo.write(f"{folder}/uv.lock", "version = 1\n")
    existing = ["Bash(just check)", "Bash(just check:*)", "Bash(custom:*)"]
    hooks: dict[str, list[object]] = {}
    settings = {"permissions": {"allow": existing, "deny": ["Bash(rm:*)"]}, "env": {"A": "1"}, "hooks": hooks}
    repo.write(_SETTINGS, json.dumps(settings))
    assert _gate_verdict(repo) is Verdict.NOT_SET_UP
    done = apply.apply(repo.root, _ROW, yes=True, env=repo.env)
    assert done.applied
    expected = _PYTHON if project is not None else _CHECK
    if folder != ".":
        expected = tuple(rule.replace("uv run just", f"uv run --project {folder} just") for rule in expected)
    assert json.loads((repo.root / _SETTINGS).read_text()) == {
        **settings,
        "permissions": {"allow": [*existing, *expected[1:]], "deny": ["Bash(rm:*)"]},
    }
    assert _gate_verdict(repo) is Verdict.PASSING
    first = (repo.root / _SETTINGS).read_text()
    assert not apply.apply(repo.root, _ROW, yes=True, env=repo.env).applied
    assert (repo.root / _SETTINGS).read_text() == first


@pytest.mark.long
def test_gate_apply_creates_settings_when_additions_request_them(repo: Repo) -> None:
    repo.write(".config/blueprint.toml", '[settings]\nallow = ["Bash(custom:*)"]\n')
    assert _gate_verdict(repo) is Verdict.NOT_SET_UP
    assert apply.apply(repo.root, _ROW, yes=True, env=repo.env).applied
    assert json.loads((repo.root / _SETTINGS).read_text()) == {"permissions": {"allow": list(_CHECK)}}
    assert _gate_verdict(repo) is Verdict.PASSING


def test_gate_allowlist_is_not_applicable_without_settings_or_additions(repo: Repo) -> None:
    assert _gate_verdict(repo) is Verdict.NOT_APPLICABLE


@pytest.mark.parametrize("text", ["{bad json", "[]", '{"permissions": []}', '{"permissions": {"allow": {}}}'])
def test_gate_allowlist_refuses_invalid_settings_without_writing(repo: Repo, text: str) -> None:
    repo.write(_SETTINGS, text)
    assert _gate_verdict(repo) is Verdict.FAILING
    assert not apply.apply(repo.root, _ROW, yes=True, env=repo.env).applied
    assert (repo.root / _SETTINGS).read_text() == text


def test_read_only_row_accepts_gate_rules_and_leaves_hand_added_check_wildcards(repo: Repo) -> None:
    rules = [*render_allow((), ()), *_PYTHON, "Bash(just check:*)"]
    repo.write(_SETTINGS, json.dumps({"permissions": {"allow": rules}}))
    assert _gate_verdict(repo, "agents.read-only-allowlist") is Verdict.PASSING


@pytest.mark.long
@pytest.mark.parametrize("project", [None, "pyproject.toml", "uv.lock"])
def test_fresh_workspace_hook_settings_already_pass_both_allowlists(repo: Repo, project: str | None) -> None:
    repo.write(".config/mise.toml", "[tools]\n")
    if project is not None:
        repo.write("pyproject.toml", '[project]\nname = "app"\nversion = "0"\n')
    if project == "uv.lock":
        repo.write("uv.lock", "version = 1\n")
    assert apply.apply(repo.root, "agents.workspace-init-hook", yes=True, env=repo.env).applied
    rules = json.loads((repo.root / _SETTINGS).read_text())["permissions"]["allow"]
    assert rules == [*render_allow((), ()), *(_PYTHON if project is not None else _CHECK)]
    assert _gate_verdict(repo) is Verdict.PASSING
    assert _gate_verdict(repo, "agents.read-only-allowlist") is Verdict.PASSING
