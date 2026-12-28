from __future__ import annotations

import subprocess
import sys
import types
from typing import TYPE_CHECKING

import pytest

from test_reach import Reach, run, union
from test_reach.impact import classify, render

if TYPE_CHECKING:
    from pathlib import Path


def write(root: Path, files: dict[str, str]) -> None:
    for rel, text in files.items():
        (root / rel).parent.mkdir(parents=True, exist_ok=True)
        (root / rel).write_text(text)


def test_reach_names_executed_functions_not_imports_or_tests(tmp_path: Path) -> None:
    write(
        tmp_path,
        {
            "src/reach_probe_namespace/fee.py": "def late_fee(days):\n    return days * 2\n\n\ndef unused():\n    return 0\n",
            "tests/test_fee.py": "from reach_probe_namespace.fee import late_fee\n\n\ndef test_late_fee():\n    assert late_fee(3) == 6\n",
        },
    )
    ran = run(tmp_path, ["tests/test_fee.py::test_late_fee", "tests/test_none.py::test_missing"])
    fee = "src/reach_probe_namespace/fee.py"
    assert ran["tests/test_fee.py::test_late_fee"] == Reach(frozenset({fee}), frozenset({(fee, "late_fee")}), True)
    assert not ran["tests/test_none.py::test_missing"].passed
    assert "reach_probe_namespace" not in sys.modules


@pytest.mark.slow(budget=150, reason="a real pytest session with tmp_path under coverage: 26 s alone, 71 s beside other gates")
def test_a_test_may_use_pytest_fixtures(tmp_path: Path) -> None:
    write(
        tmp_path,
        {
            "src/notes.py": "def write(folder):\n    (folder / 'n.txt').write_text('x')\n",
            "tests/test_notes.py": "import notes\n\n\ndef test_write(tmp_path):\n    notes.write(tmp_path)\n",
        },
    )
    ran = run(tmp_path, ["tests/test_notes.py::test_write"])
    assert ran["tests/test_notes.py::test_write"] == Reach(frozenset({"src/notes.py"}), frozenset({("src/notes.py", "write")}), True)


def test_each_test_is_measured_alone_and_a_failure_is_reported(tmp_path: Path) -> None:
    write(
        tmp_path,
        {
            "lib/m.py": "class K:\n    def a(self):\n        return 1\n\n    def b(self):\n        return 2\n",
            "tests/test_m.py": (
                "from m import K\n\n\ndef test_a():\n    assert K().a() == 1\n\n\ndef test_b():\n    assert K().b() == 3\n"
            ),
        },
    )
    ran = run(tmp_path, ["tests/test_m.py::test_a", "tests/test_m.py::test_b"], import_roots=("lib",))
    assert ran["tests/test_m.py::test_a"] == Reach(frozenset({"lib/m.py"}), frozenset({("lib/m.py", "K.a")}), True)
    assert ran["tests/test_m.py::test_b"] == Reach(frozenset({"lib/m.py"}), frozenset({("lib/m.py", "K.b")}), False)


def test_union_passes_only_when_every_test_passed() -> None:
    one = Reach(frozenset({"a.py"}), frozenset({("a.py", "f")}), True)
    two = Reach(frozenset({"b.py"}), frozenset({("b.py", "g")}), False)
    assert union([one, one]).passed
    assert union([one, two]) == Reach(frozenset({"a.py", "b.py"}), frozenset({("a.py", "f"), ("b.py", "g")}), False)
    assert not union([]).passed


def test_a_loaded_module_with_an_unlistable_path_is_left_alone(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    odd = types.ModuleType("reach_probe_odd_path")
    monkeypatch.setattr(odd, "__path__", object(), raising=False)
    monkeypatch.setitem(sys.modules, odd.__name__, odd)
    write(tmp_path, {"tests/test_one.py": "def test_one():\n    assert True\n"})
    assert run(tmp_path, ["tests/test_one.py::test_one"])["tests/test_one.py::test_one"].passed
    assert sys.modules[odd.__name__] is odd


def test_executed_module_level_code_counts_as_a_file_without_a_function(tmp_path: Path) -> None:
    write(
        tmp_path,
        {
            "src/reach_module_probe.py": "VALUE = 1\n",
            "tests/test_module.py": "def test_import():\n    import reach_module_probe\n    assert reach_module_probe.VALUE == 1\n",
        },
    )
    measured = run(tmp_path, ["tests/test_module.py::test_import"])
    assert measured["tests/test_module.py::test_import"] == Reach(frozenset({"src/reach_module_probe.py"}), frozenset(), passed=True)


def reached(*functions: tuple[str, str], passed: bool = True) -> Reach:
    return Reach(frozenset(file for file, _ in functions), frozenset(functions), passed)


@pytest.mark.parametrize("target", ["src/real_checkout.py", "src/real_checkout.py::Checkout.run"])
def test_impact_groups_feature_siblings_and_removes_only_shared_core(target: str) -> None:
    core = ("src/core.py", "shared")
    checkout = ("src/real_checkout.py", "Checkout.run")
    fake = ("src/fake_checkout.py", "Checkout.run")
    result = ("src/checkout_results.py", "Result.ok")
    other = ("src/other.py", "run")
    reaches = {
        "tests/test_checkout.py::test_only": reached(checkout, fake, result, core),
        "tests/test_checkout.py::TestCheckout::test_mixed[one]": reached(checkout, other, core),
        "tests/test_fake.py::test_fake": reached(fake, core),
        "tests/test_static.py::test_static": reached(),
        **{f"tests/test_core.py::test_core[{i}]": reached(core) for i in range(9)},
    }
    report = classify(reaches, {file for item in reaches.values() for file in item.files} | {"src/unused.py"}, target)
    expected = ("tests/test_checkout.py::test_only",)
    if "::" not in target:
        expected += ("tests/test_fake.py::test_fake",)
    assert report.goes == expected
    assert report.changes == ("tests/test_checkout.py::TestCheckout::test_mixed[one]",)
    assert report.unexecuted == ("src/unused.py",)
    assert report.empty == ("tests/test_static.py::test_static",)
    assert report.failed == ()
    assert "tests/test_checkout.py:\n  goes: test_only\n  changes: TestCheckout::test_mixed[one]" in render(report)


@pytest.mark.parametrize(("count", "expected"), [(1, "changes"), (2, "goes")])
def test_core_threshold_is_strictly_more_than_a_quarter(count: int, expected: str) -> None:
    target = ("src/target.py", "run")
    helper = ("src/helper.py", "run")
    reaches = {"tests/test_a.py::test_target": reached(target, helper)}
    reaches.update({f"tests/test_a.py::test_other[{i}]": reached(helper) if i < count - 1 else reached() for i in range(3)})
    report = classify(reaches, {target[0], helper[0]}, target[0])
    assert getattr(report, expected) == ("tests/test_a.py::test_target",)


def test_function_target_stays_visible_when_core_and_sibling_functions_are_not_core() -> None:
    target = ("src/target.py", "run")
    helper = ("src/helpers.py", "shared")
    special = ("src/helpers.py", "special")
    reaches = {"tests/test_a.py::test_mixed": reached(target, helper, special)}
    reaches.update({f"tests/test_a.py::test_core[{i}]": reached(target, helper) for i in range(7)})
    report = classify(reaches, {target[0], helper[0]}, "src/target.py::run")
    assert report.changes == ("tests/test_a.py::test_mixed",)
    assert len(report.goes) == 7


def test_module_only_execution_and_failures_are_visible_without_cross_package_features() -> None:
    node = "tests/test_a.py::test_import"
    failed = "tests/test_a.py::test_failed"
    reaches = {
        node: Reach(frozenset({"src/target.py", "src/other/real_target.py"}), frozenset(), passed=True),
        failed: reached(passed=False),
        **{f"tests/test_b.py::test_other[{i}]": reached(("src/unrelated.py", "run")) for i in range(6)},
    }
    sources = {"src/target.py", "src/other/real_target.py", "src/unused.py", "src/unrelated.py"}
    report = classify(reaches, sources, "src/target.py")
    assert report.goes == ()
    assert report.changes == (node,)
    assert report.empty == (failed,)
    assert report.failed == (failed,)
    assert "no in-process reach: test_failed" in render(report)
    assert "failed or not run: test_failed" in render(report)
    assert "unexecuted source:\n  src/unused.py" in render(report)


def cli(*args: str) -> subprocess.CompletedProcess[str]:
    return subprocess.run([sys.executable, "-I", "-m", "test_reach", *args], capture_output=True, text=True, check=False, timeout=60)


def test_cli_measures_the_whole_package_and_groups_the_answer(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("PYTEST_DISABLE_PLUGIN_AUTOLOAD", "1")
    monkeypatch.delenv("PYTEST_ADDOPTS", raising=False)
    monkeypatch.delenv("PYTEST_PLUGINS", raising=False)
    write(
        tmp_path,
        {
            "src/real_checkout.py": "def run():\n    return 1\n",
            "src/fake_checkout.py": "def run():\n    return 1\n",
            "src/other.py": "def run():\n    return 2\n",
            "src/unused.py": "VALUE = 1\n",
            "tests/test_checkout.py": (
                "from real_checkout import run\nfrom fake_checkout import run as fake\nfrom other import run as other\n\n"
                "def test_only():\n    assert run() == fake()\n\n"
                "def test_mixed():\n    assert run() + other() == 3\n\n"
                "def test_static():\n    assert True\n\n" + "\n".join(f"def test_nothing_{i}():\n    assert True\n" for i in range(9))
            ),
        },
    )
    report = cli("impact", str(tmp_path), "src/real_checkout.py")
    assert report.returncode == 0, report.stderr
    assert "tests/test_checkout.py:\n  goes: test_only\n  changes: test_mixed" in report.stdout
    assert "no in-process reach:" in report.stdout
    assert "test_static" in report.stdout
    assert "unexecuted source:\n  src/unused.py" in report.stdout
    function = cli("impact", str(tmp_path), "src/real_checkout.py::run")
    assert function.returncode == 0, function.stderr
    assert "goes: test_only" in function.stdout
    assert not (tmp_path / ".reach").exists()


@pytest.mark.parametrize("target", ["src/missing.py", "src/target.py::missing", "../outside.py"])
def test_cli_refuses_invalid_targets_before_running_tests(tmp_path: Path, target: str) -> None:
    write(tmp_path, {"src/target.py": "def run():\n    return 1\n"})
    result = cli("impact", str(tmp_path), target)
    assert result.returncode == 2
    assert "target" in result.stderr


def test_cli_reports_collection_failure_instead_of_an_incomplete_answer(tmp_path: Path) -> None:
    write(tmp_path, {"src/target.py": "def run():\n    return 1\n", "tests/test_bad.py": "raise RuntimeError('collection broke')\n"})
    result = cli("impact", str(tmp_path), "src/target.py")
    assert result.returncode == 2
    assert "collection broke" in result.stderr


@pytest.mark.parametrize(
    ("test_body", "exit_code", "message"),
    [
        ("def test_failed():\n    assert False\n", 1, "failed or not run: test_failed"),
        ("", 2, "test collection failed"),
    ],
)
def test_cli_distinguishes_failed_tests_and_an_empty_suite(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, test_body: str, exit_code: int, message: str
) -> None:
    monkeypatch.setenv("PYTEST_DISABLE_PLUGIN_AUTOLOAD", "1")
    monkeypatch.delenv("PYTEST_ADDOPTS", raising=False)
    monkeypatch.delenv("PYTEST_PLUGINS", raising=False)
    write(tmp_path, {"src/target.py": "def run():\n    return 1\n", "tests/test_target.py": test_body})
    result = cli("impact", str(tmp_path), "src/target.py")
    assert result.returncode == exit_code
    assert message in result.stdout + result.stderr


def test_cli_impact_help_and_unknown_flags() -> None:
    assert "target" in cli("impact", "--help").stdout
    assert cli("impact", ".", "src/target.py", "--unknown").returncode == 2
