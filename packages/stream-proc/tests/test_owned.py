"""Native identity observations preserve uncertainty, boot changes and PID reuse."""

from __future__ import annotations

import ctypes
import errno
import os
import select
import sys
from dataclasses import replace
from pathlib import Path
from types import SimpleNamespace
from typing import TYPE_CHECKING
from uuid import UUID

import pytest
from stream_proc import (
    OwnedProcess,
    current_boot,
    inspect_process,
    observe_owned,
    observe_tree,
    popen_registered,
    procfs,
    procmac,
    proctable,
    this_process,
)

if TYPE_CHECKING:
    from stream_proc.procfs import Proc


def _fake_proc_root(root: Path) -> None:
    """A fake /proc root that still has the boot UUID: `inspect_process` reads it through the same `procfs.PROC`.

    A root without it is `unknown` for a reason the test is not about.
    """
    boot = root / "sys" / "kernel" / "random" / "boot_id"
    boot.parent.mkdir(parents=True)
    boot.write_text("11111111-1111-1111-1111-111111111111\n", encoding="ascii")


def test_current_process_and_wrong_retained_identity() -> None:
    observation = inspect_process(os.getpid())
    identity = observation.identity
    assert observation.kind == "matching" and identity is not None
    assert observe_owned(identity).kind == "matching"
    assert observe_owned(replace(identity, start=identity.start + "0")).kind == "different_process"
    assert observe_owned(replace(identity, boot="another boot")).kind == "different_process"


def test_unknown_boot_never_becomes_gone(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(proctable, "boot_id", lambda: None)
    assert inspect_process(os.getpid()).kind == "unknown"
    assert observe_owned(OwnedProcess(os.getpid(), os.getpgrp(), "1", "boot")).kind == "unknown"


def test_boot_change_during_observation_is_unknown(monkeypatch: pytest.MonkeyPatch) -> None:
    boots = iter(["before", "after"])
    monkeypatch.setattr(proctable, "boot_id", lambda: next(boots))
    assert inspect_process(os.getpid()).kind == "unknown"


@pytest.mark.skipif(sys.platform != "linux", reason="Linux native /proc path")
@pytest.mark.parametrize("failure", [PermissionError(errno.EACCES, "denied"), OSError(errno.EIO, "unreadable")])
def test_unreadable_native_process_is_unknown(monkeypatch: pytest.MonkeyPatch, failure: OSError) -> None:
    original = Path.read_bytes

    def read(path: Path) -> bytes:
        if path.name == "stat":
            raise failure
        return original(path)

    monkeypatch.setattr(Path, "read_bytes", read)
    assert inspect_process(os.getpid()).kind == "unknown"


@pytest.mark.parametrize("content", ["", "12 (broken)", "invalid encoding fields"])
def test_malformed_native_record_is_unknown(tmp_path: Path, monkeypatch: pytest.MonkeyPatch, content: str) -> None:
    (tmp_path / "12").mkdir()
    (tmp_path / "12" / "stat").write_text(content)
    monkeypatch.setattr(procfs, "PROC", tmp_path)
    assert procfs.inspect(12) == "unknown"
    assert procfs.inspect(13) == "gone"


def test_zombie_is_known_gone(monkeypatch: pytest.MonkeyPatch) -> None:
    row = procfs.Proc(12, 1, 12, 12, "100", "Z")

    def inspect(_pid: int) -> Proc:
        return row

    monkeypatch.setattr(proctable, "inspect", inspect)
    monkeypatch.setattr(proctable, "boot_id", lambda: "boot")
    assert inspect_process(12).kind == "gone"


def test_the_process_table_owns_the_boot_id_and_the_row() -> None:
    boot = proctable.boot_id()
    assert boot is None or str(UUID(boot)) == boot
    row = proctable.inspect(os.getpid())
    assert isinstance(row, procfs.Proc) and row.pid == os.getpid()
    assert proctable.inspect(2**22 + 12345) == "gone"


@pytest.mark.skipif(sys.platform != "darwin", reason="Requires actual macOS native APIs")
def test_native_macos_boot_uuid_and_identity() -> None:
    assert proctable.boot_id() is not None
    assert inspect_process(os.getpid()).kind == "matching"


@pytest.mark.parametrize("error, expected", [(errno.ESRCH, "gone"), (errno.EPERM, "unknown"), (0, "unknown")])
def test_macos_native_errno_preserves_unknown(monkeypatch: pytest.MonkeyPatch, error: int, expected: str) -> None:
    def unavailable(*_args: object) -> int:
        ctypes.set_errno(error)
        return 0

    monkeypatch.setattr(procmac, "_lib", lambda: SimpleNamespace(proc_pidinfo=unavailable))
    assert procmac.inspect(12) == expected


def test_process_group_change_preserves_the_registered_process() -> None:
    identities: list[OwnedProcess] = []
    code = "import os,sys\nsys.stdin.readline()\nos.setsid()\nprint('group changed',flush=True)\nsys.stdin.readline()\n"
    child, original = popen_registered(
        [sys.executable, "-I", "-S", "-c", code], env=os.environ, registered=identities.append, start_new_session=False
    )
    try:
        assert child.stdin is not None and child.stdout is not None
        assert original.pgid == os.getpgrp() and original.pgid != child.pid
        child.stdin.write(b"change group\n")
        child.stdin.flush()
        assert select.select([child.stdout], [], [], 5)[0]
        assert child.stdout.readline() == b"group changed\n"
        observation = observe_owned(original)
        assert observation.kind == "matching"
        current = observation.identity
        assert current is not None
        assert (current.pid, current.start, current.boot) == (original.pid, original.start, original.boot)
        assert current.pgid == child.pid and current.pgid != original.pgid
        assert identities == [original]
        child.communicate(b"finish\n", timeout=5)
        assert child.returncode == 0
    finally:
        if child.poll() is None:
            child.kill()
        child.communicate(timeout=5)


@pytest.mark.skipif(sys.platform != "linux", reason="Linux /proc stat command encoding")
def test_non_utf8_command_label_preserves_native_process_identity(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    pid = os.getpid()
    original = (Path("/proc") / str(pid) / "stat").read_bytes()
    head, separator, tail = original.rpartition(b")")
    assert separator
    changed = head.partition(b"(")[0] + b"(bad-\xff-name)" + tail
    directory = tmp_path / str(pid)
    directory.mkdir()
    (directory / "stat").write_bytes(changed)
    _fake_proc_root(tmp_path)
    monkeypatch.setattr(procfs, "PROC", tmp_path)
    row = procfs.read(pid)
    assert row is not None
    assert row.cmd == "bad-\ufffd-name"
    assert procfs.table()[pid].start == row.start
    observation = inspect_process(pid)
    assert observation.kind == "matching" and observation.identity is not None
    assert (observation.identity.pid, observation.identity.start) == (pid, row.start)


@pytest.mark.skipif(sys.platform != "linux", reason="Linux /proc stat identity fields")
@pytest.mark.parametrize("field, replacement", [(1, b"bad-\xff"), (19, b"not-a-number")])
def test_malformed_native_identity_stays_unknown(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
    field: int,
    replacement: bytes,
) -> None:
    pid = os.getpid()
    original = (Path("/proc") / str(pid) / "stat").read_bytes()
    head, _, tail = original.rpartition(b")")
    fields = tail.split()
    fields[field] = replacement
    directory = tmp_path / str(pid)
    directory.mkdir()
    (directory / "stat").write_bytes(head + b") " + b" ".join(fields))
    _fake_proc_root(tmp_path)
    monkeypatch.setattr(procfs, "PROC", tmp_path)
    assert procfs.inspect(pid) == "unknown"
    assert inspect_process(pid).kind == "unknown"


def test_leader_has_group_id_of_its_pid() -> None:
    assert OwnedProcess.leader(7, "s", "b") == OwnedProcess(7, 7, "s", "b")


def test_this_process_and_current_boot_agree() -> None:
    me = this_process()
    assert me is not None and me.pid == os.getpid() and me.boot == current_boot()


def test_observe_tree_matching_is_alive_and_other_boot_is_gone() -> None:
    me = this_process()
    assert me is not None
    assert observe_tree(me) == "alive"
    assert observe_tree(replace(me, boot="another boot")) == "gone"


def test_observe_tree_pid_reuse_and_unreadable_boot_are_unknown(monkeypatch: pytest.MonkeyPatch) -> None:
    me = this_process()
    assert me is not None
    assert observe_tree(replace(me, start=me.start + "0")) == "unknown"
    monkeypatch.setattr(proctable, "boot_id", lambda: None)
    assert observe_tree(me) == "unknown"


def test_observe_tree_gone_process_is_group_left_while_its_group_lives(monkeypatch: pytest.MonkeyPatch) -> None:
    gone = OwnedProcess(2**22 + 1, 2**22 + 1, "1", current_boot() or "")
    monkeypatch.setattr(proctable, "group_alive", lambda pgid: True)
    assert observe_tree(gone) == "group_left"
    monkeypatch.setattr(proctable, "group_alive", lambda pgid: False)
    assert observe_tree(gone) == "gone"
