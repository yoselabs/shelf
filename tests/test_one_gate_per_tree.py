from __future__ import annotations

from pathlib import Path

import pytest
from blueprint.concerns.git_hooks.hooks import hooks_in
from gate_runner_python.graph import package_path

_ROOT = Path(__file__).resolve().parents[1]
_CONFIGS = {
    "the shelf's own hook config": _ROOT / ".config" / "pre-commit-config.yaml",
    "the recipe blueprint writes": package_path(_ROOT, "blueprint") / "src" / "blueprint" / "recipes" / "pre-commit-config.yaml",
}


def _runs_the_gate(entry: str) -> bool:
    return "just check" in entry or "gate_runner pre-push" in entry or "make check" in entry


@pytest.mark.parametrize("path", _CONFIGS.values(), ids=_CONFIGS.keys())
def test_only_the_pre_push_hook_runs_the_whole_gate(path: Path) -> None:
    gates = [h for h in hooks_in(path.read_text(encoding="utf-8")) if _runs_the_gate(h.entry)]
    assert [(h.id, sorted(h.stages)) for h in gates] == [("gate", ["pre-push"])]
