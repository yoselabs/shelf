from __future__ import annotations

import errno
import fcntl
import io
import json
import os
import stat
import subprocess
import sys
from dataclasses import replace
from pathlib import Path
from typing import TYPE_CHECKING, override

import pytest
from blueprint.model import Profile
from blueprint.tally import Run

from blueprint import plan, shelf_sources, snapshot_patch, upgrade, upgrade_steps

if TYPE_CHECKING:
    from collections.abc import Mapping

    from blueprint.migration import MigrationPlan
    from blueprint.migration_snapshot import Snapshot
    from blueprint.testing import Repo


@pytest.fixture(autouse=True)
def _upgrade_git_environment(monkeypatch: pytest.MonkeyPatch) -> None:
    for name in ("GIT_DIR", "GIT_WORK_TREE", "GIT_INDEX_FILE", "GIT_COMMON_DIR", "GIT_CONFIG_COUNT", "GIT_CONFIG_PARAMETERS"):
        monkeypatch.delenv(name, raising=False)
    monkeypatch.setenv("GIT_CONFIG_GLOBAL", os.devnull)
    monkeypatch.setenv("GIT_CONFIG_SYSTEM", os.devnull)
    monkeypatch.setenv("GIT_CONFIG_NOSYSTEM", "1")
    monkeypatch.setattr(upgrade_steps, "run_process", lambda *args, **kwargs: None)
    monkeypatch.setattr(upgrade_steps.render, "write", lambda repo: [])
    monkeypatch.setattr(upgrade_steps.runner, "run_audit", lambda *args, **kwargs: Run(Profile("library", (), (), (), None), "", (), ()))
    monkeypatch.setattr(upgrade_steps, "convergence_problems", lambda *args: ())


def main(argv: list[str]) -> int:
    words = argv[1:]
    options = {words[i]: words[i + 1] for i, w in enumerate(words) if w in {"--repo", "--approve"} and i + 1 < len(words)}
    return upgrade.command(
        Path(options["--repo"]), options.get("--approve"), as_json="--json" in words, no_git_check="--no-git-check" in words, env=os.environ
    )


def _upgrade_fixture(repo: Path) -> MigrationPlan:
    for folder in (repo, repo / "backend"):
        folder.mkdir(exist_ok=True)
        (folder / "pyproject.toml").write_bytes(
            b'[tool.uv.sources]\r\nany-agent = { git = "https://github.com/yoselabs/shelf", '
            b'subdirectory = "python/any-agent", tag = "blueprint-v0.1" } # held\r\n'
        )
    (repo / "pyproject.toml").chmod(0o640)
    return plan.build(Run(Profile("library", (), (), (), None), "", (), ()), repo=repo, target="blueprint-v1", projects=(".",))


def _upgrade_tree(repo: Path) -> dict[str, bytes]:
    return {p.relative_to(repo).as_posix(): p.read_bytes() for p in repo.rglob("*") if p.is_file()}


@pytest.mark.parametrize("folder", ["checks", ".config/checks"])
def test_node_pin_projects_upgrade_in_place(tmp_path: Path, folder: str) -> None:
    root = tmp_path / folder
    root.mkdir(parents=True)
    manifest = root / "pyproject.toml"
    manifest.write_text(
        '[dependency-groups]\ndev=["blueprint"]\n[tool.uv.sources]\n'
        'blueprint={git="https://github.com/yoselabs/shelf",subdirectory="python/blueprint",tag="blueprint-v0.53.0"}\n'
    )
    proposal = plan.build(Run(Profile("application", ("node",), (), (), None), "", (), ()), repo=tmp_path, target="blueprint-v0.54.0")
    assert proposal.entries
    calls: list[Path] = []

    def process(argv: tuple[str, ...], *, cwd: Path, env: Mapping[str, str]) -> None:
        calls.append(cwd)

    outcome = upgrade.apply(tmp_path, proposal, proposal.digest, no_git_check=True, env={}, process=process)
    assert f"{folder}/pyproject.toml" in outcome.wrote
    assert "blueprint-v0.54.0" in manifest.read_text()
    assert calls == [root, root]
    assert not (tmp_path / ("checks" if folder.startswith(".") else ".config/checks")).exists()


def test_upgrade_applies_exact_snapshot_patch_and_preserves_mode(tmp_path: Path) -> None:
    proposal = _upgrade_fixture(tmp_path)
    expected = {
        filename: snapshot_patch.patch(
            data.decode(), snapshot_patch.edits_from_entries([e for e in proposal.entries if e.file == filename])
        ).encode()
        for filename, data in proposal.file_snapshots
    }
    outcome = upgrade.apply(tmp_path, proposal, proposal.digest, no_git_check=True, env={})
    assert outcome.wrote == tuple(sorted(expected))
    assert _upgrade_tree(tmp_path) == expected
    assert stat.S_IMODE((tmp_path / "pyproject.toml").stat().st_mode) == 0o640


@pytest.mark.parametrize("cause", ["stale", "edited", "blocked", "rename"])
def test_upgrade_refuses_entire_invalid_patch(tmp_path: Path, cause: str) -> None:
    proposal = _upgrade_fixture(tmp_path)
    digest = proposal.digest
    if cause == "edited":
        path = tmp_path / "pyproject.toml"
        path.write_bytes(path.read_bytes() + b"# edited\n")
    elif cause in ("blocked", "rename"):
        entry = proposal.entries[0]
        entry = replace(entry, status="blocked") if cause == "blocked" else replace(entry, selector="rename")
        proposal = replace(proposal, entries=(entry, *proposal.entries[1:]))
        digest = proposal.digest
    elif cause == "stale":
        digest = "stale"
    before = _upgrade_tree(tmp_path)
    with pytest.raises(upgrade.PrepareError):
        upgrade.apply(tmp_path, proposal, digest, no_git_check=True, env={})
    assert _upgrade_tree(tmp_path) == before


@pytest.mark.parametrize("failed_write", [1, 2])
def test_upgrade_rolls_back_partial_file_write(tmp_path: Path, monkeypatch: pytest.MonkeyPatch, failed_write: int) -> None:
    proposal = _upgrade_fixture(tmp_path)
    before = _upgrade_tree(tmp_path)
    paths = set(tmp_path.rglob("*"))
    real_write = os.pwrite
    calls: list[int] = []

    def fail_write(descriptor: int, data: bytes, offset: int) -> int:
        calls.append(descriptor)
        if len(calls) == failed_write:
            assert os.fstat(descriptor).st_size > 0
            real_write(descriptor, data[:10], offset)
            message = "injected partial write failure"
            raise OSError(message)
        return real_write(descriptor, data, offset)

    monkeypatch.setattr(os, "pwrite", fail_write)
    with pytest.raises(OSError, match="injected partial write"):
        upgrade.apply(tmp_path, proposal, proposal.digest, no_git_check=True, env={})
    assert _upgrade_tree(tmp_path) == before
    assert set(tmp_path.rglob("*")) == paths


def test_upgrade_rolls_back_fsync_failure(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    proposal = _upgrade_fixture(tmp_path)
    before = _upgrade_tree(tmp_path)
    paths = set(tmp_path.rglob("*"))

    real_fsync = upgrade._upgrade_flush
    calls: list[int] = []

    def fail_fsync(descriptor: int) -> None:
        calls.append(descriptor)
        if len(calls) == 1:
            message = f"injected fsync failure: {descriptor}"
            raise OSError(message)
        real_fsync(descriptor)

    monkeypatch.setattr(upgrade, "_upgrade_flush", fail_fsync)
    with pytest.raises(OSError, match="fsync"):
        upgrade.apply(tmp_path, proposal, proposal.digest, no_git_check=True, env={})
    assert _upgrade_tree(tmp_path) == before
    assert set(tmp_path.rglob("*")) == paths


def test_upgrade_reports_unknown_file_and_continues_restores(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    proposal = _upgrade_fixture(tmp_path)
    monkeypatch.setattr(shelf_sources, "snapshot_tag", lambda: proposal.target)
    before = _upgrade_tree(tmp_path)
    paths = set(tmp_path.rglob("*"))
    real_write = os.pwrite
    calls: list[int] = []

    def fail_apply_and_restore(descriptor: int, data: bytes, offset: int) -> int:
        calls.append(descriptor)
        if len(calls) in (2, 3):
            message = f"injected write failure {len(calls)}"
            raise OSError(message)
        return real_write(descriptor, data, offset)

    monkeypatch.setattr(os, "pwrite", fail_apply_and_restore)
    assert main(["upgrade", "--repo", str(tmp_path), "--approve", proposal.digest, "--no-git-check"]) == 3
    error = capsys.readouterr().err
    assert "injected write failure 2" in error
    assert "injected write failure 3" in error
    assert "unknown state: pyproject.toml" in error
    assert (tmp_path / "backend/pyproject.toml").read_bytes() == before["backend/pyproject.toml"]
    assert len(calls) == 4
    assert set(tmp_path.rglob("*")) == paths


@pytest.mark.parametrize("replacement", ["symlink", "hardlink", "new-inode"])
def test_upgrade_rechecks_destinations_after_prepare(tmp_path: Path, monkeypatch: pytest.MonkeyPatch, replacement: str) -> None:
    proposal = _upgrade_fixture(tmp_path)
    real_prepare = upgrade.migration_apply.prepare_patch

    def replace_after_prepare(repo: Path, value: MigrationPlan, digest: str) -> dict[str, str]:
        patches = real_prepare(repo, value, digest)
        path = repo / "pyproject.toml"
        original = path.read_bytes()
        if replacement == "hardlink":
            os.link(path, repo / "held")
        else:
            path.rename(repo / "held")
            if replacement == "symlink":
                path.symlink_to(repo / "held")
            else:
                path.write_bytes(original)
        return patches

    monkeypatch.setattr(upgrade.migration_apply, "prepare_patch", replace_after_prepare)
    before = _upgrade_tree(tmp_path)
    with pytest.raises(upgrade.PrepareError, match=r"path|hardlink|changed"):
        upgrade.apply(tmp_path, proposal, proposal.digest, no_git_check=True, env={})
    assert (tmp_path / "backend/pyproject.toml").read_bytes() == before["backend/pyproject.toml"]
    assert (tmp_path / "held").read_bytes() == before["pyproject.toml"]
    assert not list(tmp_path.rglob("*.tmp"))


def test_upgrade_cli_approval_replay_and_errors(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    proposal = _upgrade_fixture(tmp_path)
    monkeypatch.setattr(shelf_sources, "snapshot_tag", lambda: proposal.target)

    base = ["upgrade", "--repo", str(tmp_path), "--no-git-check"]
    before = _upgrade_tree(tmp_path)
    assert main(base) == 0
    text = capsys.readouterr().out
    assert proposal.digest in text
    assert f"blueprint apply --repo {tmp_path} --approve" in text
    assert _upgrade_tree(tmp_path) == before
    assert main([*base, "--approve", "stale"]) == 2
    assert "stale" in capsys.readouterr().err
    assert _upgrade_tree(tmp_path) == before
    assert main([*base, "--approve", proposal.digest, "--json"]) == 0
    result = json.loads(capsys.readouterr().out)
    assert result["wrote"] == sorted(before)
    assert result["target"] == proposal.target
    assert result["digest"] == proposal.digest
    assert set(result["timings"]) >= {"lock", "sync", "render", "verify", "total"}
    identities = {p: (p.stat().st_ino, p.stat().st_mtime_ns) for p in tmp_path.rglob("pyproject.toml")}
    assert main(base) == 0
    assert "nothing to upgrade" in capsys.readouterr().out
    assert main([*base, "--json"]) == 0
    assert json.loads(capsys.readouterr().out)["wrote"] == []
    assert main([*base, "--approve", proposal.digest]) == 2
    assert "stale" in capsys.readouterr().err
    empty = plan.build(proposal.run, repo=tmp_path, target=proposal.target, projects=(".",))
    assert main([*base, "--approve", empty.digest]) == 0
    assert "nothing to upgrade" in capsys.readouterr().out
    assert {p: (p.stat().st_ino, p.stat().st_mtime_ns) for p in identities} == identities


@pytest.mark.parametrize("state", ["clean", "dirty", "staged", "untracked"])
@pytest.mark.parametrize("approved", [False, True])
def test_upgrade_requires_head_recovery(
    repo: Repo, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str], state: str, *, approved: bool
) -> None:
    proposal = _upgrade_fixture(repo.root)
    repo.commit()
    if state in ("dirty", "staged"):
        path = repo.root / "pyproject.toml"
        path.write_bytes(path.read_bytes() + b"# uncommitted\n")
        if state == "staged":
            repo.git("add", "pyproject.toml")
    elif state == "untracked":
        member = repo.root / "another"
        member.mkdir()
        (member / "pyproject.toml").write_bytes((repo.root / "pyproject.toml").read_bytes())
    proposal = plan.build(proposal.run, repo=repo.root, target=proposal.target, projects=(".",))
    monkeypatch.setattr(shelf_sources, "snapshot_tag", lambda: proposal.target)
    before = _upgrade_tree(repo.root)
    base = ["upgrade", "--repo", str(repo.root)]
    code = main([*base, "--approve", proposal.digest] if approved else base)
    if state == "clean":
        assert code == 0
        assert ("wrote" if approved else "--approve") in capsys.readouterr().out
    else:
        assert code == 2
        assert "git HEAD" in capsys.readouterr().err
        assert _upgrade_tree(repo.root) == before


def test_upgrade_requires_git_unless_explicitly_unsafe(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    proposal = _upgrade_fixture(tmp_path)
    monkeypatch.setattr(shelf_sources, "snapshot_tag", lambda: proposal.target)
    before = _upgrade_tree(tmp_path)
    base = ["upgrade", "--repo", str(tmp_path), "--approve", proposal.digest]
    assert main(base) == 2
    assert "not a git repository: cannot guarantee recovery" in capsys.readouterr().err
    assert _upgrade_tree(tmp_path) == before
    assert main([*base, "--no-git-check"]) == 0


@pytest.mark.parametrize("platform", ["darwin", "linux"])
def test_upgrade_flushes_for_platform(tmp_path: Path, monkeypatch: pytest.MonkeyPatch, platform: str) -> None:
    proposal = _upgrade_fixture(tmp_path)
    full: list[int] = []
    ordinary: list[int] = []
    full_fsync = 51
    if platform == "darwin":
        monkeypatch.setattr(fcntl, "F_FULLFSYNC", full_fsync, raising=False)
    else:
        monkeypatch.delattr(fcntl, "F_FULLFSYNC", raising=False)
    monkeypatch.setattr(os, "fsync", ordinary.append)

    def full_flush(descriptor: int, operation: int) -> int:
        assert operation == full_fsync
        full.append(descriptor)
        return 0

    monkeypatch.setattr(fcntl, "fcntl", full_flush)
    upgrade.apply(tmp_path, proposal, proposal.digest, no_git_check=True, env={})
    assert len(full) == (2 if platform == "darwin" else 0)
    assert len(ordinary) == (0 if platform == "darwin" else 2)


@pytest.mark.parametrize("moment", ["before-first", "after-first"])
def test_upgrade_reverifies_original_bytes_before_each_write(tmp_path: Path, monkeypatch: pytest.MonkeyPatch, moment: str) -> None:
    proposal = _upgrade_fixture(tmp_path)
    before = _upgrade_tree(tmp_path)
    paths = set(tmp_path.rglob("*"))
    real_snapshot = upgrade.read_snapshot
    real_pwrite = os.pwrite
    reads: list[str] = []
    changed = tmp_path / ("backend/pyproject.toml" if moment == "before-first" else "pyproject.toml")
    original_inode = changed.stat().st_ino
    edited = changed.read_bytes() + b"# concurrent edit\n"

    def edit_after_preflight(repo: Path, filename: str) -> Snapshot:
        snapshot = real_snapshot(repo, filename)
        reads.append(filename)
        if len(reads) == 4 and moment == "before-first":
            changed.write_bytes(edited)
        return snapshot

    def edit_after_first_write(descriptor: int, data: bytes, offset: int) -> int:
        count = real_pwrite(descriptor, data, offset)
        if moment == "after-first" and changed.read_bytes() != edited:
            changed.write_bytes(edited)
        return count

    monkeypatch.setattr(upgrade, "read_snapshot", edit_after_preflight)
    monkeypatch.setattr(os, "pwrite", edit_after_first_write)
    with pytest.raises(upgrade.PrepareError, match="changed"):
        upgrade.apply(tmp_path, proposal, proposal.digest, no_git_check=True, env={})
    assert changed.stat().st_ino == original_inode
    assert changed.read_bytes() == edited
    other = "pyproject.toml" if moment == "before-first" else "backend/pyproject.toml"
    assert (tmp_path / other).read_bytes() == before[other]
    assert set(tmp_path.rglob("*")) == paths


@pytest.mark.parametrize("kind", ["informational", "blocked", "unsupported"])
def test_upgrade_preview_never_offers_unusable_approval(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str], kind: str
) -> None:
    proposal = _upgrade_fixture(tmp_path)
    entry = proposal.entries[0]
    if kind == "informational":
        proposal = replace(proposal, entries=(proposal.entries[-1],))
    elif kind == "blocked":
        proposal = replace(proposal, entries=(replace(entry, status="blocked", reason="held owner decision"),))
    else:
        proposal = replace(proposal, entries=(replace(entry, selector="rename"),))
    monkeypatch.setattr(plan, "build", lambda *args, **kwargs: proposal)
    before = _upgrade_tree(tmp_path)
    assert main(["upgrade", "--repo", str(tmp_path)]) == (0 if kind == "informational" else 2)
    captured = capsys.readouterr()
    assert "--approve" not in captured.out
    assert ("nothing to upgrade" in captured.out) if kind == "informational" else (kind in captured.err)
    assert _upgrade_tree(tmp_path) == before


def test_upgrade_broken_stdout_after_success_stays_success(tmp_path: Path) -> None:
    proposal = _upgrade_fixture(tmp_path)
    script = (
        "import os\nimport sys\nfrom pathlib import Path\nfrom blueprint import shelf_sources, upgrade, upgrade_steps\n"
        "from blueprint.model import Profile\nfrom blueprint.runner import Run\n"
        "upgrade_steps.run_process = lambda *args, **kwargs: None\n"
        "upgrade_steps.runner.run_audit = lambda *args, **kwargs: Run(Profile('library', (), (), (), None), '', (), ())\n"
        f"shelf_sources.snapshot_tag = lambda: {proposal.target!r}\n"
        f"sys.exit(upgrade.command(Path({str(tmp_path)!r}), {proposal.digest!r}, as_json=False, no_git_check=True, env=os.environ))\n"
    )
    read_end, write_end = os.pipe()
    os.close(read_end)
    try:
        result = subprocess.run([sys.executable, "-c", script], stdout=write_end, stderr=subprocess.PIPE, check=False, timeout=30)
    finally:
        os.close(write_end)
    assert result.returncode == 0, result.stderr.decode()
    assert b"output unavailable after success" in result.stderr
    assert b"Exception ignored" not in result.stderr
    assert b"blueprint-v1" in (tmp_path / "pyproject.toml").read_bytes()


def test_upgrade_locates_and_limits_nested_project(repo: Repo, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]) -> None:
    proposal = _upgrade_fixture(repo.root)
    (repo.root / "pyproject.toml").write_bytes(b'[project]\nname = "root"\nversion = "0"\n')
    repo.commit()
    monkeypatch.setattr(shelf_sources, "snapshot_tag", lambda: proposal.target)
    before = (repo.root / "pyproject.toml").read_bytes()
    base = ["upgrade", "--repo", str(repo.root / "backend"), "--json"]
    assert main(base) == 0
    preview = json.loads(capsys.readouterr().out)
    scoped = plan.build(proposal.run, repo=repo.root, target=proposal.target, projects=("backend",))
    assert preview["digest"] == scoped.digest
    assert main([*base, "--approve", preview["digest"]]) == 0
    assert json.loads(capsys.readouterr().out)["wrote"] == ["backend/pyproject.toml"]
    assert (repo.root / "pyproject.toml").read_bytes() == before


@pytest.mark.parametrize("target", ["blueprint-v1", "blueprint-v123456789"])
def test_upgrade_short_writes_finish_before_shortening(tmp_path: Path, monkeypatch: pytest.MonkeyPatch, target: str) -> None:
    proposal = _upgrade_fixture(tmp_path)
    proposal = plan.build(proposal.run, repo=tmp_path, target=target, projects=(".",))
    before = _upgrade_tree(tmp_path)
    real_pwrite = os.pwrite
    real_truncate = os.ftruncate
    written: dict[int, int] = {}

    def short_write(descriptor: int, data: bytes, offset: int) -> int:
        assert os.fstat(descriptor).st_size > 0
        assert offset == written.get(descriptor, 0)
        count = real_pwrite(descriptor, data[:5], offset)
        written[descriptor] = offset + count
        return count

    def shorten_after_write(descriptor: int, length: int) -> None:
        assert length == written[descriptor]
        assert length > 0
        real_truncate(descriptor, length)

    monkeypatch.setattr(os, "pwrite", short_write)
    monkeypatch.setattr(os, "ftruncate", shorten_after_write)
    upgrade.apply(tmp_path, proposal, proposal.digest, no_git_check=True, env={})
    assert _upgrade_tree(tmp_path) == {filename: data.replace(b"blueprint-v0.1", target.encode()) for filename, data in before.items()}


@pytest.mark.parametrize("tag", ["h", "S", "s"])
@pytest.mark.parametrize("approved", [False, True])
def test_upgrade_refuses_hidden_index_changes(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str], tag: str, *, approved: bool
) -> None:
    proposal = _upgrade_fixture(tmp_path)
    monkeypatch.setattr(shelf_sources, "snapshot_tag", lambda: proposal.target)
    before = _upgrade_tree(tmp_path)

    def git(args: list[str], **kwargs: object) -> subprocess.CompletedProcess[str]:
        environment = kwargs["env"]
        assert isinstance(environment, dict)
        assert not any(
            key in environment for key in ("GIT_CONFIG_PARAMETERS", "GIT_CONFIG_COUNT", "GIT_CONFIG_KEY_0", "GIT_CONFIG_VALUE_0")
        )
        output = f"{tmp_path}\n" if "rev-parse" in args else ""
        if "status" in args or "ls-files" in args:
            assert "core.fsmonitor=false" in args
        if "ls-files" in args:
            assert "-v" in args
            assert "-z" in args
            output = f"H backend/pyproject.toml\0{tag} pyproject.toml\0"
        return subprocess.CompletedProcess(args, 0, output, "")

    monkeypatch.setattr(upgrade.subprocess, "run", git)
    monkeypatch.setenv("GIT_CONFIG_PARAMETERS", "'status.showUntrackedFiles'='no'")
    monkeypatch.setenv("GIT_CONFIG_COUNT", "1")
    monkeypatch.setenv("GIT_CONFIG_KEY_0", "core.ignoreStat")
    monkeypatch.setenv("GIT_CONFIG_VALUE_0", "true")
    base = ["upgrade", "--repo", str(tmp_path)]
    assert main([*base, "--approve", proposal.digest] if approved else base) == 2
    captured = capsys.readouterr()
    assert "git HEAD" in captured.err
    assert "--approve" not in captured.out
    assert _upgrade_tree(tmp_path) == before


@pytest.mark.parametrize("failure", [errno.ENOTSUP, errno.EINVAL, errno.ENOTTY, errno.EIO])
def test_upgrade_fullfsync_unsupported_falls_back_but_io_failure_rolls_back(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, failure: int
) -> None:
    proposal = _upgrade_fixture(tmp_path)
    before = _upgrade_tree(tmp_path)
    ordinary: list[int] = []
    monkeypatch.setattr(fcntl, "F_FULLFSYNC", 51, raising=False)
    monkeypatch.setattr(os, "fsync", ordinary.append)
    calls = 0

    def unsupported(descriptor: int, operation: int) -> int:
        nonlocal calls
        calls += 1
        if failure != errno.EIO or calls == 1:
            raise OSError(failure, "injected fullfsync failure")
        return 0

    monkeypatch.setattr(fcntl, "fcntl", unsupported)
    if failure == errno.EIO:
        with pytest.raises(OSError, match="injected fullfsync failure"):
            upgrade.apply(tmp_path, proposal, proposal.digest, no_git_check=True, env={})
        assert _upgrade_tree(tmp_path) == before
        assert not ordinary
    else:
        assert upgrade.apply(tmp_path, proposal, proposal.digest, no_git_check=True, env={}).wrote
        assert len(ordinary) == 2


@pytest.mark.parametrize("restore_fails", [False, True])
def test_upgrade_interrupt_restores_or_reports_unknown_state(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str], *, restore_fails: bool
) -> None:
    proposal = _upgrade_fixture(tmp_path)
    before = _upgrade_tree(tmp_path)
    monkeypatch.setattr(shelf_sources, "snapshot_tag", lambda: proposal.target)
    real_write = os.pwrite
    calls = 0

    def interrupt_and_fail(descriptor: int, data: bytes, offset: int) -> int:
        nonlocal calls
        calls += 1
        if calls == 2:
            raise KeyboardInterrupt
        if calls == 3 and restore_fails:
            message = "injected restore failure"
            raise OSError(message)
        return real_write(descriptor, data, offset)

    monkeypatch.setattr(os, "pwrite", interrupt_and_fail)
    args = ["upgrade", "--repo", str(tmp_path), "--approve", proposal.digest, "--no-git-check"]
    if restore_fails:
        assert main(args) == 3
        error = capsys.readouterr().err
        assert "unknown state: pyproject.toml" in error
        assert "KeyboardInterrupt" in error
        assert "injected restore failure" in error
    else:
        with pytest.raises(KeyboardInterrupt):
            main(args)
        assert _upgrade_tree(tmp_path) == before
    assert (tmp_path / "backend/pyproject.toml").read_bytes() == before["backend/pyproject.toml"]
    assert calls == 4


def test_second_interrupt_during_restore_still_restores_the_rest_and_names_the_unknown_file(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    proposal = _upgrade_fixture(tmp_path)
    before = _upgrade_tree(tmp_path)
    monkeypatch.setattr(shelf_sources, "snapshot_tag", lambda: proposal.target)
    real_write = os.pwrite
    calls = 0

    def interrupt_twice(descriptor: int, data: bytes, offset: int) -> int:
        nonlocal calls
        calls += 1
        if calls in (2, 3):
            raise KeyboardInterrupt
        return real_write(descriptor, data, offset)

    monkeypatch.setattr(os, "pwrite", interrupt_twice)
    assert main(["upgrade", "--repo", str(tmp_path), "--approve", proposal.digest, "--no-git-check"]) == 3
    assert "unknown state: pyproject.toml" in capsys.readouterr().err
    assert (tmp_path / "backend/pyproject.toml").read_bytes() == before["backend/pyproject.toml"]
    assert calls == 4


class _ClosedStream(io.StringIO):
    @override
    def write(self, text: str, /) -> int:
        raise self.error

    def __init__(self, error: BaseException) -> None:
        super().__init__()
        self.error = error


@pytest.mark.parametrize("error", [OSError(errno.EIO, "injected EIO"), ValueError("I/O operation on closed file")])
def test_upgrade_unwritable_stdout_and_stderr_after_success_stay_success(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, error: Exception
) -> None:
    proposal = _upgrade_fixture(tmp_path)
    monkeypatch.setattr(shelf_sources, "snapshot_tag", lambda: proposal.target)
    monkeypatch.setattr(sys, "stdout", _ClosedStream(error))
    monkeypatch.setattr(sys, "stderr", _ClosedStream(error))
    assert main(["upgrade", "--repo", str(tmp_path), "--approve", proposal.digest, "--no-git-check"]) == 0
    assert b"blueprint-v1" in (tmp_path / "pyproject.toml").read_bytes()


@pytest.mark.parametrize("approved", [False, True])
def test_upgrade_rejects_unsupported_informational_entries(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str], *, approved: bool
) -> None:
    proposal = _upgrade_fixture(tmp_path)
    proposal = replace(proposal, entries=(replace(proposal.entries[0], status="informational"),))
    monkeypatch.setattr(plan, "build", lambda *args, **kwargs: proposal)
    before = _upgrade_tree(tmp_path)
    base = ["upgrade", "--repo", str(tmp_path), "--no-git-check"]
    assert main([*base, "--approve", proposal.digest] if approved else base) == 2
    assert "unsupported" in capsys.readouterr().err
    assert _upgrade_tree(tmp_path) == before
