from __future__ import annotations

from typing import TYPE_CHECKING

import pytest
from blueprint.fix import Fix
from blueprint.model import REGISTRY, Check, Context, fix_of

from blueprint import apply, concerns

if TYPE_CHECKING:
    from blueprint.testing import Repo

concerns.load()

_FIXED_ROWS = (
    "agents.worktrees",
    "backlog.lock-ignored",
    "gate.no-audit-leftovers",
    "gate.just-minimum-version",
    "gate.just-fmt",
    "agents.bd-metrics-off",
    "agents.session-hooks",
    "stack.python-uv.python-pin",
    "stack.python-uv.uv-version",
    "dev.session-declared",
    "stack.hidden-files",
    "stack.removed-config-keys",
    "tools.prek-only",
    "gate.hooks-installed",
    "stack.node.coverage",
    "tools.biome-only",
    "agents.workspace-init-hook",
    "agents.read-only-allowlist",
    "agents.gate-allowlist",
    "gate.check-managed",
    "hooks.entry-is-the-recipe",
    "stack.shelf-renamed-imports",
)


@pytest.mark.parametrize(
    ("row_id", "path", "before", "expected"),
    [
        ("agents.worktrees", ".gitignore", "# kept\n!.worktrees/", ".claude/worktrees/\n.worktrees/\n"),
        ("backlog.lock-ignored", ".gitignore", "# kept", ".beads.gate.lock*\n"),
        ("gate.just-minimum-version", "justfile", "# kept\ncheck:\n    true\n", "set minimum-version :="),
    ],
)
def test_apply_repairs_exact_local_edits_and_keeps_existing_text(repo: Repo, row_id: str, path: str, before: str, expected: str) -> None:
    repo.write(".beads/config.yaml", "")
    repo.write(path, before)
    shown = apply.apply(repo.root, row_id, yes=False, env=repo.env)
    assert shown.diff
    assert (repo.root / path).read_text() == before
    assert apply.apply(repo.root, row_id, yes=True, env=repo.env).applied
    after = (repo.root / path).read_text()
    assert before in after
    assert expected in after
    assert not apply.apply(repo.root, row_id, yes=True, env=repo.env).applied


def test_apply_deletes_only_tracked_audit_leftovers_without_staging(repo: Repo) -> None:
    repo.write("docs/blueprint/checkpoints.txt", "old baseline\n")
    repo.write("docs/blueprint/gate.md", "# Blueprint: gate\n")
    repo.write("docs/blueprint/notes.md", "# My notes\n")
    repo.commit()
    shown = apply.apply(repo.root, "gate.no-audit-leftovers", yes=False, env=repo.env)
    assert "old baseline" in shown.diff
    assert (repo.root / "docs/blueprint/checkpoints.txt").exists()
    assert apply.apply(repo.root, "gate.no-audit-leftovers", yes=True, env=repo.env).applied
    assert not (repo.root / "docs/blueprint/checkpoints.txt").exists()
    assert not (repo.root / "docs/blueprint/gate.md").exists()
    assert (repo.root / "docs/blueprint/notes.md").read_text() == "# My notes\n"
    assert repo.git("diff", "--cached", "--name-only") == ""
    assert not apply.apply(repo.root, "gate.no-audit-leftovers", yes=True, env=repo.env).applied


def test_apply_holds_no_table_of_row_ids() -> None:
    tables = [name for name, value in vars(apply).items() if isinstance(value, dict) and any(k in _FIXED_ROWS for k in value)]
    assert tables == []
    assert not hasattr(apply, "_FIXES")


@pytest.mark.parametrize("row_id", _FIXED_ROWS)
def test_each_fixed_row_has_its_fix_in_the_registry(row_id: str) -> None:
    assert fix_of(row_id) is not None


def test_a_row_without_a_fix_has_none() -> None:
    assert fix_of("gate.runner") is None


@pytest.mark.parametrize("row_id", ["agents.bd-metrics-off", "agents.session-hooks"])
def test_apply_fixes_backlog_agent_settings_only_after_approval(repo: Repo, row_id: str) -> None:
    repo.write(".beads/config.yaml", "")
    repo.write(".claude/settings.json", '{"env":{"OWN":"kept"},"permissions":{"allow":["Bash(ls)"]}}\n')
    before = (repo.root / ".claude/settings.json").read_text()
    shown = apply.apply(repo.root, row_id, yes=False, env=repo.env)
    assert shown.diff
    assert (repo.root / ".claude/settings.json").read_text() == before
    assert apply.apply(repo.root, row_id, yes=True, env=repo.env).applied
    assert '"kept"' in (repo.root / ".claude/settings.json").read_text()
    assert "Bash(ls)" in (repo.root / ".claude/settings.json").read_text()
    assert not apply.apply(repo.root, row_id, yes=True, env=repo.env).applied


@pytest.mark.parametrize("row_id", ["stack.python-uv.python-pin", "stack.python-uv.uv-version"])
@pytest.mark.parametrize("uv_table", ["", "\n[tool.uv] # retained table\n", "\n[tool.uv]"])
def test_apply_uses_existing_tool_pins_and_keeps_manifest_comments(repo: Repo, row_id: str, uv_table: str) -> None:
    repo.write("pyproject.toml", '[project]\nname="app"\nrequires-python=">=3.12"\n# retained\n' + uv_table)
    repo.write("uv.lock", "")
    repo.write("mise.toml", '[tools]\npython="3.12.9"\nuv="0.13.0"\n')
    shown = apply.apply(repo.root, row_id, yes=False, env=repo.env)
    assert shown.diff
    assert not (repo.root / ".python-version").exists()
    assert apply.apply(repo.root, row_id, yes=True, env=repo.env).applied
    assert "# retained" in (repo.root / "pyproject.toml").read_text()
    assert not apply.apply(repo.root, row_id, yes=True, env=repo.env).applied


@pytest.mark.parametrize("pins", ["", '[tools]\npython="3.11.9"\nuv=">=0.13"\n'])
@pytest.mark.parametrize("row_id", ["stack.python-uv.python-pin", "stack.python-uv.uv-version"])
def test_apply_does_not_choose_unpinned_or_incompatible_tool_versions(repo: Repo, pins: str, row_id: str) -> None:
    manifest = '[project]\nname="app"\nrequires-python=">=3.12"\n'
    repo.write("pyproject.toml", manifest)
    repo.write("uv.lock", "")
    repo.write("mise.toml", pins)
    assert not apply.apply(repo.root, row_id, yes=True, env=repo.env).applied
    assert (repo.root / "pyproject.toml").read_text() == manifest
    assert not (repo.root / ".python-version").exists()


def test_a_row_fix_runs_through_the_registry(monkeypatch: pytest.MonkeyPatch) -> None:
    seen: list[Context] = []

    def fix(ctx: Context) -> Fix | None:
        seen.append(ctx)
        return Fix(creates={"made.txt": "x"})

    row = next(c for c in REGISTRY if c.id == "gate.runner")
    patched = Check(id=row.id, concern=row.concern, statement=row.statement, run=row.run, fix=fix)
    monkeypatch.setattr("blueprint.model_registry.REGISTRY", [patched])
    found = fix_of("gate.runner")
    assert found is fix
