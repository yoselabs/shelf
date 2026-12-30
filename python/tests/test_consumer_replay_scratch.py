from __future__ import annotations

import fcntl
import os
import subprocess
import sys
from pathlib import Path

import pytest

from tests.consumer_replay_fixtures import isolate_replay_scratch
from tools.consumer_replay import replay_scratch

_replay_scratch = pytest.fixture(autouse=True)(isolate_replay_scratch)


def test_shared_tests_have_no_conftest() -> None:
    assert not Path(__file__).with_name("conftest.py").exists(), (
        "python/tests/conftest.py collides as tests.conftest with blueprint and any-dev, "
        "breaking combined pytest collection and any-dev's typechecked fixture imports"
    )


@pytest.mark.parametrize("xdg", [False, True])
def test_scratch_uses_the_cache_and_cleans_up_without_changing_child_environment(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, *, xdg: bool
) -> None:
    monkeypatch.delenv("SHELF_REPLAY_SCRATCH")
    monkeypatch.setenv("HOME", str(tmp_path))
    monkeypatch.delenv("XDG_CACHE_HOME", raising=False)
    cache = tmp_path / ".cache"
    if xdg:
        cache = tmp_path / "cache"
        monkeypatch.setenv("XDG_CACHE_HOME", str(cache))
    before = dict(os.environ)
    with replay_scratch.scratch() as folder:
        path = Path(folder)
        assert path.parent == cache / "sr"
        (path / "copy").write_text("data")
        assert dict(os.environ) == before
    assert not path.exists()


def test_sweep_removes_a_killed_runs_copy_but_keeps_live_runs(tmp_path: Path) -> None:
    module = Path(replay_scratch.__file__).parent
    code = (
        "import os, sys; sys.path.insert(0, sys.argv[1]); import replay_scratch; "
        "context = replay_scratch.scratch(); path = context.__enter__(); "
        "print(path, flush=True); os._exit(0)"
    )
    with replay_scratch.scratch() as live:
        child = subprocess.run([sys.executable, "-c", code, str(module)], capture_output=True, text=True, check=True)
        dead = Path(child.stdout.strip())
        assert dead.exists()
        with replay_scratch.scratch() as other:
            assert Path(live).is_dir()
            assert Path(other).is_dir()
            assert not dead.exists()


@pytest.mark.parametrize("marker", [".git", "bare"])
def test_scratch_refuses_a_root_inside_a_repository(tmp_path: Path, monkeypatch: pytest.MonkeyPatch, marker: str) -> None:
    if marker == ".git":
        (tmp_path / marker).write_text("gitdir: elsewhere")
    else:
        (tmp_path / "HEAD").touch()
        (tmp_path / "objects").mkdir()
        (tmp_path / "refs").mkdir()
    monkeypatch.setenv("SHELF_REPLAY_SCRATCH", str(tmp_path / "nested" / "scratch"))
    with pytest.raises(ValueError, match="repository"), replay_scratch.scratch():
        pytest.fail("repository scratch accepted")


def test_override_and_exception_cleanup(tmp_path: Path) -> None:
    message = "interrupted"
    with replay_scratch.scratch() as folder:
        path = Path(folder)
        assert path.parent == tmp_path.with_name(tmp_path.name + "-scratch")
    with pytest.raises(RuntimeError, match="interrupted"), replay_scratch.scratch():
        raise RuntimeError(message)
    assert not path.exists()
    assert not list(path.parent.glob("r-*"))


def test_sweep_recovers_a_run_killed_between_creation_and_locking() -> None:
    root = Path(os.environ["SHELF_REPLAY_SCRATCH"])
    unclaimed = root / "r-unclaimed"
    unclaimed.mkdir(parents=True)
    with replay_scratch.scratch():
        assert not unclaimed.exists()


def test_allocation_is_locked_before_a_scratch_directory_becomes_visible(monkeypatch: pytest.MonkeyPatch) -> None:
    allocate = replay_scratch.tempfile.mkdtemp

    def checked(suffix: str, prefix: str, root: Path) -> str:
        with (root / ".lock").open("a") as probe, pytest.raises(BlockingIOError):
            fcntl.flock(probe, fcntl.LOCK_EX | fcntl.LOCK_NB)
        return allocate(suffix, prefix, root)

    monkeypatch.setattr(replay_scratch.tempfile, "mkdtemp", checked)
    with replay_scratch.scratch() as folder:
        assert Path(folder).is_dir()
