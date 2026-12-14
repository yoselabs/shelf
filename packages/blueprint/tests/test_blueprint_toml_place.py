"""Where the repo's `blueprint.toml` lives: `.config/` first, then `docs/blueprint/`, then the root (shelf-y1cx, ADR 0035)."""

from __future__ import annotations

import errno
from datetime import date
from typing import TYPE_CHECKING

import pytest
from blueprint import init, render
from blueprint.concerns.layout.blueprint_toml import judge
from blueprint.model import Context, Verdict
from blueprint.profile import detect, load_state
from blueprint.runner import run

if TYPE_CHECKING:
    from pathlib import Path

    from blueprint.testing import Repo

_ROW = "layout.blueprint-toml-in-config"
_TODAY = date(2026, 12, 1)
_SETTINGS = "[settings]\nclean-clone-seconds = 60\n"


def _row(repo: Repo):
    repo.write("pyproject.toml", '[project]\nname = "app"\nversion = "0"\nrequires-python = ">=3.12"\n')
    repo.write("uv.lock", "version = 1\n")
    repo.write("src/app/__init__.py", "")
    repo.write("tests/test_app.py", "")
    return {r.id: r for r in run(repo.root, concern="layout", env=repo.env, today=_TODAY).rows}[_ROW]


def test_the_config_folder_file_is_read(repo: Repo) -> None:
    repo.write(".config/blueprint.toml", _SETTINGS)
    state = load_state(repo.root, _TODAY)
    assert state.settings.clean_clone_seconds == 60
    assert state.problems == ()


def test_the_docs_folder_file_is_still_read(repo: Repo) -> None:
    repo.write("docs/blueprint/blueprint.toml", _SETTINGS)
    assert load_state(repo.root, _TODAY).settings.clean_clone_seconds == 60


def test_the_root_file_is_still_read(repo: Repo) -> None:
    repo.write("blueprint.toml", _SETTINGS)
    assert load_state(repo.root, _TODAY).settings.clean_clone_seconds == 60


def test_two_places_is_a_problem_that_names_the_move_to_config(repo: Repo) -> None:
    repo.write(".config/blueprint.toml", "")
    repo.write("docs/blueprint/blueprint.toml", "")
    problems = load_state(repo.root, _TODAY).problems
    assert any("merge docs/blueprint/blueprint.toml into .config/blueprint.toml" in p for p in problems), problems


def test_root_and_config_together_is_a_problem(repo: Repo) -> None:
    repo.write(".config/blueprint.toml", "")
    repo.write("blueprint.toml", "")
    assert any("blueprint.toml" in p and "both exist" in p for p in load_state(repo.root, _TODAY).problems)


def test_a_waiver_in_the_config_file_is_judged(repo: Repo) -> None:
    repo.write(
        ".config/blueprint.toml",
        '[[tool.blueprint.waivers]]\nid = "scratch.red"\nreason = "r"\nsince = "2026-12-01"\nuntil = "2026-12-31"\n',
    )
    assert [w.id for w in load_state(repo.root, _TODAY).waivers] == ["scratch.red"]


def test_a_repo_with_the_file_in_config_passes_the_row(repo: Repo) -> None:
    repo.write(".config/blueprint.toml", "")
    assert _row(repo).verdict is Verdict.PASSING


def test_a_repo_without_the_file_passes_the_row(repo: Repo) -> None:
    assert _row(repo).verdict is Verdict.PASSING


def test_a_root_file_fails_the_row_with_the_move(repo: Repo) -> None:
    repo.write("blueprint.toml", "")
    row = _row(repo)
    assert row.verdict is Verdict.FAILING
    assert "git mv blueprint.toml .config/blueprint.toml" in row.remediation


@pytest.fixture(params=["blueprint.toml", "docs/blueprint/blueprint.toml", ".config/blueprint.toml", "conflict", "malformed"])
def state_location(tmp_path: Path, request: pytest.FixtureRequest) -> tuple[Path, str]:
    location = str(request.param)
    paths = (
        ["blueprint.toml", "docs/blueprint/blueprint.toml"]
        if location == "conflict"
        else ["docs/blueprint/blueprint.toml" if location == "malformed" else location]
    )
    for name in paths:
        path = tmp_path / name
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text("[broken" if location == "malformed" else _SETTINGS)
    return tmp_path, location


def test_config_layout_reports_each_legacy_move_and_reads_single_state(state_location: tuple[Path, str]) -> None:
    root, location = state_location
    state = load_state(root, _TODAY)
    if location in {"conflict", "malformed"}:
        assert state.problems
        return
    assert state.settings.clean_clone_seconds == 60
    row = judge(Context(repo=root, profile=detect(root, state), env={}))
    if location == ".config/blueprint.toml":
        assert row.verdict is Verdict.PASSING
    else:
        # ADR 0018 (2026-11-28): the pin enforces new rows; warn-until-audit was removed.
        assert row.verdict is Verdict.FAILING
        assert f"git mv {location} .config/blueprint.toml" in row.remediation


def _snapshot(root: Path) -> dict[str, tuple[bytes, int]]:
    return {p.relative_to(root).as_posix(): (p.read_bytes(), p.stat().st_mtime_ns) for p in root.rglob("*") if p.is_file()}


def test_init_config_conflicts_abort_before_any_write(state_location: tuple[Path, str], capsys: pytest.CaptureFixture[str]) -> None:
    root, location = state_location
    if location not in {"conflict", "malformed"}:
        return
    (root / "pyproject.toml").write_text('[project]\nname = "app"\nversion = "0"\nrequires-python = ">=3.12"\n')
    before = _snapshot(root)
    assert init.run(root, hooks=False, beads=False, env={"PATH": ""}) == 2
    error = capsys.readouterr().err
    assert "state conflict" in error
    assert ("both exist" if location == "conflict" else "not valid TOML") in error
    assert _snapshot(root) == before


@pytest.mark.parametrize("location", ["blueprint.toml", "docs/blueprint/blueprint.toml", ".config/blueprint.toml"])
def test_init_moves_only_legacy_config_losslessly_and_second_run_writes_nothing(
    tmp_path: Path, location: str, capsys: pytest.CaptureFixture[str]
) -> None:
    canonical = tmp_path / ".config/blueprint.toml"
    canonical.parent.mkdir()
    content = b'# keep comments and CRLF\r\n[profile]\r\nstacks = ["shell"]\r\n'
    canonical.write_bytes(content)
    env = {"PATH": ""}
    init.run(tmp_path, hooks=False, beads=False, env=env)
    source = tmp_path / location
    if source != canonical:
        source.parent.mkdir(parents=True, exist_ok=True)
        canonical.rename(source)
    before = _snapshot(tmp_path)
    init.run(tmp_path, hooks=False, beads=False, env=env)
    assert canonical.read_bytes() == content
    if source != canonical:
        assert not source.exists()
    expected = dict(before)
    expected[".config/blueprint.toml"] = expected.pop(location)
    assert _snapshot(tmp_path) == expected
    capsys.readouterr()
    init.run(tmp_path, hooks=False, beads=False, env=env)
    output = capsys.readouterr().out
    assert "apply: nothing to write" in output
    assert "BLUEPRINT_PROTECTED_APPROVED=" not in output
    assert _snapshot(tmp_path) == expected


@pytest.mark.parametrize("location", ["blueprint.toml", "docs/blueprint/blueprint.toml"])
def test_init_renders_protected_state_at_its_destination_once(tmp_path: Path, location: str, capsys: pytest.CaptureFixture[str]) -> None:
    # shelf-nbmm.2: the protected table must name the moved state on the first run.
    source = tmp_path / location
    source.parent.mkdir(parents=True, exist_ok=True)
    source.write_text(
        '[profile]\nstacks = ["shell"]\n[[protected]]\npath = "tests/rules.json"\nmay = "own change"\nstop = "other changes"\n'
    )
    assert init.run(tmp_path, hooks=False, beads=False, env={"PATH": ""}) in {0, 1}
    output = capsys.readouterr().out
    assert f"BLUEPRINT_PROTECTED_APPROVED={location},.config/blueprint.toml" in output.splitlines()
    before = _snapshot(tmp_path)
    assert init.run(tmp_path, hooks=False, beads=False, env={"PATH": ""}) in {0, 1}
    output = capsys.readouterr().out
    assert "apply: nothing to write" in output
    assert "BLUEPRINT_PROTECTED_APPROVED=" not in output
    assert _snapshot(tmp_path) == before
    assert not render.drift(tmp_path)
    assert "| `.config/blueprint.toml` |" in (tmp_path / "AGENTS.md").read_text()


def test_init_reports_waiver_problems_without_refusing_valid_state(tmp_path: Path, capsys: pytest.CaptureFixture[str]) -> None:
    # shelf-nbmm.2 B1: semantic audit findings do not make the state unsafe to move or use.
    canonical = tmp_path / ".config/blueprint.toml"
    canonical.parent.mkdir()
    canonical.write_text('[profile]\nstacks = ["shell"]\n')
    (tmp_path / "pyproject.toml").write_text(
        '[[tool.blueprint.waivers]]\nid = "gate.runner"\nreason = "waiting"\nsince = "2000-01-01"\nuntil = "2000-01-02"\n'
    )
    assert load_state(tmp_path).problems
    assert init.run(tmp_path, hooks=False, beads=False, env={"PATH": ""}) in {0, 1}
    captured = capsys.readouterr()
    assert "apply:" in captured.out
    assert "state conflict" not in captured.err
    assert any("expired" in problem for problem in run(tmp_path, env={"PATH": ""}).problems)


@pytest.mark.parametrize("failure", ["outside-config", "rename-error"])
def test_init_refuses_unsafe_state_moves_without_partial_writes(
    tmp_path: Path, failure: str, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    # shelf-nbmm.2 C1: a failed first write cannot escape init or leave setup artifacts.
    root = tmp_path / "repo"
    root.mkdir()
    source = root / "blueprint.toml"
    source.write_text('[profile]\nstacks = ["shell"]\n')
    outside = tmp_path / "outside"
    outside.mkdir()
    if failure == "outside-config":
        (root / ".config").symlink_to(outside, target_is_directory=True)
    else:
        original = type(source).rename

        def rename(path: Path, target: Path) -> Path:
            if path == source:
                raise OSError(errno.EXDEV, "cross-device link")
            return original(path, target)

        monkeypatch.setattr(type(source), "rename", rename)
    before = _snapshot(root)
    paths = set(root.rglob("*"))
    assert init.run(root, hooks=False, beads=False, env={"PATH": ""}) == 2
    error = capsys.readouterr().err
    assert ".config" in error
    assert ("outside" if failure == "outside-config" else "cross-device link") in error
    assert _snapshot(root) == before
    assert set(root.rglob("*")) == paths
    assert not list(outside.iterdir())


@pytest.mark.parametrize("invalid", ["canonical-symlink", "dangling-legacy", "legacy-directory"])
def test_config_layout_refuses_nonregular_state_paths(tmp_path: Path, invalid: str) -> None:
    # shelf-nbmm.2 C2: the audit must not pass state locations that init refuses.
    name = ".config/blueprint.toml" if invalid == "canonical-symlink" else "docs/blueprint/blueprint.toml"
    path = tmp_path / name
    path.parent.mkdir(parents=True)
    if invalid == "legacy-directory":
        path.mkdir()
    else:
        target = tmp_path / "settings.toml"
        if invalid == "canonical-symlink":
            target.write_text('[profile]\nstacks = ["shell"]\n')
        path.symlink_to(target)
    row = judge(Context(repo=tmp_path, profile=detect(tmp_path, load_state(tmp_path)), env={}))
    assert row.verdict is Verdict.FAILING
    assert name in row.evidence


@pytest.mark.parametrize("location", ["blueprint.toml", "docs/blueprint/blueprint.toml"])
@pytest.mark.parametrize("dangling", [False, True])
def test_init_refuses_legacy_state_symlinks_before_writing(
    tmp_path: Path, location: str, dangling: bool, capsys: pytest.CaptureFixture[str]
) -> None:
    # shelf-nbmm.2: moving a relative symlink changes where it resolves.
    source = tmp_path / location
    source.parent.mkdir(parents=True, exist_ok=True)
    if not dangling:
        (source.parent / "settings.toml").write_text('[profile]\nstacks = ["shell"]\n')
    source.symlink_to("settings.toml")
    (tmp_path / "pyproject.toml").write_text('[project]\nname = "app"\n')
    before = _snapshot(tmp_path)
    paths = set(tmp_path.rglob("*"))
    assert init.run(tmp_path, hooks=True, beads=True, env={"PATH": ""}) == 2
    error = capsys.readouterr().err
    assert location in error and "symlink" in error
    assert source.is_symlink() and str(source.readlink()) == "settings.toml"
    assert _snapshot(tmp_path) == before
    assert set(tmp_path.rglob("*")) == paths


@pytest.mark.parametrize("occupied", ["directory", "dangling-symlink"])
def test_init_refuses_an_occupied_state_destination_before_writing(
    tmp_path: Path, occupied: str, capsys: pytest.CaptureFixture[str]
) -> None:
    # shelf-nbmm.2: a destination need not be a regular file to block migration.
    (tmp_path / "blueprint.toml").write_text('[profile]\nstacks = ["shell"]\n')
    target = tmp_path / ".config/blueprint.toml"
    target.parent.mkdir()
    if occupied == "directory":
        target.mkdir()
    else:
        target.symlink_to("missing.toml")
    before = _snapshot(tmp_path)
    paths = set(tmp_path.rglob("*"))
    assert init.run(tmp_path, hooks=True, beads=True, env={"PATH": ""}) == 2
    error = capsys.readouterr().err
    assert "state conflict" in error and ".config/blueprint.toml" in error
    assert _snapshot(tmp_path) == before
    assert set(tmp_path.rglob("*")) == paths


@pytest.mark.parametrize("blocked", [".config", ".config/blueprint/base.just", "legacy-source", "planned-preset", "protected-table"])
def test_init_preflights_every_write_before_moving_state(tmp_path: Path, blocked: str, capsys: pytest.CaptureFixture[str]) -> None:
    # shelf-nbmm.2: neither a blocked move nor a later render failure may leave a partial migration.
    source = tmp_path / "docs/blueprint/blueprint.toml"
    source.parent.mkdir(parents=True)
    source.write_text('[profile]\nstacks = ["shell"]\n')
    target = source.parent if blocked == "legacy-source" else tmp_path / blocked
    if blocked == "protected-table":
        with source.open("a") as handle:
            handle.write('[[protected]]\npath = "tests/rules.json"\nmay = "own change"\nstop = "other changes"\n')
        render.write(tmp_path)
        assert not render.drift(tmp_path)
        target = tmp_path / "AGENTS.md"
    elif blocked == "planned-preset":
        source.write_text('[profile]\nstacks = ["python-uv"]\n')
        (tmp_path / "pyproject.toml").write_text('[project]\nname = "app"\nversion = "0"\n')
        (tmp_path / "uv.lock").write_text("")
        render.write(tmp_path)
        assert not (tmp_path / ".config/blueprint/guards.just").exists()
        target = tmp_path / ".config/blueprint"
    elif blocked != "legacy-source":
        target.parent.mkdir(parents=True, exist_ok=True)
        if blocked == ".config":
            target.mkdir()
        else:
            target.write_text(render.parts(tmp_path, pyproject_text="[tool.blueprint.gate]\nrelease-gate = true\n")[blocked])
    before = _snapshot(tmp_path)
    paths = set(tmp_path.rglob("*"))
    mode = target.stat().st_mode
    target.chmod(0o555 if target.is_dir() else 0o444)
    try:
        assert init.run(tmp_path, hooks=False, beads=False, env={"PATH": ""}) == 2
        error = capsys.readouterr().err
        assert "permission denied" in error
        assert _snapshot(tmp_path) == before
        assert set(tmp_path.rglob("*")) == paths
    finally:
        target.chmod(mode)


def test_init_checks_state_destination_permissions_when_render_is_current(tmp_path: Path, capsys: pytest.CaptureFixture[str]) -> None:
    # shelf-nbmm.2: a move alone needs its own destination preflight, even when render plans no writes.
    canonical = tmp_path / ".config/blueprint.toml"
    canonical.parent.mkdir()
    canonical.write_text('[profile]\nstacks = ["shell"]\n')
    init.run(tmp_path, hooks=False, beads=False, env={"PATH": ""})
    canonical.rename(tmp_path / "blueprint.toml")
    assert not render.drift(tmp_path)
    capsys.readouterr()
    before = _snapshot(tmp_path)
    paths = set(tmp_path.rglob("*"))
    mode = canonical.parent.stat().st_mode
    canonical.parent.chmod(0o555)
    try:
        assert init.run(tmp_path, hooks=False, beads=False, env={"PATH": ""}) == 2
        assert ".config/blueprint.toml: permission denied" in capsys.readouterr().err
        assert _snapshot(tmp_path) == before
        assert set(tmp_path.rglob("*")) == paths
    finally:
        canonical.parent.chmod(mode)
