import re
from pathlib import Path
from unittest.mock import MagicMock

import pytest
from gate_runner import Resources, inputs, workers
from gate_runner.pool_claims import reserve
from gate_runner_python import Rules

from tools.scan_rules import scan_rules

_ROOT = Path(__file__).resolve().parents[2]
_BASE = _ROOT / ".config" / "blueprint" / "base.just"
_HELPER = "def _helper(items):\n    return [item for item in items]\n"


def _step_names(line: str) -> list[str]:
    return re.findall(r'"([\w:-]+)"', line)


def _recipe_line(prefix: str) -> str:
    return next(line for line in _BASE.read_text().splitlines() if line.lstrip().startswith(prefix) and '"' in line)


def test_preflight_runs_steps_the_gate_runs() -> None:
    quick = _step_names(_recipe_line("uv run --project python python -m gate_runner steps --gate-slots 0"))
    gate = _step_names(_recipe_line("check:"))
    assert "arch-scans" in quick
    assert set(quick) <= set(gate) - {"test"}, "a quick step the gate does not run is a check with two homes"


def test_the_gate_runs_the_scans_beside_the_test_step_not_inside_it() -> None:
    gate = _step_names(_recipe_line("check:"))
    assert {"arch-scans", "size", "test"} <= set(gate)


@pytest.mark.parametrize("folder", ["tests", "blueprint/tests", "gate-runner-python/tests/nested"])
@pytest.mark.parametrize("name", ["conftest.py", "__init__.py"])
def test_test_package_names_invalidate_arch_scans(folder: str, name: str) -> None:
    path = f"python/{folder}/{name}"
    before = inputs.step_keys(_ROOT, ["arch-scans"], {})
    after = inputs.step_keys(_ROOT, ["arch-scans"], {path: "added"})
    assert before["arch-scans"] != after["arch-scans"]
    patterns = Rules.load(_ROOT / "python").repo_reads["test_arch_test_module_names.py"]
    assert {"!*/src/*", "!*/tests/*", "!tests/*"} <= set(patterns)


def test_a_seeded_private_name_collision_fails_the_scan_step_both_ways(tmp_path: Path, capsys: pytest.CaptureFixture[str]) -> None:
    (tmp_path / "tests").mkdir()
    (tmp_path / "tests" / "test_arch_rules.py").write_text("")
    package = tmp_path / "packages" / "pa"
    (package / "src" / "pa").mkdir(parents=True)
    (package / "pyproject.toml").write_text('[project]\nname = "pa"\ndependencies = []\n')
    (tmp_path / "pyproject.toml").write_text(
        '[tool.uv.workspace]\nmembers = ["packages/*"]\n[tool.importlinter]\nroot_packages = ["pa"]\ncontracts = []\n'
    )
    for name in ("one.py", "two.py"):
        (package / "src" / "pa" / name).write_text(_HELPER)
    problems = scan_rules.SCANS["arch-rules"](tmp_path)
    assert len(problems) == 1
    assert "private helper names reused across files" in problems[0]
    assert scan_rules.main([str(tmp_path)]) == 1
    assert "scan arch-rules failed" in capsys.readouterr().out


@pytest.mark.parametrize(("busy", "expected"), [(0.0, 2), (3.0, 1), (4.0, 1)])
def test_scans_share_test_pool_claims_and_preserve_all_findings_in_order(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, busy: float, expected: int
) -> None:
    env = {"GATE_LEASE_ROOT": str(tmp_path / "leases")}
    monkeypatch.setattr(scan_rules.os, "environ", env)
    monkeypatch.setattr("gate_runner.pool_claims.detect", lambda: Resources(4, 16))
    monkeypatch.setattr("gate_runner.pool_claims.measure", MagicMock(return_value=busy))
    monkeypatch.setattr("gate_runner.pool_claims.affinity", lambda: frozenset(range(4)))
    monkeypatch.setattr("gate_runner.pool_claims.cpu_share", MagicMock(return_value=None))
    monkeypatch.setattr(scan_rules, "SCANS", {"arch-rules": MagicMock(return_value=[]), "other": MagicMock(return_value=["other finding"])})
    monkeypatch.setattr(scan_rules.arch_tests, "modules", MagicMock(return_value=["first", "second", "third"]))

    def problems(root: Path, unit: str) -> list[str]:
        return [unit, unit]

    monkeypatch.setattr(scan_rules.arch_tests, "module_problems", problems)
    executor = MagicMock()
    executor.return_value.__enter__.return_value.map.side_effect = map
    monkeypatch.setattr(scan_rules, "ProcessPoolExecutor", executor)
    with reserve(Resources(4, 16), env, lambda r: workers(5000, r, cap=2), lambda line: None):
        found = scan_rules.run(tmp_path)
        assert list(found) == ["arch-rules", "other"]
        assert found == {
            "arch-rules": ["first", "first", "second", "second", "third", "third"],
            "other": ["other finding"],
        }
        executor.assert_called_once_with(max_workers=expected)
        assert len(list((tmp_path / "leases" / "pool-claims").glob("*.json"))) == 1
    assert not list((tmp_path / "leases" / "pool-claims").glob("*.json"))


def test_scan_executor_failure_releases_its_claim(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(scan_rules.os, "environ", {"GATE_LEASE_ROOT": str(tmp_path / "leases")})
    monkeypatch.setattr("gate_runner.pool_claims.detect", lambda: Resources(4, 16))
    monkeypatch.setattr("gate_runner.pool_claims.measure", MagicMock(return_value=0.0))
    monkeypatch.setattr("gate_runner.pool_claims.affinity", lambda: frozenset(range(4)))
    monkeypatch.setattr("gate_runner.pool_claims.cpu_share", MagicMock(return_value=None))
    executor = MagicMock(side_effect=RuntimeError("launch failed"))
    monkeypatch.setattr(scan_rules, "ProcessPoolExecutor", executor)
    monkeypatch.setattr(scan_rules.arch_tests, "modules", MagicMock(return_value=[]))
    with pytest.raises(RuntimeError, match="launch failed"):
        scan_rules.run(tmp_path)
    assert not list((tmp_path / "leases" / "pool-claims").glob("*.json"))
