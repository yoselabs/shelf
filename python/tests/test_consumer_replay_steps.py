from __future__ import annotations

import subprocess
from pathlib import Path

import pytest

from tests.consumer_replay_fixtures import isolate_replay_scratch
from tools.consumer_replay import consumer_replay as cr
from tools.consumer_replay import replay_steps

_replay_scratch = pytest.fixture(autouse=True)(isolate_replay_scratch)


@pytest.mark.parametrize(
    ("label", "project", "expected"),
    [
        ("repo:ui-browser", "backend", "ui-browser"),
        ("backend:test", "backend", "test-all"),
        ("root:test", ".", "test-all"),
        ("frontend:lint", "backend", "frontend::lint"),
        ("frontend:frontend::deps", "backend", "frontend::deps"),
        ("frontend::test", "backend", "frontend::test-all"),
        ("lint-changed", ".", "lint"),
        ("typecheck", ".", "typecheck-all"),
        ("size", ".", "size-all"),
        ("secrets", ".", "secrets-all"),
    ],
)
def test_failure_labels_select_forced_recipes(label: str, project: str, expected: str) -> None:
    assert replay_steps.forced(replay_steps.recipe(label, project)) == expected


@pytest.mark.parametrize("release", ["", "-all"])
@pytest.mark.parametrize("setting", ["", "set allow-duplicate-recipes\n"])
def test_forced_step_runner_uses_all_and_zero_gate_slots_even_without_release_recipe(tmp_path: Path, release: str, setting: str) -> None:
    (tmp_path / "justfile").write_text(setting + "import '.config/blueprint/base.just'\n")
    base = tmp_path / ".config" / "blueprint" / "base.just"
    base.parent.mkdir(parents=True)
    base.write_text(f"steps{release} +names:\n    uv run --project backend python -m gate_runner steps {{{{ names }}}}\n")
    with replay_steps.command(tmp_path, ["lint", "deps-all"], ("just",), "preview") as argv:
        overlay = Path(argv[2]).read_text(encoding="utf-8")
        assert "-m gate_runner steps --all" in overlay
        assert "--gate-slots 0" in overlay
        assert f"--runner {Path(argv[2]).parent / 'runner'}" in overlay
        assert argv[-3:] == (f"steps{release}", "lint", "deps-all")
        done = subprocess.run([argv[0], "--dry-run", *argv[1:]], capture_output=True, text=True, check=False)
        assert done.returncode == 0, done.stderr
        assert "--gate-slots 0" in done.stderr
        assert done.stderr.rstrip().endswith("lint deps-all")


def test_preview_uses_check_when_no_release_gate_exists_and_drops_test_steps(tmp_path: Path) -> None:
    (tmp_path / "justfile").write_text(
        'check: (steps "root:test" "repo:ui-browser" "frontend::build-check" "images" "generated-api" "lint-changed" "deps")\n'
    )
    assert replay_steps.preview_steps(tmp_path, ".") == ["lint", "deps-all"]


@pytest.mark.parametrize(
    "base",
    [
        'check: (steps "lint-changed" "deps" "test")\n',
        'check-all: check\ncheck: (steps "lint-changed" "deps" "test")\n',
        'check-all: check\ncheck-all: (steps-all "lint" "deps-all" "test-all")\ncheck: (steps "arch")\n',
    ],
)
def test_preview_finds_imported_step_groups_after_recipe_overrides(tmp_path: Path, base: str) -> None:
    (tmp_path / "justfile").write_text(
        "import '.config/blueprint/base.just'\ncheck-all: check\n    echo extra release check\ncheck: check-extra\n",
        encoding="utf-8",
    )
    imported = tmp_path / ".config" / "blueprint" / "base.just"
    imported.parent.mkdir(parents=True)
    imported.write_text(base, encoding="utf-8")
    assert replay_steps.preview_steps(tmp_path, ".") == ["lint", "deps-all"]


@pytest.mark.parametrize(
    ("line", "expected"),
    [
        ("FAILED tests/test_x.py::test_x - error", "tests/test_x.py::test_x"),
        ("FAILED tests/test_x.py::test_x[a value] - error", "tests/test_x.py::test_x[a value]"),
        ("FAILED tests/test_x.py::test_x", "tests/test_x.py::test_x"),
    ],
)
def test_failed_test_ids_keep_parameter_values(line: str, expected: str) -> None:
    assert replay_steps.TEST_ID.findall(line) == [expected]


def test_consumers_without_release_recipes_still_run_full_dependency_checks(tmp_path: Path) -> None:
    (tmp_path / "backend").mkdir()
    (tmp_path / "justfile").write_text(
        "steps +names:\n    uv run python -m gate_runner steps --runner {{ just_executable() }} {{ names }}\n"
        '[working-directory("backend")]\ndeps scope="changed":\n    echo deps {{ scope }}\n    pwd\n'
        'typecheck scope="changed":\n    echo types {{ scope }}\n'
        "secrets:\n    uv run python -m blueprint.secret_scan range\n"
        "size:\n    uv run python -I -m blueprint.size --repo {{ justfile_directory() }}\n"
        'test *args:\n    uv run blueprint gate test -- "$@"\n'
    )
    names = ["deps-all", "typecheck-all", "secrets-all", "size-all", "test-all"]
    expected = ["echo deps all", "echo types all", "secret_scan full", f"--repo {tmp_path} --all", "blueprint gate test-all"]
    with replay_steps.command(tmp_path, names, ("just",), "trial") as argv:
        for name, text in zip(names, expected, strict=True):
            done = subprocess.run([str(Path(argv[2]).parent / "runner"), "--dry-run", name], capture_output=True, text=True, check=False)
            assert done.returncode == 0, done.stderr
            assert text in done.stderr
        done = subprocess.run([str(Path(argv[2]).parent / "runner"), "deps-all"], capture_output=True, text=True, check=False)
        assert done.returncode == 0, done.stderr
        assert done.stdout.splitlines() == ["deps all", str(tmp_path / "backend")]
    assert sorted(path.name for path in tmp_path.iterdir()) == ["backend", "justfile"]


def test_a_test_that_only_timed_out_is_not_blamed_on_the_release() -> None:
    candidate: dict[str, object] = {
        "exit": 1,
        "tail": [
            "FAILED tests/a.py::test_slow - Failed: Timeout (>60.0s) from pytest-timeout.",
            "FAILED tests/a.py::test_broken - assert 1 == 2",
        ],
    }
    control: dict[str, object] = {"exit": 0, "tail": []}
    causes = {cause["failure"]: cause["cause"] for cause in cr.replay_attribution.compare("test", candidate, control, "")}
    assert causes["test:tests/a.py::test_slow"] == cr.replay_attribution.SLOW
    assert causes["test:tests/a.py::test_broken"] == cr.replay_attribution.NEW
