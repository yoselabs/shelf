"""Rows own their fix: `apply` holds no table of row ids, it asks the registry (shelf-caap.3)."""

from __future__ import annotations

import pytest
from blueprint import apply, concerns
from blueprint.fix import Fix
from blueprint.model import REGISTRY, Check, Context, fix_of

concerns.load()

_FIXED_ROWS = (
    "dev.session-declared",
    "stack.hidden-files",
    "stack.removed-config-keys",
    "tools.prek-only",
    "gate.hooks-installed",
    "stack.node.coverage",
    "tools.biome-only",
    "agents.workspace-init-hook",
    "agents.read-only-allowlist",
    "gate.check-managed",
    "hooks.entry-is-the-recipe",
    "stack.shelf-renamed-imports",
)


def test_apply_holds_no_table_of_row_ids() -> None:
    tables = [name for name, value in vars(apply).items() if isinstance(value, dict) and any(k in _FIXED_ROWS for k in value)]
    assert tables == []
    assert not hasattr(apply, "_FIXES")


@pytest.mark.parametrize("row_id", _FIXED_ROWS)
def test_each_fixed_row_has_its_fix_in_the_registry(row_id: str) -> None:
    assert fix_of(row_id) is not None


def test_a_row_without_a_fix_has_none() -> None:
    assert fix_of("gate.runner") is None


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
