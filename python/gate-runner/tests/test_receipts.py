from __future__ import annotations

import datetime as dt
import io
import json
import subprocess
import sys
from typing import TYPE_CHECKING, Literal

import pytest
from gate_runner import Receipts, cli, key
from gate_runner.receipts import execution_key
from gate_runner.runner import RunResult
from gate_runner.suite_results import SuiteResults, pytest_unfiltered

if TYPE_CHECKING:
    from pathlib import Path


@pytest.fixture
def receipts(tmp_path: Path) -> Receipts:
    return Receipts(tmp_path / "state" / "receipts.json", keep=3)


def test_a_recorded_result_is_remembered_under_its_name_and_key(receipts: Receipts) -> None:
    receipts.record("tests", "k1")
    assert receipts.has("tests", "k1")
    assert not receipts.has("tests", "k2")
    assert not receipts.has("types", "k1")


def test_a_later_failure_invalidates_its_pass_and_a_recovery_returns_the_ids(receipts: Receipts) -> None:
    receipts.record("tests", "other")
    receipts.record("tests", "same")
    receipts.record_failure("tests", "same", ["test_x.py::test_bad"])
    assert not receipts.has("tests", "same")
    assert receipts.has("tests", "other")
    assert receipts.record("tests", "same") == ("test_x.py::test_bad",)


def test_nothing_is_remembered_before_anything_is_recorded(receipts: Receipts) -> None:
    assert not receipts.has("tests", "k1")


def test_an_unjudged_success_awards_no_suite_receipts(receipts: Receipts, tmp_path: Path) -> None:
    passed = tmp_path / "passed"
    passed.write_text("tests\n")
    passed.with_suffix(".unjudged").write_text("not judged: machine overloaded\n")
    results = SuiteResults.read(passed, RunResult(0, None))
    assert results.not_judged
    results.record(receipts, [("tests", "key")], RunResult(0, None), lambda _line: None)
    assert not receipts.has("tests", "key")


def test_an_unjudged_incomplete_run_records_neither_a_pass_nor_selective_failures(receipts: Receipts, tmp_path: Path) -> None:
    passed = tmp_path / "passed"
    passed.write_text("tests\n", encoding="utf-8")
    passed.with_suffix(".unjudged").write_text("test_cut_off: not judged, machine overloaded, run again\n", encoding="utf-8")
    passed.with_suffix(".failures.json").write_text('{"tests": ["test_cut_off"]}', encoding="utf-8")
    outcome = RunResult(1, None)
    receipts.record("tests", "key")
    results = SuiteResults.read(passed, outcome)
    results.record(receipts, [("tests", "key")], outcome, lambda _line: None)
    assert not outcome.ok
    assert not receipts.has("tests", "key")
    assert receipts.record("tests", "key") == ()


def test_discarding_a_key_preserves_other_inputs_and_failure_history(receipts: Receipts) -> None:
    receipts.record("tests", "other")
    receipts.record_failure("tests", "current", ["test_bad"])
    receipts.record("tests", "current")
    receipts.record("types", "current")
    receipts.discard("current")
    assert receipts.has("tests", "other")
    assert not receipts.has("tests", "current")
    assert not receipts.has("types", "current")
    assert receipts.record("tests", "current") == ("test_bad",)


def test_the_oldest_keys_of_a_name_are_forgotten_past_the_keep_limit(receipts: Receipts) -> None:
    for number in range(5):
        receipts.record("tests", f"k{number}")
    assert [receipts.has("tests", f"k{number}") for number in range(5)] == [False, False, True, True, True]


def test_recording_a_key_again_makes_it_the_newest(receipts: Receipts) -> None:
    for name in ("a", "b", "c"):
        receipts.record("tests", name)
    receipts.record("tests", "a")
    receipts.record("tests", "d")
    assert [receipts.has("tests", name) for name in ("a", "b", "c", "d")] == [True, False, True, True]


def test_another_handle_on_the_same_file_sees_a_record(receipts: Receipts, tmp_path: Path) -> None:
    receipts.record("tests", "k1")
    assert Receipts(tmp_path / "state" / "receipts.json").has("tests", "k1")


def test_reused_passes_name_the_run_that_proved_them(tmp_path: Path) -> None:
    path = tmp_path / "receipts.json"
    Receipts(path, run="run-one").record("tests", "key")
    later = Receipts(path, run="run-two")
    later.record("other", "key")
    assert later.source("tests", "key") == "run-one"
    assert later.source("other", "key") == "run-two"


@pytest.mark.parametrize("damage", ["", "not json", "[1, 2]", '{"receipts": "x"}', '{"receipts": {"tests": "k1"}}'])
def test_a_damaged_file_remembers_nothing_and_is_repaired_by_the_next_record(receipts: Receipts, tmp_path: Path, damage: str) -> None:
    path = tmp_path / "state" / "receipts.json"
    path.parent.mkdir(parents=True)
    path.write_text(damage)
    assert not receipts.has("tests", "k1")
    receipts.record("tests", "k1")
    assert receipts.has("tests", "k1")
    assert json.loads(path.read_text())["receipts"] == {"tests": ["k1"]}


def test_the_file_is_plain_json_a_reader_in_any_language_can_parse(receipts: Receipts, tmp_path: Path) -> None:
    receipts.record("tests", "k1")
    receipts.record("types", "k9")
    assert json.loads((tmp_path / "state" / "receipts.json").read_text()) == {
        "version": 1,
        "receipts": {"tests": ["k1"], "types": ["k9"]},
    }


def test_a_key_is_the_same_whatever_the_order_of_its_parts() -> None:
    assert key(a="1", b="2") == key(b="2", a="1")
    assert key(a="1", b="2") != key(a="1", b="3")


def test_a_key_is_long_enough_that_two_inputs_never_share_one() -> None:
    assert len(key(a="1")) == 32


def test_a_key_refuses_what_json_cannot_say() -> None:
    with pytest.raises(TypeError):
        key(when=dt.datetime.now(tz=dt.UTC))


def test_gates_recording_at_once_lose_nothing(tmp_path: Path) -> None:
    path = tmp_path / "state" / "receipts.json"
    code = (
        "import sys; from pathlib import Path; from gate_runner import Receipts; "
        "Receipts(Path(sys.argv[1]), keep=500).record('step', sys.argv[2])"
    )
    procs = [subprocess.Popen([sys.executable, "-c", code, str(path), f"k{n}"]) for n in range(24)]
    assert [p.wait() for p in procs] == [0] * 24
    kept = Receipts(path, keep=500)
    assert all(kept.has("step", f"k{n}") for n in range(24))
    assert json.loads(path.read_text())["version"] == 1


def test_a_name_is_remembered_only_once_something_passed_under_it(receipts: Receipts) -> None:
    assert not receipts.remembers("gate-check")
    receipts.record("gate-check", "k")
    assert receipts.remembers("gate-check")
    assert not receipts.remembers("other")


RUNNER = """\
import os, pathlib, sys
room, mode, *paths = sys.argv[1:]
with open(pathlib.Path(room) / "ran", "a") as ran:
    ran.write(" ".join(paths) + "\\n")
passed = [p for p in paths if p != "bad"]
if mode == "report" and (where := os.environ.get("GATE_RUNNER_PASSED")):
    pathlib.Path(where).write_text("".join(f"{p}\\n" for p in passed))
sys.exit(1)
"""


def _twice_red(tmp_path: Path, monkeypatch: pytest.MonkeyPatch, mode: str) -> list[str]:
    script = tmp_path / "runner.py"
    script.write_text(RUNNER, encoding="utf-8")
    argv = ["test", "--cwd", str(tmp_path), "--receipts", str(tmp_path / "r.json"), "--lease-root", str(tmp_path / "leases")]
    argv += ["--", sys.executable, str(script), str(tmp_path), mode]
    for _ in range(2):
        monkeypatch.setattr(sys, "stdin", io.StringIO("good\tk1\nbad\tk2\n"))
        assert cli.main(argv) == 1
    return (tmp_path / "ran").read_text(encoding="utf-8").splitlines()


def test_a_suite_that_passed_beside_a_failing_one_is_not_run_again(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    assert _twice_red(tmp_path, monkeypatch, "report") == ["good bad", "bad"]


def test_a_failing_runner_that_names_no_passed_suite_records_nothing(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    assert _twice_red(tmp_path, monkeypatch, "silent") == ["good bad", "good bad"]


@pytest.mark.parametrize(
    "options", ["-k one_test", "-m slow", "--deselect=bad/test_x.py::test_bad", "good/test_x.py::test_one", "--unknown", "-k '"]
)
@pytest.mark.parametrize("code", [0, 1])
def test_environment_selection_runs_without_reusing_or_recording_receipts(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, options: str, code: int
) -> None:
    monkeypatch.setenv("PYTEST_ADDOPTS", options)
    script = tmp_path / "runner.py"
    script.write_text(
        "import json, os, pathlib, sys\n"
        "pathlib.Path('ran').write_text(' '.join(sys.argv[1:]))\n"
        "pathlib.Path(os.environ['GATE_RUNNER_PASSED']).write_text('good\\n')\n"
        "pathlib.Path(os.environ['GATE_RUNNER_FAILURES']).write_text(json.dumps({'bad': ['bad/test_x.py::test_bad']}))\n"
        f"sys.exit({code})\n"
    )
    path = tmp_path / "r.json"
    receipts = Receipts(path)
    receipts.record("good", "k1")
    before = path.read_bytes()
    args = ["test", "--cwd", str(tmp_path), "--receipts", str(path), "--lease-root", str(tmp_path / "leases")]
    args += ["--", sys.executable, str(script)]
    assert cli.main(args, stdin=io.StringIO("good\tk1\nbad\tk2\n")) == code
    assert (tmp_path / "ran").read_text() == "good bad"
    assert path.read_bytes() == before


@pytest.mark.parametrize("options", ["", "   ", "-q", "-vv -s --disable-warnings"])
def test_display_options_leave_suite_receipts_enabled(tmp_path: Path, monkeypatch: pytest.MonkeyPatch, options: str) -> None:
    monkeypatch.setenv("PYTEST_ADDOPTS", options)
    assert pytest_unfiltered({"PYTEST_ADDOPTS": options})
    assert _twice_red(tmp_path, monkeypatch, "report") == ["good bad", "bad"]


@pytest.mark.parametrize("stopped", ["wall", "idle", "stall", "stopped"])
def test_a_cancelled_test_process_keeps_completed_suites(tmp_path: Path, stopped: str) -> None:
    script = tmp_path / "cancel.py"
    script.write_text(
        "import os, pathlib, signal\n"
        "pathlib.Path(os.environ['GATE_RUNNER_PASSED']).write_text('good\\n')\n"
        + ("os.kill(os.getppid(), signal.SIGTERM)\n" if stopped == "stopped" else "")
        + "signal.pause()\n"
    )
    receipts = tmp_path / "receipts.json"
    done = subprocess.run(
        [
            sys.executable,
            "-m",
            "gate_runner",
            "test",
            "--cwd",
            str(tmp_path),
            "--receipts",
            str(receipts),
            "--lease-root",
            str(tmp_path / "leases"),
            "--wall",
            "2" if stopped == "wall" else "10",
            "--idle",
            "1" if stopped == "idle" else "10",
            "--stall",
            "1" if stopped == "stall" else "0",
            "--",
            sys.executable,
            str(script),
        ],
        input="good\tk1\nunfinished\tk2\n",
        text=True,
        capture_output=True,
        check=False,
        timeout=15,
    )
    assert done.returncode == 1, done.stderr
    assert f"stopped by the {stopped} limit" in done.stderr if stopped != "stall" else "no output and no CPU" in done.stderr
    assert Receipts(receipts).has("good", "k1")
    assert not Receipts(receipts).has("unfinished", "k2")


@pytest.mark.parametrize("stopped", ["wall", "idle", "stall", "stopped"])
def test_a_stopped_runner_keeps_only_explicitly_completed_suites(
    tmp_path: Path, stopped: Literal["wall", "idle", "stall", "stopped"]
) -> None:
    passed = tmp_path / "passed"
    passed.write_text("good\n", encoding="utf-8")
    passed.with_suffix(".failures.json").write_text('{"unfinished": ["test_bad"]}', encoding="utf-8")
    outcome = RunResult(0, stopped)
    assert not outcome.ok
    receipts = Receipts(tmp_path / "r.json")
    results = SuiteResults.read(passed, outcome)
    results.record(receipts, [("good", "k1"), ("unfinished", "k2")], outcome, lambda _line: None)
    assert receipts.has("good", "k1")
    assert not receipts.has("unfinished", "k2")
    assert results.failed == {}


@pytest.mark.parametrize("changed", [False, True])
def test_a_recovered_suite_names_its_prior_failures_on_the_same_inputs(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str], *, changed: bool
) -> None:
    script = tmp_path / "runner.py"
    script.write_text(
        "import json, os, pathlib, sys\n"
        "marker = pathlib.Path('failed-once')\n"
        "if not marker.exists():\n"
        "    marker.touch()\n"
        "    pathlib.Path(os.environ['GATE_RUNNER_FAILURES']).write_text(json.dumps({'bad': ['bad/test_x.py::test_no']}))\n"
        "    pathlib.Path(os.environ['GATE_RUNNER_PASSED']).write_text('good\\n')\n"
        "    sys.exit(1)\n"
        "pathlib.Path('reran').write_text(' '.join(sys.argv[1:]))\n"
    )
    args = ["test", "--cwd", str(tmp_path), "--receipts", str(tmp_path / "r.json"), "--lease-root", str(tmp_path / "leases")]
    args += ["--", sys.executable, str(script)]
    assert cli.main(args, stdin=io.StringIO("good\tk1\nbad\tk2\n")) == 1
    capsys.readouterr()
    assert cli.main(args, stdin=io.StringIO(f"good\tk1\nbad\t{'k3' if changed else 'k2'}\n")) == 0
    assert (tmp_path / "reran").read_text() == "bad"
    output = capsys.readouterr().err
    assert ("flake: bad" in output) is not changed
    assert ("bad/test_x.py::test_no" in output) is not changed


@pytest.mark.parametrize("name", ["PYTHONHASHSEED", "PYTHONWARNINGS", "PYTEST_ADDOPTS", "COVERAGE_PROCESS_START"])
def test_a_pass_is_not_reused_after_result_settings_change(tmp_path: Path, name: str) -> None:
    receipts = Receipts(tmp_path / "receipts.json")
    before = execution_key(tmp_path, {})
    receipts.record("suite", before)
    assert receipts.has("suite", execution_key(tmp_path, {}))
    assert not receipts.has("suite", execution_key(tmp_path, {name: "strict"}))


@pytest.mark.parametrize("name", ["mise.toml", "mise.lock", ".mise.toml", ".python-version"])
def test_a_pass_expires_when_toolchain_pins_change(tmp_path: Path, name: str) -> None:
    before = execution_key(tmp_path, {})
    (tmp_path / name).write_text("changed")
    assert execution_key(tmp_path, {}) != before


def test_display_and_run_locations_keep_a_pass_reusable(tmp_path: Path) -> None:
    assert execution_key(tmp_path, {}) == execution_key(
        tmp_path, {"PYTEST_ADDOPTS": "-q -vv", "GATE_RUN_CACHE": "/run/unique", "GATE_DETAIL_DIR": "/logs/unique", "PWD": "/elsewhere"}
    )


def test_a_pass_under_just_test_is_reused_by_the_gate(tmp_path: Path) -> None:
    receipts = Receipts(tmp_path / "receipts.json", run="interactive-test")
    interactive = {"GATE_TEST_BUDGET": "warn"}
    gate = {
        "GATE_TEST_BUDGET": "strict",
        "GATE_BACKGROUND": "1",
        "GATE_TEST_FAIL_FAST": "0",
        "GATE_RUNNER_SERIAL": "1",
        "COVERAGE_FILE": "/run/unique/data",
        "PYTHONDONTWRITEBYTECODE": "1",
        "PYTHONUNBUFFERED": "1",
        "PYTHONPYCACHEPREFIX": "/run/unique/cache",
        "PYTHONPATH": "/run/unique/hooks",
        "GATE_OPENS_LOG": "/run/unique/hooks/test.opens",
    }
    receipts.record("suite", execution_key(tmp_path, interactive))
    assert receipts.has("suite", execution_key(tmp_path, gate))
    receipts.record("reverse", execution_key(tmp_path, gate))
    assert receipts.has("reverse", execution_key(tmp_path, interactive))


def test_an_overridden_locale_does_not_invalidate_a_pass(tmp_path: Path) -> None:
    assert execution_key(tmp_path, {"LC_ALL": "C.UTF-8", "LANG": "en_US.UTF-8"}) == execution_key(
        tmp_path, {"LC_ALL": "C.UTF-8", "LANG": "C.UTF-8"}
    )


def test_a_pass_expires_when_the_running_interpreter_changes(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    before = execution_key(tmp_path, {})
    monkeypatch.setattr(sys, "version", sys.version + " different build")
    assert execution_key(tmp_path, {}) != before


def test_a_pass_expires_when_an_installed_tool_version_changes(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    metadata = tmp_path / "test_tool-1.0.dist-info" / "METADATA"
    metadata.parent.mkdir()
    metadata.write_text("Name: test-tool\nVersion: 1.0\n")
    monkeypatch.syspath_prepend(str(tmp_path))
    before = execution_key(tmp_path, {})
    metadata.write_text("Name: test-tool\nVersion: 2.0\n")
    assert execution_key(tmp_path, {}) != before


@pytest.mark.parametrize(
    "workers",
    [
        {"PYTEST_XDIST_AUTO_NUM_WORKERS": "3"},
        {"PYTEST_ADDOPTS": "-n 3"},
        {"PYTEST_ADDOPTS": "-n3 -q"},
        {"PYTEST_ADDOPTS": "--numprocesses=auto"},
        {"PYTEST_ADDOPTS": "--numprocesses 3"},
    ],
)
def test_the_number_of_workers_does_not_expire_a_pass(tmp_path: Path, workers: dict[str, str]) -> None:
    assert execution_key(tmp_path, workers) == execution_key(tmp_path, {})


@pytest.mark.parametrize(
    "setting",
    [{"PYTEST_TIMEOUT": "900"}, {"PYTHONWARNINGS": "error"}, {"PYTEST_ADDOPTS": "-n 3 -x"}, {"PYTEST_ADDOPTS": "--dist loadfile"}],
)
def test_a_setting_that_can_change_a_result_still_expires_a_pass(tmp_path: Path, setting: dict[str, str]) -> None:
    assert execution_key(tmp_path, setting) != execution_key(tmp_path, {})
