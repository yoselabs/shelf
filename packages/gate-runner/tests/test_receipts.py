from __future__ import annotations

import datetime as dt
import io
import json
import subprocess
import sys
from typing import TYPE_CHECKING

import pytest
from gate_runner import Receipts, cli, key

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


def test_nothing_is_remembered_before_anything_is_recorded(receipts: Receipts) -> None:
    assert not receipts.has("tests", "k1")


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
