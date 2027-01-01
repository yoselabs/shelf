from __future__ import annotations

import os
import subprocess
import sys
from pathlib import Path

import pytest

from tools.blueprint_fitness import blueprint_fitness as fit


@pytest.mark.parametrize("inherited", [False, True])
def test_fitness_temp_directory_is_removed_on_creator_exit_only(tmp_path: Path, *, inherited: bool) -> None:
    directory = tmp_path / "worker-observations"
    directory.mkdir()
    env = {name: value for name, value in os.environ.items() if name != "SHELF_BLUEPRINT_FITNESS_DIR"}
    if inherited:
        env["SHELF_BLUEPRINT_FITNESS_DIR"] = str(directory)
    recorded = tmp_path / "directory"
    done = subprocess.run(
        [
            sys.executable,
            "-c",
            (
                "import os\nfrom pathlib import Path\n"
                "from tools.blueprint_fitness import blueprint_fitness as fit\n"
                "fit.pytest_configure(None)\n"
                f"Path({str(recorded)!r}).write_text(os.environ['SHELF_BLUEPRINT_FITNESS_DIR'])\n"
            ),
        ],
        cwd=Path(fit.__file__).resolve().parents[2],
        env=env,
        capture_output=True,
        text=True,
        check=False,
    )
    assert done.returncode == 0, done.stdout + done.stderr
    assert Path(recorded.read_text()).exists() is inherited


def test_a_checkpoint_seen_both_ways_is_fit() -> None:
    assert fit.judge([("a", "passing"), ("a", "failing"), ("b", "passing"), ("b", "not set up")], ["a", "b"], set()) == []


def test_a_missing_direction_is_named() -> None:
    problems = fit.judge([("a", "passing")], ["a"], set())
    assert len(problems) == 1
    assert "a: never seen adverse" in problems[0]


def test_unchecked_and_not_applicable_prove_nothing() -> None:
    problems = fit.judge([("a", "not checked"), ("a", "not applicable")], ["a"], set())
    assert len(problems) == 2


def test_a_known_gap_is_allowed_until_the_suite_covers_it() -> None:
    gaps = {("a", "adverse")}
    assert fit.judge([("a", "passing")], ["a"], gaps) == []
    stale = fit.judge([("a", "passing"), ("a", "failing")], ["a"], gaps)
    assert len(stale) == 1
    assert "now covers it" in stale[0]


def test_a_gap_naming_no_required_checkpoint_is_refused() -> None:
    problems = fit.judge([], [], {("ghost", "passing")})
    assert len(problems) == 1
    assert "ghost" in problems[0]


def test_a_gap_needs_a_bead_a_direction_and_no_twin(tmp_path: Path) -> None:
    path = tmp_path / "gaps.toml"
    path.write_text(
        '[[gap]]\nid = "a"\ndirection = "passing"\nbead = "shelf-1"\n'
        '[[gap]]\nid = "a"\ndirection = "passing"\nbead = "shelf-1"\n'
        '[[gap]]\nid = "b"\ndirection = "passing"\n'
        '[[gap]]\nid = "c"\ndirection = "sideways"\nbead = "shelf-2"\n',
        encoding="utf-8",
    )
    _gaps, problems = fit.load_gaps(path)
    assert len(problems) == 3


def test_the_shipped_gaps_file_is_well_formed() -> None:
    _gaps, problems = fit.load_gaps()
    assert problems == []


def test_a_family_whose_rows_carry_other_ids_is_seen_under_its_own_id_too() -> None:
    from blueprint.model import Sub, failing, passing  # noqa: PLC0415

    subs = [Sub("stack/x", "stack.x.a", "s", passing("ok")), Sub("stack/x", "stack.x.b", "s", failing("no", "fix"))]
    seen = fit.observations("stack.fam", subs)
    assert ("stack.x.a", "passing") in seen
    assert ("stack.fam", "passing") in seen
    assert ("stack.fam", "failing") in seen
    assert fit.judge(seen, ["stack.fam"], set()) == []


def test_a_single_row_check_is_recorded_once() -> None:
    from blueprint.model import Sub, passing  # noqa: PLC0415

    assert fit.observations("a.b", [Sub("a", "a.b", "s", passing("ok"))]) == [("a.b", "passing")]
