from __future__ import annotations

import os
from contextlib import nullcontext
from dataclasses import replace
from pathlib import Path
from shutil import copytree
from typing import TYPE_CHECKING, Never

import any_yaml
import pytest

from any_document_store.document_store import Delete, Document, Put
from any_document_store.file_store import FilesStore
from any_document_store.publication_recovery import recover_publication
from any_document_store.store_settings import FileSettings
from any_document_store_tests.publication_process import PublicationZygote, publication_boundaries
from any_document_store_tests.store_support import YAML

if TYPE_CHECKING:
    from collections.abc import Callable, Iterator
    from multiprocessing.connection import Connection


def file_store(directory: Path) -> FilesStore:
    return FilesStore(
        directory,
        FileSettings(
            format=YAML,
            journal=directory.parent / (directory.name + ".undo"),
            envelope="contract-undo",
            guard=nullcontext,
            create_only=lambda name: name.startswith("entries/history/"),
            retain=lambda path: False,
            prefix=".owned-",
        ),
    )


def save_changes() -> list[Put | Delete]:
    return [Put("base", Document(2)), Put("entries/a", Document(3)), Delete("entries/b"), Put("entries/history/x", Document(4))]


def killed_save(directory: Path, _events: object, _content: object, stop: int, connection: Connection, **kwargs: object) -> None:
    assert kwargs == {"recovering": False}
    store = file_store(directory)
    seen: dict[str, str | None] = {name: record.digest for name, record in store.get().items()}
    seen["entries/history/x"] = None
    trace = publication_boundaries(directory / "entries", stop, connection, journal=store.settings.journal)
    store.save(save_changes(), seen=seen)
    connection.send(trace)
    os._exit(0)


@pytest.fixture
def store_process() -> Iterator[PublicationZygote]:
    with PublicationZygote(operation=killed_save).running() as helper:
        yield helper


def image(directory: Path) -> dict[str, tuple[bytes, int]]:
    return {path.relative_to(directory).as_posix(): (path.read_bytes(), path.stat().st_mode & 0o7777) for path in directory.rglob("*.yml")}


def test_kill_at_every_save_boundary_recovers_all_old_or_all_new(tmp_path: Path, store_process: PublicationZygote) -> None:
    template = tmp_path / "template"
    store = file_store(template)
    store.save(
        [Put("base", Document(1)), Put("entries/a", Document(1)), Put("entries/b", Document(1))],
        seen={"base": None, "entries/a": None, "entries/b": None},
    )
    (template / "entries/a.yml").chmod(0o640)
    before = image(template)
    control = tmp_path / "control"
    copytree(template, control)
    status, trace = store_process.run_interruption(control, {}, {})
    assert status == 0
    after = image(control)
    allowed = before, after
    assert after != before
    assert {"temporary", "write", "replace", "link", "unlink", "fsync", "mkdir"} <= {kind for kind, _ in trace}
    for stop in range(1, len(trace) + 1):
        directory = tmp_path / f"kill-{stop}"
        copytree(template, directory)
        status, stopped = store_process.run_interruption(directory, {}, {}, stop)
        assert status == 73
        assert len(stopped) == stop
        assert [kind for kind, _ in stopped] == [kind for kind, _ in trace[:stop]]
        store = file_store(directory)
        recover_publication(directory, store.settings)
        assert image(directory) in allowed, (stop, stopped[-1])
        assert not store.settings.journal.exists()
        assert recover_publication(directory, store.settings) == ()


def test_repeat_preserves_bytes_mode_inode_and_time(tmp_path: Path) -> None:
    store = file_store(tmp_path / "facts")
    path = store.directory / "base.yml"
    path.parent.mkdir()
    path.write_bytes(YAML.encode("base", Document({"x": 1})))
    path.chmod(0o640)
    before = path.stat()
    calls: list[bool] = []
    result = store.save([Put("base", Document({"x": 1}))], seen={"base": None}, accept=lambda: calls.append(True))
    after = path.stat()
    assert result == {"base": store.get()["base"].digest}
    assert path.read_bytes() == YAML.encode("base", Document({"x": 1}))
    assert (after.st_mode, after.st_ino, after.st_mtime_ns) == (before.st_mode, before.st_ino, before.st_mtime_ns)
    assert calls == [True]
    assert not store.settings.journal.exists()


def test_save_reads_only_seen_ids_without_decoding(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    store = file_store(tmp_path / "facts")
    saved = store.save([Put("changed", Document(1)), Put("relied", Document(2))], seen={"changed": None, "relied": None})
    unrelated = store.directory / "unrelated.yml"
    unrelated.write_bytes(b"[unreadable YAML")
    read_bytes = Path.read_bytes
    reads: list[Path] = []

    def read(path: Path) -> bytes:
        reads.append(path)
        if path == unrelated:
            pytest.fail("save read an unrelated record")
        return read_bytes(path)

    def decode(_text: str) -> Never:
        pytest.fail("save decoded a record")

    with monkeypatch.context() as patch:
        patch.setattr(Path, "read_bytes", read)
        patch.setattr(any_yaml, "load_plain", decode)
        store.save([Put("changed", Document(3))], seen=saved)
    assert store.directory / "relied.yml" in reads
    assert unrelated not in reads
    assert store.get({"changed"})["changed"].content == Document(3)


def test_repeat_runs_prepare_accept_and_commit_in_order(tmp_path: Path) -> None:
    store = file_store(tmp_path / "facts")
    change = [Put("a", Document(1))]
    store.save(change, seen={"a": None})
    calls: list[str] = []

    def prepare(paths: object) -> Callable[[], None]:
        assert paths == []
        calls.append("prepare")
        return lambda: calls.append("commit")

    store = FilesStore(store.directory, replace(store.settings, prepare=prepare))
    store.save(change, seen={"a": None}, accept=lambda: calls.append("accept"))
    assert calls == ["prepare", "accept", "commit"]
