from __future__ import annotations

import subprocess
from typing import TYPE_CHECKING

import pytest
from any_slot import BrokenLimitError, DirtySlotError, NoFreeSlotError, Pool, RepoNotReadyError

if TYPE_CHECKING:
    from pathlib import Path


def _git(cwd: Path, *a: str) -> str:
    return subprocess.run(
        ("git", "-c", "user.name=t", "-c", "user.email=t@t", *a), cwd=cwd, check=True, capture_output=True, text=True
    ).stdout


@pytest.fixture
def repo(tmp_path: Path) -> Path:
    r = tmp_path / "repo"
    r.mkdir()
    _git(r, "init", "-q", "-b", "main")
    (r / "ok").write_text("1")
    (r / ".gitignore").write_text(".yose/\n")
    _git(r, "add", "-A")
    _git(r, "commit", "-q", "-m", "init")
    return r


def pool(repo: Path, **kw: object) -> Pool:
    return Pool(repo, base="main", ready=("test", "-f", "ok"), **kw)  # type: ignore[arg-type]


def test_acquire_creates_a_checked_slot_on_demand(repo: Path) -> None:
    p = pool(repo, max_slots=2)
    with p.acquire("run-1") as lease:
        assert lease.path.is_dir()
        assert [i.state for i in p.list()] == ["acquired"]
    assert [i.state for i in p.list()] == ["ready"]


def test_release_refuses_a_dirty_slot(repo: Path) -> None:
    p = pool(repo)
    lease = p.acquire("run-1")
    (lease.path / "new.txt").write_text("x")
    with pytest.raises(DirtySlotError):
        lease.release()
    assert p.list()[0].state == "acquired"


def test_release_park_saves_work_and_ends_ready(repo: Path) -> None:
    p = pool(repo)
    lease = p.acquire("run-1")
    (lease.path / "new.txt").write_text("x")
    info = lease.release("park")
    assert info.state == "ready"
    assert "new.txt" in _git(repo, "show", "--stat", "parked/run-1")


def test_left_dirty_slot_cannot_be_acquired_until_resolved(repo: Path) -> None:
    p = pool(repo)
    lease = p.acquire("run-1")
    (lease.path / "new.txt").write_text("x")
    assert lease.release("leave").state == "dirty"
    with pytest.raises(NoFreeSlotError) as err:
        p.acquire("run-2")
    assert err.value.dirty[0].files == ("new.txt",)
    assert p.resolve("slot-1").state == "ready"
    p.acquire("run-2").release()


def test_dead_holder_leaves_dirty_slot(repo: Path) -> None:
    p = pool(repo)
    lease = p.acquire("run-1")
    (lease.path / "new.txt").write_text("x")
    lease._held.release()  # the holder dies without releasing  # noqa: SLF001
    assert p.list()[0].state == "dirty"


def test_new_slot_failing_readiness_blames_the_repo_not_a_slot(repo: Path) -> None:
    p = Pool(repo, base="main", ready=("test", "-f", "missing"))
    with pytest.raises(RepoNotReadyError):
        p.acquire("run-1")
    assert p.list() == ()


def test_a_broken_slot_is_replaced_when_the_base_is_fine(repo: Path) -> None:
    p = pool(repo, max_slots=1)
    p.acquire("run-1").release()
    (p.root / "slot-1" / "ok").unlink()  # this slot alone is damaged
    _git(p.root / "slot-1", "update-index", "--assume-unchanged", "ok")
    with p.acquire("run-2") as lease:
        assert lease.name == "slot-2"
    assert {i.name: i.state for i in p.list()} == {"slot-1": "broken", "slot-2": "ready"}


def test_broken_limit_never_deletes_unsaved_work(repo: Path) -> None:
    p = pool(repo, max_slots=1, max_broken=1)
    p.acquire("run-1").release()
    (p.root / "slot-1" / "precious").write_text("x")
    p.retire("slot-1")
    with pytest.raises(BrokenLimitError):
        p.create()
    assert (p.root / ".broken" / "slot-1" / "precious").is_file()
