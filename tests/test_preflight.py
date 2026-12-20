"""`just preflight`: the quick steps and whole-repo rule scans an agent runs before it reports a branch (shelf-81y4.1).

The rules that cost five gate rounds on 2026-12-20 lived in the long `test` step and failed last. They are checks of the arch-scans
step now, and `preflight` runs that step and the other quick ones through the same `gate-runner steps`: no copy of any check.
"""

import re
from pathlib import Path

import pytest

from tools.scan_rules import scan_rules

_ROOT = Path(__file__).resolve().parents[1]
_BASE = _ROOT / ".config" / "blueprint" / "base.just"
_HELPER = "def _helper(items):\n    return [item for item in items]\n"


def _step_names(line: str) -> list[str]:
    return re.findall(r'"([\w:-]+)"', line)


def _recipe_line(prefix: str) -> str:
    return next(line for line in _BASE.read_text().splitlines() if line.lstrip().startswith(prefix) and '"' in line)


def test_preflight_runs_steps_the_gate_runs() -> None:
    quick = _step_names(_recipe_line("uv run python -m gate_runner steps --gate-slots 0"))
    gate = _step_names(_recipe_line("check:"))
    assert "arch-scans" in quick
    assert set(quick) <= set(gate) - {"test"}, "a quick step the gate does not run is a check with two homes"


def test_the_gate_runs_the_scans_beside_the_test_step_not_inside_it() -> None:
    gate = _step_names(_recipe_line("check:"))
    assert {"arch-scans", "size", "test"} <= set(gate)


def test_a_seeded_private_name_collision_fails_the_scan_step_both_ways(tmp_path: Path, capsys: pytest.CaptureFixture[str]) -> None:
    # `just preflight` and the gate's arch-scans step run this same entry point.
    (tmp_path / "tests").mkdir()
    (tmp_path / "tests" / "test_arch_rules.py").write_text("")
    package = tmp_path / "packages" / "pa"
    (package / "src" / "pa").mkdir(parents=True)
    (package / "pyproject.toml").write_text('[project]\nname = "pa"\ndependencies = []\n')
    (tmp_path / "pyproject.toml").write_text(
        '[tool.importlinter]\nroot_packages = ["pa"]\n[[tool.importlinter.contracts]]\n'
        'name = "independent"\ntype = "independence"\nmodules = ["pa"]\nignore_imports = []\n'
    )
    for name in ("one.py", "two.py"):
        (package / "src" / "pa" / name).write_text(_HELPER)
    problems = scan_rules.SCANS["arch-rules"](tmp_path)
    assert len(problems) == 1
    assert "private helper names reused across files" in problems[0]
    assert scan_rules.main([str(tmp_path)]) == 1
    assert "scan arch-rules failed" in capsys.readouterr().out
