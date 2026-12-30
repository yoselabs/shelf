from __future__ import annotations

import os
import subprocess
import threading
from concurrent.futures import ThreadPoolExecutor
from typing import TYPE_CHECKING
from unittest import mock

import gate_runner_python as affected
import pytest
from gate_runner_python import Rules, graph, select
from gate_runner_python.cli import main
from gate_runner_python.run_plan import Selection, shared
from stream_proc import Captured

if TYPE_CHECKING:
    from pathlib import Path


def _member(repo: Path, directory: str, deps: tuple[str, ...] = (), *, plugin: bool = False) -> None:
    pkg = repo / "packages" / directory
    (pkg / "tests").mkdir(parents=True)
    listed = ", ".join(f'"{d}>=0.1"' for d in deps)
    entry = '\n[project.entry-points.pytest11]\nx = "x"\n' if plugin else ""
    (pkg / "pyproject.toml").write_text(f'[project]\nname = "{directory}"\ndependencies = [{listed}]\n{entry}')


def test_export_failure_diagnostic_is_one_safe_bounded_line(repo: Path) -> None:
    raw = "\x1b[31mexport failed\x1b[0m\ntry\x00again " + "x" * 300
    with (
        mock.patch("gate_runner_python.graph.capture", return_value=Captured(1, b"", raw.encode(), 0, False)),
        pytest.raises(graph.ExportError) as error,
    ):
        graph.package_exports(repo, ["base"])
    assert str(error.value) == "uv export --package base failed: " + ("export failed try again " + "x" * 300)[:200]


def test_git_failure_diagnostic_is_one_safe_bounded_line(repo: Path) -> None:
    raw = "\x1b[31mgit failed\x1b[0m\ntry\x00again " + "x" * 300
    with (
        mock.patch("gate_runner_python.select.capture", return_value=Captured(128, raw.encode(), b"", 0, False)),
        pytest.raises(RuntimeError) as error,
    ):
        select._git(repo, "status")
    assert str(error.value) == "git status failed (128): " + ("git failed try again " + "x" * 300)[:200]


RULES = """
[tool.uv.workspace]
members = ["packages/*"]
[tool.gate-runner.python]
no-effect = ["tests/", "tools/", "docs/", "AGENTS.md"]
repo-tests = "tests"

[tool.gate-runner.python.gated]
tests = ["test_onboard_*", "test_bootstrap_target.py"]
inputs = ["tools/onboard/", "tests/conftest.py", "justfile", "pyproject.toml", "uv.lock"]

[tool.gate-runner.python.gated.reads]
"test_onboard_beads.py" = ["packages/blueprint/src/blueprint/concerns/beads/backlog.py"]
"""


@pytest.fixture
def repo(tmp_path: Path) -> Path:
    (tmp_path / "pyproject.toml").write_text(RULES)
    _member(tmp_path, "base")
    _member(tmp_path, "middle", ("base",))
    _member(tmp_path, "top", ("Middle",))
    _member(tmp_path, "leaf")
    _member(tmp_path, "plug", plugin=True)
    return tmp_path


def _pkgs(paths: list[str]) -> set[str]:
    return {p.split("/")[1] for p in paths if p.startswith("packages/")}


def test_a_run_shares_selection_and_keys_but_not_between_repositories_or_runs(repo: Path, tmp_path: Path) -> None:
    calls: list[Path] = []

    def compute(root: Path) -> Selection:
        calls.append(root)
        return Selection(["source.py"], ["base"], [("packages/base/tests", "key")])

    cache = tmp_path / "run-one"
    first = shared(repo, cache, lambda: compute(repo))
    assert shared(repo, cache, lambda: compute(repo)) == first
    other = repo / "consumer"
    assert shared(other, cache, lambda: compute(other)) == first
    assert shared(repo, tmp_path / "run-two", lambda: compute(repo)) == first
    assert calls == [repo, other, repo]


def test_a_cached_plan_does_not_cross_result_environments(repo: Path, tmp_path: Path) -> None:
    calls: list[int] = []

    def compute() -> Selection:
        calls.append(1)
        return Selection([], [], [("tests", str(len(calls)))])

    first = shared(repo, tmp_path / "cache", compute, env={})
    assert shared(repo, tmp_path / "cache", compute, env={}) == first
    assert shared(repo, tmp_path / "cache", compute, env={"PYTHONHASHSEED": "7"}) != first


@pytest.mark.parametrize("changed", [None, [], ["source.py"]])
def test_concurrent_steps_share_one_completed_plan(repo: Path, tmp_path: Path, changed: list[str] | None) -> None:
    ready = threading.Barrier(4)
    calls: list[int] = []
    expected = Selection(changed, ["base", "leaf"], [("tests/test_case.py", ""), ("packages/base/tests", "key")])

    def compute() -> Selection:
        calls.append(1)
        return expected

    def request(_: int) -> Selection:
        ready.wait()
        return shared(repo, tmp_path / "cache", compute)

    with ThreadPoolExecutor(max_workers=4) as pool:
        results = list(pool.map(request, range(4)))
    assert results == [expected] * 4
    assert calls == [1]


def test_packages_and_test_plans_share_keys_without_shelf_development_packages(
    repo: Path, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    cache = repo / "cache"
    monkeypatch.setenv("GATE_RUN_CACHE", str(cache))
    assert main(["packages", "--repo", str(repo)]) == 0
    assert capsys.readouterr().out.splitlines() == ["base", "leaf", "middle", "plug", "top"]
    assert main(["plan", "--repo", str(repo), "--plan"]) == 0
    before = capsys.readouterr().out
    assert [line.partition("\t")[0] for line in before.splitlines()] == ["tests", *[f"packages/{name}/tests" for name in sorted(PINS)]]
    (repo / "packages/base/source.py").write_text("value = 2\n")
    assert main(["plan", "--repo", str(repo), "--plan"]) == 0
    assert capsys.readouterr().out == before
    monkeypatch.setenv("GATE_RUN_CACHE", str(repo / "next-run"))
    assert main(["plan", "--repo", str(repo), "--plan"]) == 0
    assert capsys.readouterr().out != before


def _fitness_tests(repo: Path) -> None:
    (repo / "tests").mkdir()
    for name in ("test_arch.py", "test_onboard_beads.py", "test_bootstrap_target.py"):
        (repo / "tests" / name).write_text("")


def test_an_onboarding_test_runs_alone_when_only_it_or_what_it_reads_changes(repo: Path) -> None:
    _fitness_tests(repo)
    for changed in (["tests/test_onboard_beads.py"], ["packages/blueprint/src/blueprint/concerns/beads/backlog.py"]):
        fitness = [p for p in affected.affected(repo, changed) if p.startswith("tests")]
        assert fitness == ["tests/test_arch.py", "tests/test_onboard_beads.py"], changed
    assert [p for p in affected.affected(repo, ["packages/blueprint/src/blueprint/x.py"]) if p.startswith("tests")] == [
        "tests/test_arch.py"
    ]


@pytest.mark.parametrize(
    ("changed", "runs_onboarding"),
    [
        (["packages/leaf/src/leaf/x.py"], False),
        (["docs/x.md", "AGENTS.md"], False),
        (["tools/onboard/hooks.py"], True),
        (["justfile"], True),
        (["pyproject.toml"], True),
        (["tests/conftest.py"], True),
    ],
)
def test_the_onboarding_tests_run_only_when_an_onboarding_input_changes(repo: Path, changed: list[str], runs_onboarding: bool) -> None:
    _fitness_tests(repo)
    paths = affected.affected(repo, changed)
    fitness = [p for p in paths if p.startswith("tests")]
    assert fitness == (["tests"] if runs_onboarding else ["tests/test_arch.py"])


@pytest.mark.parametrize(
    ("changed", "expected"),
    [
        (["packages/leaf/src/leaf/x.py"], {"leaf"}),
        (["packages/base/src/base/x.py"], {"base", "middle", "top"}),
        (["packages/top/README.md"], set()),
        (["docs/x.md", "tests/test_x.py", "tools/x.py", "AGENTS.md"], set()),
        (["uv.lock"], {"base", "middle", "top", "leaf", "plug"}),
        (["justfile"], {"base", "middle", "top", "leaf", "plug"}),
        (["packages/plug/src/plug/x.py"], {"base", "middle", "top", "leaf", "plug"}),
        ([], set()),
    ],
)
def test_a_change_selects_its_packages_and_their_dependents(repo: Path, changed: list[str], expected: set[str]) -> None:
    assert _pkgs(affected.affected(repo, changed)) == expected


PINS = {"base": "1", "middle": "1", "top": "1", "leaf": "1", "plug": "1"}
ROOT_PYPROJECT = (
    '[tool.ruff]\nline-length = 100\n\n[dependency-groups]\ndev = ["pytest"]\n\n'
    '[tool.pytest.ini_options]\naddopts = "-q"\ntestpaths = ["packages/base/tests"]\n' + RULES
)


def _write_pins(repo: Path, pins: dict[str, str]) -> None:
    (repo / "uv.lock").write_text("".join(f"{name}={pin}\n" for name, pin in pins.items()))


def pins_exporter(repo: Path, packages: list[str]) -> dict[str, str]:
    pins = dict(line.split("=") for line in (repo / "uv.lock").read_text().split())
    return {name: pins[name] for name in packages}


def _git(repo: Path, *args: str) -> None:
    env = {"GIT_CONFIG_GLOBAL": "/dev/null", "GIT_CONFIG_SYSTEM": "/dev/null", "PATH": os.environ["PATH"], "HOME": str(repo)}
    subprocess.run(["git", "-c", "user.name=t", "-c", "user.email=t@t", *args], cwd=repo, env=env, check=True, capture_output=True)


@pytest.fixture
def committed(repo: Path) -> Path:
    _write_pins(repo, PINS)
    (repo / "pyproject.toml").write_text(ROOT_PYPROJECT)
    _git(repo, "init", "-q")
    _git(repo, "add", "-A")
    _git(repo, "commit", "-q", "-m", "base")
    return repo


def _selected(repo: Path, changed: list[str]) -> set[str]:
    touched = lambda: affected.lock_touched(repo, "HEAD", pins_exporter)  # noqa: E731
    return _pkgs(affected.affected(repo, changed, lock=touched))


def test_a_lock_change_selects_only_the_packages_whose_resolved_set_changed_and_their_dependents(committed: Path) -> None:
    _write_pins(committed, {**PINS, "middle": "2"})
    assert _selected(committed, ["uv.lock"]) == {"middle", "top"}


def test_a_lock_change_no_package_resolves_differently_selects_no_package(committed: Path) -> None:
    _write_pins(committed, dict(reversed(PINS.items())))
    assert _selected(committed, ["uv.lock"]) == set()


def test_a_root_pyproject_change_in_the_dependency_tables_is_read_like_the_lock(committed: Path) -> None:
    (committed / "pyproject.toml").write_text(ROOT_PYPROJECT.replace('"pytest"', '"pytest", "hypothesis"'))
    _write_pins(committed, {**PINS, "leaf": "2"})
    assert _selected(committed, ["pyproject.toml", "uv.lock"]) == {"leaf"}


def test_a_root_pyproject_change_in_how_tests_run_selects_every_package(committed: Path) -> None:
    (committed / "pyproject.toml").write_text(ROOT_PYPROJECT.replace('addopts = "-q"', 'addopts = "-q -m not slow"'))
    assert _selected(committed, ["pyproject.toml"]) == set(PINS)


def test_a_root_pyproject_change_no_test_can_see_selects_no_package(committed: Path) -> None:
    edited = ROOT_PYPROJECT.replace("100", "88").replace('["packages/base/tests"]', '["packages/base/tests", "packages/leaf/tests"]')
    (committed / "pyproject.toml").write_text(
        edited + '[tool.importlinter]\nroot_package = "x"\n[tool.uv.sources]\nleaf = { workspace = true }\n'
    )
    assert _selected(committed, ["pyproject.toml"]) == set()


def test_a_lock_change_whose_export_cannot_be_read_selects_every_package(committed: Path) -> None:
    def broken(_repo: Path, _packages: list[str]) -> dict[str, str]:
        message = "uv failed"
        raise graph.ExportError(message)

    _write_pins(committed, {**PINS, "leaf": "2"})
    touched = lambda: affected.lock_touched(committed, "HEAD", broken)  # noqa: E731
    assert _pkgs(affected.affected(committed, ["uv.lock"], lock=touched)) == set(PINS)


def test_a_package_the_base_did_not_have_counts_as_changed(committed: Path) -> None:
    _member(committed, "fresh")
    _write_pins(committed, {**PINS, "fresh": "1"})
    assert _selected(committed, ["uv.lock"]) == {"fresh"}


def _plan(repo: Path, paths: list[str]) -> dict[str, str]:
    return dict(affected.plan(repo, paths, pins_exporter, os.environ))


def _no_uv(_repo: Path, _packages: list[str]) -> dict[str, str]:
    message = "uv is not available here"
    raise graph.ExportError(message)


def test_the_plan_gives_package_and_repo_suites_repeatable_keys(committed: Path) -> None:
    plan = _plan(committed, ["tests/test_arch.py", "packages/base/tests", "packages/leaf/tests"])
    assert plan["tests/test_arch.py"]
    assert _plan(committed, list(plan)) == plan
    (committed / "new-input.txt").write_text("changed")
    assert _plan(committed, list(plan))["tests/test_arch.py"] != plan["tests/test_arch.py"]
    assert plan["packages/base/tests"] != plan["packages/leaf/tests"]
    assert all(plan[p] for p in ("packages/base/tests", "packages/leaf/tests"))


@pytest.mark.parametrize("name", ["PYTHONHASHSEED", "COVERAGE_PROCESS_START"])
def test_suite_keys_include_the_result_environment(repo: Path, name: str) -> None:
    _write_pins(repo, PINS)
    paths = ["packages/base/tests"]
    before = affected.plan(repo, paths, pins_exporter, {})
    assert affected.plan(repo, paths, pins_exporter, {name: "changed"}) != before


def test_repo_suites_stay_keyless_without_a_reliable_tree(repo: Path) -> None:
    assert affected.plan(repo, ["tests"], pins_exporter, {}) == [("tests", "")]


def test_a_suites_key_changes_with_its_files_and_its_dependencies_files(committed: Path) -> None:
    before = _plan(committed, ["packages/base/tests", "packages/middle/tests", "packages/leaf/tests"])
    (committed / "packages/base/src.py").write_text("x = 2\n")
    after = _plan(committed, ["packages/base/tests", "packages/middle/tests", "packages/leaf/tests"])
    assert [before[p] != after[p] for p in before] == [True, True, False]


def test_a_suites_key_keeps_when_only_another_packages_resolved_set_changes(committed: Path) -> None:
    paths = ["packages/base/tests", "packages/leaf/tests"]
    before = _plan(committed, paths)
    _write_pins(committed, {**PINS, "leaf": "2"})
    after = _plan(committed, paths)
    assert (before["packages/base/tests"], before["packages/leaf/tests"] != after["packages/leaf/tests"]) == (
        after["packages/base/tests"],
        True,
    )


def test_a_suites_key_changes_when_a_dependencys_resolved_set_changes(committed: Path) -> None:
    paths = ["packages/middle/tests", "packages/top/tests", "packages/leaf/tests"]
    before = _plan(committed, paths)
    _write_pins(committed, {**PINS, "base": "2"})
    after = _plan(committed, paths)
    assert [before[p] != after[p] for p in paths] == [True, True, False]


def test_without_uv_the_lock_and_root_pyproject_stand_in_for_every_suites_key(committed: Path) -> None:
    paths = ["packages/base/tests", "packages/leaf/tests"]
    before = dict(affected.plan(committed, paths, _no_uv))
    (committed / "uv.lock").write_text("changed\n")
    after = dict(affected.plan(committed, paths, _no_uv))
    assert all(before[p] != after[p] for p in paths)


def test_a_selection_over_half_the_suites_gets_an_alarm_that_names_the_count(repo: Path) -> None:
    wide = ["packages/base/tests", "packages/middle/tests", "packages/top/tests"]
    narrow = ["packages/leaf/tests", "packages/plug/tests"]
    alarm = affected.wide_alarm(repo, wide)
    assert alarm is not None
    assert "3 of 5" in alarm
    assert affected.wide_alarm(repo, narrow) is None
    assert affected.wide_alarm(repo, [*narrow, "tests"]) is None


def test_every_suite_is_listed_whatever_changed_and_the_repos_own_tests_run_whole(repo: Path) -> None:
    _fitness_tests(repo)
    paths = affected.everything(repo)
    assert paths[0] == "tests"
    assert _pkgs(paths) == {"base", "middle", "top", "leaf", "plug"}
    assert [p for p in paths if p.startswith("tests/")] == []


def test_the_plan_flag_all_lists_every_suite_with_keys(
    repo: Path, capsys: pytest.CaptureFixture[str], monkeypatch: pytest.MonkeyPatch
) -> None:
    from gate_runner_python.cli import main  # noqa: PLC0415

    _fitness_tests(repo)
    monkeypatch.chdir(repo)
    assert main(["plan", "--repo", str(repo), "--plan", "--all"]) == 0
    captured = capsys.readouterr()
    assert "over half" not in captured.err
    lines = captured.out.splitlines()
    assert lines[0] == "tests\t"
    assert {line.split("\t")[0] for line in lines[1:]} == {f"packages/{d}/tests" for d in ("base", "middle", "top", "leaf", "plug")}


READS = """
[tool.gate-runner.python.reads]
"ci.yaml" = ["middle"]
".blueprint/*" = ["leaf", "middle"]
"none.toml" = []
"typo.toml" = ["no-such-package"]
"""


@pytest.fixture
def mapped(repo: Path) -> Path:
    (repo / "pyproject.toml").write_text(RULES + READS)
    return repo


@pytest.mark.parametrize(
    ("changed", "expected"),
    [
        pytest.param(["ci.yaml"], {"middle", "top"}, id="rest-089-0"),
        pytest.param([".blueprint/python.just"], {"leaf", "middle", "top"}, id="rest-089-1"),
        pytest.param(["none.toml"], set(), id="rest-089-3"),
        pytest.param(["other.toml"], {"base", "middle", "top", "leaf", "plug"}, id="rest-089-4"),
        pytest.param(["typo.toml"], {"base", "middle", "top", "leaf", "plug"}, id="rest-089-5"),
    ],
)
def test_a_root_file_selects_the_packages_that_read_it_and_their_dependents(mapped: Path, changed: list[str], expected: set[str]) -> None:
    assert _pkgs(affected.affected(mapped, changed)) == expected


def test_a_root_file_read_by_a_plugin_package_selects_every_package(mapped: Path) -> None:
    (mapped / "pyproject.toml").write_text(RULES + '[tool.gate-runner.python.reads]\n"x.toml" = ["plug"]\n')
    assert _pkgs(affected.affected(mapped, ["x.toml"])) == {"base", "middle", "top", "leaf", "plug"}


def test_a_mapped_root_file_is_part_of_its_readers_key_and_their_dependents(mapped: Path) -> None:
    def keys() -> dict[str, str]:
        return dict(affected.plan(mapped, [f"packages/{p}/tests" for p in PINS], pins_exporter))

    _write_pins(mapped, PINS)
    (mapped / "ci.yaml").write_text("a")
    before = keys()
    (mapped / "ci.yaml").write_text("b")
    after = keys()
    changed = {p.split("/")[1] for p in before if before[p] != after[p]}
    assert changed == {"middle", "top"}
    (mapped / ".blueprint").mkdir()
    (mapped / ".blueprint" / "x.just").write_text("1")
    one = keys()
    (mapped / ".blueprint" / "x.just").write_text("2")
    two = keys()
    assert {p.split("/")[1] for p in one if one[p] != two[p]} == {"leaf", "middle", "top"}


REPO_READS = """
[tool.gate-runner.python]
no-effect = ["tests/", "docs/", "ci.yaml"]
repo-tests = "tests"

[tool.gate-runner.python.repo-reads]
"*" = ["conftest.py", "tests/helper.py"]
"test_scan_*.py" = ["packages/*/src/*"]
"test_docs.py" = ["docs/*"]
"test_bang.py" = ["!docs/*", "tools/*"]
"""


@pytest.fixture
def keyed(repo: Path) -> Path:
    (repo / "pyproject.toml").write_text(REPO_READS)
    (repo / "tests").mkdir()
    for name in ("test_scan_a.py", "test_scan_b.py", "test_docs.py", "test_bang.py", "test_unlisted.py"):
        (repo / "tests" / name).write_text("")
    return repo


def _ran(repo: Path, changed: list[str]) -> list[str]:
    return [p.removeprefix("tests/") for p in affected.affected(repo, changed) if p.startswith("tests")]


@pytest.mark.parametrize(
    ("changed", "ran"),
    [
        (["docs/x.md"], ["test_docs.py", "test_unlisted.py"]),
        (["tools/x.py"], ["test_bang.py", "test_unlisted.py"]),
        (["ci.yaml"], ["test_unlisted.py"]),
        (["packages/leaf/src/leaf/x.py"], ["test_scan_a.py", "test_scan_b.py", "test_unlisted.py"]),
        (["packages/leaf/tests/test_x.py"], ["test_unlisted.py"]),
        (["tests/test_docs.py"], ["test_docs.py", "test_unlisted.py"]),
        (
            ["conftest.py"],
            ["test_bang.py", "test_docs.py", "test_scan_a.py", "test_scan_b.py", "test_unlisted.py"],
        ),
        (["tests/helper.py"], ["test_bang.py", "test_docs.py", "test_scan_a.py", "test_scan_b.py", "test_unlisted.py"]),
        ([], ["test_unlisted.py"]),
    ],
)
def test_a_repo_test_runs_when_a_path_it_reads_changes(keyed: Path, changed: list[str], ran: list[str]) -> None:
    assert _ran(keyed, changed) == ran


def test_every_repo_test_keyed_and_nothing_changed_selects_none(keyed: Path) -> None:
    (keyed / "tests" / "test_unlisted.py").unlink()
    assert _ran(keyed, ["ci.yaml"]) == []


def test_the_packages_command_names_the_affected_packages_one_per_line(
    repo: Path, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    from gate_runner_python import cli  # noqa: PLC0415

    monkeypatch.setattr(cli, "changed_files", lambda _repo: ["packages/base/src/base/x.py", "docs/a.md"])
    monkeypatch.setattr(cli, "lock_touched", lambda *_a, **_k: set())
    assert cli.main(["packages", "--repo", str(repo)]) == 0
    assert capsys.readouterr().out.split() == ["base", "middle", "top"]


def test_the_packages_command_names_every_package_when_asked_or_when_no_package_is_touched_by_all(
    repo: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    from gate_runner_python import cli  # noqa: PLC0415

    assert cli.main(["packages", "--repo", str(repo), "--all"]) == 0
    assert capsys.readouterr().out.split() == ["base", "leaf", "middle", "plug", "top"]


def test_a_clean_tree_with_no_upstream_selects_every_suite(committed: Path) -> None:
    assert select.changed_files(committed) is None
    assert _pkgs(affected.affected(committed, select.changed_files(committed))) == {"base", "leaf", "middle", "plug", "top"}
    assert affected.affected_packages(committed, None) == {"base", "leaf", "middle", "plug", "top"}


def test_the_packages_command_names_every_package_when_the_base_is_unknown(committed: Path, capsys: pytest.CaptureFixture[str]) -> None:
    from gate_runner_python import cli  # noqa: PLC0415

    assert cli.main(["packages", "--repo", str(committed)]) == 0
    assert capsys.readouterr().out.split() == ["base", "leaf", "middle", "plug", "top"]


def test_a_failing_git_selects_every_suite_never_none(repo: Path) -> None:
    assert select.changed_files(repo) is None


def _with_upstream(repo: Path) -> Path:
    _git(repo, "branch", "-q", "upstream-copy")
    _git(repo, "branch", "-q", "--set-upstream-to=upstream-copy")
    return repo


def test_a_file_moved_out_of_a_package_selects_the_package_it_left(committed: Path) -> None:
    _with_upstream(committed)
    (committed / "packages" / "leaf" / "src").mkdir(parents=True)
    (committed / "packages" / "leaf" / "src" / "m.py").write_text("x = 1\n")
    _git(committed, "add", "-A")
    _git(committed, "commit", "-q", "-m", "m")
    _git(committed, "branch", "-q", "-f", "upstream-copy")
    (committed / "packages" / "base" / "src").mkdir(parents=True)
    _git(committed, "mv", "packages/leaf/src/m.py", "packages/base/src/m.py")
    changed = select.changed_files(committed)
    assert changed is not None
    assert {"packages/leaf/src/m.py", "packages/base/src/m.py"} <= set(changed)
    assert {"leaf", "base"} <= _pkgs(affected.affected(committed, changed))


def test_the_merge_base_is_none_without_an_upstream(committed: Path) -> None:
    assert select.merge_base(committed) is None


def test_a_repo_test_in_a_subfolder_is_selected_like_any_other(keyed: Path) -> None:
    (keyed / "tests" / "sub").mkdir()
    (keyed / "tests" / "sub" / "test_deep.py").write_text("")
    ran = _ran(keyed, ["ci.yaml"])
    assert "sub/test_deep.py" in ran


def test_a_changed_helper_no_key_names_runs_every_repo_test(keyed: Path) -> None:
    (keyed / "tests" / "newhelper.py").write_text("")
    assert affected.affected(keyed, ["tests/newhelper.py"]) == [
        "tests",
        *[p for p in affected.affected(keyed, []) if p.startswith("packages")],
    ]


def test_a_changed_helper_a_star_key_names_runs_the_keyed_tests_only(keyed: Path) -> None:
    assert "tests" not in affected.affected(keyed, ["tests/helper.py"])


def test_a_leading_glob_reads_pattern_does_not_walk_the_virtualenv_or_git(repo: Path) -> None:
    (repo / ".venv" / "lib").mkdir(parents=True)
    (repo / ".venv" / "lib" / "x.toml").write_text("")
    (repo / ".git").mkdir()
    (repo / ".git" / "y.toml").write_text("")
    (repo / "a.toml").write_text("")
    rules = Rules(reads={"*.toml": ("base",)})
    found = rules.read_files(repo, "base")
    assert "a.toml" in found
    assert not [f for f in found if f.startswith((".venv", ".git"))]


def _worktree_of_files(repo: Path) -> None:
    nested = repo / ".claude" / "worktrees" / "x" / "deep"
    nested.mkdir(parents=True)
    for i in range(50):
        (nested / f"f{i}.toml").write_text("")
    (repo / "a.toml").write_text("")


def test_a_reads_pattern_never_scans_a_claude_session_worktree_in_a_git_repo(repo: Path) -> None:
    subprocess.run(["git", "init", "-q"], cwd=repo, check=True)
    (repo / ".gitignore").write_text(".claude/\n")
    _worktree_of_files(repo)
    with mock.patch("os.scandir", side_effect=AssertionError("walked the filesystem")):
        found = Rules(reads={"*.toml": ("base",)}).read_files(repo, "base")
    assert "a.toml" in found
    assert not [f for f in found if f.startswith(".claude")]


def test_a_reads_pattern_outside_git_skips_the_claude_folder(repo: Path) -> None:
    _worktree_of_files(repo)
    found = Rules(reads={"*.toml": ("base",)}).read_files(repo, "base")
    assert "a.toml" in found
    assert not [f for f in found if f.startswith(".claude")]


def test_a_suites_key_in_a_git_repo_opens_no_package_file(committed: Path, monkeypatch: pytest.MonkeyPatch) -> None:

    def boom(*_a: object) -> None:
        message = "a package file was read"
        raise AssertionError(message)

    monkeypatch.setattr(select, "_hash_tree", boom)
    paths = ["packages/base/tests", "packages/middle/tests", "packages/top/tests"]
    before = _plan(committed, paths)
    (committed / "packages" / "base" / "mod.py").write_text("x = 1\n")
    after = _plan(committed, paths)
    assert after["packages/base/tests"] != before["packages/base/tests"]
    assert after["packages/top/tests"] != before["packages/top/tests"]
    assert after["packages/middle/tests"] != before["packages/middle/tests"]


def test_the_key_is_the_same_in_a_second_planning_of_an_unchanged_tree(committed: Path) -> None:
    paths = ["packages/base/tests", "packages/leaf/tests"]
    assert _plan(committed, paths) == _plan(committed, paths)


def test_an_edit_to_a_package_outside_the_closure_leaves_the_key(committed: Path) -> None:
    before = _plan(committed, ["packages/base/tests"])
    (committed / "packages" / "leaf" / "mod.py").write_text("x = 1\n")
    assert _plan(committed, ["packages/base/tests"]) == before


def test_the_explain_line_caps_the_file_list() -> None:
    from gate_runner_python.cli import explain_line  # noqa: PLC0415

    assert explain_line([]) == "affected: 0 changed file(s): -"
    assert explain_line(["a", "b"]) == "affected: 2 changed file(s): a b"
    line = explain_line([f"packages/p/f{i}.py" for i in range(400)])
    assert line.endswith("f4.py (+395 more)")
    assert len(line) < 200


def test_a_path_no_rule_maps_is_named_as_the_one_that_widens_the_selection(repo: Path) -> None:
    assert affected.wideners(repo, ["packages/leaf/src/x.py"]) == []
    assert affected.wideners(repo, ["stray.md"]) == ["stray.md"]
    assert affected.wideners(repo, ["stray.md", "other.txt"]) == ["stray.md", "other.txt"]


@pytest.mark.parametrize(
    ("paths", "exported"),
    [
        (["packages/middle/tests"], ["base", "middle"]),
        (["packages/leaf/tests", "tests/test_arch.py"], ["leaf"]),
        (["tests/test_arch.py"], []),
    ],
)
def test_the_plan_resolves_only_the_packages_its_keys_are_made_of(committed: Path, paths: list[str], exported: list[str]) -> None:
    asked: list[str] = []

    def recording(repo: Path, packages: list[str]) -> dict[str, str]:
        asked.extend(packages)
        return pins_exporter(repo, packages)

    planned = dict(affected.plan(committed, paths, recording, os.environ))

    assert asked == exported
    graph = affected.workspace(committed)[0]
    everything = pins_exporter(committed, sorted(graph))
    for path, key in planned.items():
        if path.startswith("packages/"):
            assert key == select.fingerprint(committed, graph, path.split("/")[1], everything, Rules.load(committed), env=os.environ)


@pytest.mark.parametrize("path", ["packages/base/README.md", "packages/base/CHANGELOG.md", "packages/base/changes/new.md"])
def test_a_packages_own_readme_or_changelog_selects_no_suite(repo: Path, path: str) -> None:
    assert _pkgs(select.affected(repo, [path])) == set()


@pytest.mark.parametrize(
    "path", ["packages/base/src/base/templates/README.md", "packages/base/tests/CHANGELOG.md", "packages/base/src/base/changes/new.md"]
)
def test_markdown_deeper_in_a_package_still_selects_it_and_its_dependents(repo: Path, path: str) -> None:
    assert _pkgs(select.affected(repo, [path])) == {"base", "middle", "top"}


@pytest.mark.parametrize("rel", ["test_case.py", "conftest.py", "support.py"])
def test_private_test_edits_select_only_the_owner_and_keep_dependent_receipts(repo: Path, rel: str) -> None:
    _write_pins(repo, PINS)
    path = repo / "packages/base/tests" / rel
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text("before")
    paths = [f"packages/{name}/tests" for name in PINS]
    before = dict(affected.plan(repo, paths, pins_exporter))
    path.write_text("after")
    after = dict(affected.plan(repo, paths, pins_exporter))
    assert _pkgs(affected.affected(repo, [path.relative_to(repo).as_posix()])) == {"base"}
    assert {p for p in paths if before[p] != after[p]} == {"packages/base/tests"}


def test_test_data_edits_keep_selecting_dependents_and_invalidating_their_receipts(repo: Path) -> None:
    _write_pins(repo, PINS)
    path = repo / "packages/base/tests/input.json"
    path.write_text("1")
    paths = [f"packages/{name}/tests" for name in PINS]
    before = dict(affected.plan(repo, paths, pins_exporter))
    path.write_text("2")
    after = dict(affected.plan(repo, paths, pins_exporter))
    assert _pkgs(affected.affected(repo, [path.relative_to(repo).as_posix()])) == {"base", "middle", "top"}
    assert {p.split("/")[1] for p in paths if before[p] != after[p]} == {"base", "middle", "top"}


@pytest.mark.parametrize("reader", ["middle", "leaf", "root"])
@pytest.mark.parametrize("chain", [False, True])
def test_imported_test_helpers_select_readers_and_invalidate_their_receipts(repo: Path, reader: str, *, chain: bool) -> None:
    _write_pins(repo, PINS)
    helper = repo / "packages/base/tests/support.py"
    helper.write_text("value = 1\n")
    if chain:
        helper.write_text("from .nested import value\n")
        helper = helper.with_name("nested.py")
        helper.write_text("value = 1\n")
    where = repo / ("conftest.py" if reader == "root" else f"packages/{reader}/tests/test_case.py")
    where.write_text("from packages.base.tests.support import value\n")
    paths = [f"packages/{name}/tests" for name in PINS]
    before = dict(affected.plan(repo, paths, pins_exporter))
    helper.write_text("value = 2\n")
    after = dict(affected.plan(repo, paths, pins_exporter))
    expected = set(PINS) if reader == "root" else {"base", reader} | ({"top"} if reader == "middle" else set())
    assert _pkgs(affected.affected(repo, [helper.relative_to(repo).as_posix()])) == expected
    assert {p.split("/")[1] for p in paths if before[p] != after[p]} == expected


def test_declared_test_data_readers_reach_dependents_and_their_receipts(repo: Path) -> None:
    _write_pins(repo, PINS)
    (repo / "pyproject.toml").write_text(RULES + '[tool.gate-runner.python.reads]\n"packages/base/tests/fixture.json" = ["middle"]\n')
    fixture = repo / "packages/base/tests/fixture.json"
    fixture.write_text("1")
    paths = [f"packages/{name}/tests" for name in PINS]
    before = dict(affected.plan(repo, paths, pins_exporter))
    fixture.write_text("2")
    after = dict(affected.plan(repo, paths, pins_exporter))
    assert _pkgs(affected.affected(repo, [fixture.relative_to(repo).as_posix()])) == {"base", "middle", "top"}
    assert {p.split("/")[1] for p in paths if before[p] != after[p]} == {"base", "middle", "top"}


def test_plugin_test_edits_reach_every_suite_and_invalidate_every_receipt(repo: Path) -> None:
    _write_pins(repo, PINS)
    fixture = repo / "packages/plug/tests/conftest.py"
    fixture.write_text("value = 1\n")
    paths = [f"packages/{name}/tests" for name in PINS]
    before = dict(affected.plan(repo, paths, pins_exporter))
    fixture.write_text("value = 2\n")
    after = dict(affected.plan(repo, paths, pins_exporter))
    assert _pkgs(affected.affected(repo, [fixture.relative_to(repo).as_posix()])) == set(PINS)
    assert all(before[p] != after[p] for p in paths)


def test_snapshot_receipts_exclude_private_tests_and_include_externally_imported_helpers(committed: Path) -> None:
    helper = committed / "packages/base/tests/support.py"
    helper.write_text("value = 1\n")
    paths = [f"packages/{name}/tests" for name in PINS]
    before = _plan(committed, paths)
    helper.write_text("value = 2\n")
    after = _plan(committed, paths)
    assert {p.split("/")[1] for p in paths if before[p] != after[p]} == {"base"}
    (committed / "packages/leaf/tests/test_case.py").write_text("from packages.base.tests.support import value\n")
    before = _plan(committed, paths)
    helper.write_text("value = 3\n")
    after = _plan(committed, paths)
    assert {p.split("/")[1] for p in paths if before[p] != after[p]} == {"base", "leaf"}


def test_a_root_test_importing_a_package_test_helper_is_selected_when_that_helper_changes(repo: Path) -> None:
    (repo / "tests").mkdir()
    (repo / "tests/test_shared.py").write_text("from packages.base.tests.support import value\n")
    (repo / "packages/base/tests/support.py").write_text("value = 1\n")
    (repo / "pyproject.toml").write_text(RULES + '[tool.gate-runner.python.repo-reads]\n"test_shared.py" = ["docs/*"]\n')
    assert "tests/test_shared.py" in affected.affected(repo, ["packages/base/tests/support.py"])


def test_unparseable_python_fixtures_keep_selection_conservative(repo: Path) -> None:
    (repo / "packages/leaf/tests/invalid_fixture.py").write_text("def broken(")
    assert _pkgs(affected.affected(repo, ["packages/base/tests/test_case.py"])) == set(PINS)


@pytest.mark.parametrize("nested", [False, True])
def test_workspace_members_select_dependents_from_git_paths(tmp_path: Path, *, nested: bool) -> None:
    (tmp_path / ".git").mkdir()
    root = tmp_path / "python" if nested else tmp_path
    root.mkdir(exist_ok=True)
    members = "*" if nested else "components/*"
    (root / "pyproject.toml").write_text(f'[tool.uv.workspace]\nmembers = ["{members}"]\n')
    prefix = "" if nested else "components/"
    for name, deps in (("base", ""), ("app", '"base"'), ("other", "")):
        directory = root / prefix / name
        (directory / "tests").mkdir(parents=True)
        (directory / "pyproject.toml").write_text(f'[project]\nname = "{name}"\ndependencies = [{deps}]\n')
    changed = (root / prefix / "base/src/base.py").relative_to(tmp_path).as_posix()
    assert affected.affected(root, [changed]) == [f"{prefix}app/tests", f"{prefix}base/tests"]
    assert set(affected.everything(root)) == {f"{prefix}{name}/tests" for name in ("base", "app", "other")}
    keys = affected.plan(root, [f"{prefix}app/tests"], exporter=lambda _, names: dict.fromkeys(names, "lock"))
    before = keys[0][1]
    (root / prefix / "base" / "source.py").write_text("changed")
    assert affected.plan(root, [f"{prefix}app/tests"], exporter=lambda _, names: dict.fromkeys(names, "lock"))[0][1] != before
    (root / prefix / "base/tests/shared.py").write_text("VALUE = 1\n")
    (root / prefix / "app/tests/test_reader.py").write_text(f'from pathlib import Path\nPath("{prefix}base/tests/shared.py")\n')
    shared = (root / prefix / "base/tests/shared.py").relative_to(tmp_path).as_posix()
    assert affected.affected(root, [shared]) == [f"{prefix}app/tests", f"{prefix}base/tests"]
    private = (root / prefix / "app/tests/test_reader.py").relative_to(tmp_path).as_posix()
    assert affected.affected(root, [private]) == [f"{prefix}app/tests"]


@pytest.mark.parametrize(
    "reference",
    [
        "from packages.base.tests.test_case import value",
        'path = "packages/base/tests/test_case.py"',
        'path = "packages/*/tests/*.py"',
    ],
)
def test_root_test_references_select_the_root_test_without_selecting_package_readers(repo: Path, reference: str) -> None:
    (repo / "tests").mkdir()
    (repo / "tests/test_shared.py").write_text(reference)
    (repo / "tests/test_other.py").write_text("")
    (repo / "packages/base/tests/test_case.py").write_text("value = 1\n")
    (repo / "pyproject.toml").write_text(
        RULES + '[tool.gate-runner.python.repo-reads]\n"test_shared.py" = ["docs/*"]\n"test_other.py" = ["docs/*"]\n'
    )
    changed = ["packages/base/tests/test_case.py"]
    assert affected.affected_packages(repo, changed) == {"base"}
    assert [p for p in affected.affected(repo, changed) if p.startswith("tests/")] == ["tests/test_shared.py"]


@pytest.mark.parametrize(
    "suffix",
    [
        pytest.param("*.py", id="rest-143-1"),
        pytest.param("test_?.py", id="rest-143-3"),
        pytest.param("test_[ab].py", id="rest-143-5"),
    ],
)
def test_source_globs_do_not_create_package_test_readers(repo: Path, suffix: str) -> None:
    source = repo / "packages/leaf/src/leaf/scan.py"
    source.parent.mkdir(parents=True)
    pattern = f"packages/base/tests/{suffix}"
    source.write_text(f"path = {pattern!r}\n")
    (repo / "packages/base/tests/test_a.py").write_text("")
    assert affected.affected_packages(repo, ["packages/base/tests/test_a.py"]) == {"base"}


@pytest.mark.parametrize(
    "reference",
    [
        "from packages.base.tests.test_case import value",
        'path = "packages/base/tests/test_case.py"',
        'path = "packages/base/tests/test_*.py"',
    ],
)
def test_package_tests_keep_import_literal_and_glob_readers(repo: Path, reference: str) -> None:
    (repo / "packages/leaf/tests/test_reader.py").write_text(reference)
    (repo / "packages/base/tests/test_case.py").write_text("value = 1\n")
    assert affected.affected_packages(repo, ["packages/base/tests/test_case.py"]) == {"base", "leaf"}


@pytest.mark.parametrize("reader", ["conftest.py", "tests/shared.py", "packages/leaf/src/leaf/read.py"])
@pytest.mark.parametrize("reference", ["from packages.base.tests.test_case import value", 'path = "packages/base/tests/test_case.py"'])
def test_shared_helpers_and_concrete_source_references_keep_package_readers(repo: Path, reader: str, reference: str) -> None:
    source = repo / reader
    source.parent.mkdir(parents=True, exist_ok=True)
    source.write_text(reference)
    (repo / "packages/base/tests/test_case.py").write_text("value = 1\n")
    assert affected.affected_packages(repo, ["packages/base/tests/test_case.py"]) == {"base", "middle", "top", "leaf", "plug"}


@pytest.mark.parametrize("pattern", ["base/tests/*.py", "*/tests/*.py", "base/tests/test_[ab].py"])
def test_source_globs_in_a_flat_workspace_do_not_create_package_test_readers(tmp_path: Path, pattern: str) -> None:
    (tmp_path / ".git").mkdir()
    root = tmp_path / "python"
    for name in ("base", "leaf"):
        (root / name / "tests").mkdir(parents=True)
        (root / name / "src" / name).mkdir(parents=True)
        (root / name / "pyproject.toml").write_text(f'[project]\nname = "{name}"\ndependencies = []\n')
    (root / "pyproject.toml").write_text('[tool.uv.workspace]\nmembers = ["*"]\n')
    (root / "leaf/src/leaf/scan.py").write_text(f"path = {pattern!r}\n")
    (root / "base/tests/test_a.py").write_text("")
    assert affected.affected_packages(root, ["python/base/tests/test_a.py"]) == {"base"}
