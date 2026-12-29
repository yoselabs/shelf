from __future__ import annotations

from dataclasses import replace
from typing import TYPE_CHECKING

import pytest
from content_digest import digest_bytes

from any_document_store import (
    Document,
    FilesStore,
    Put,
    ReloadRefusedError,
    UndoImage,
    UndoRecord,
    listing,
    recover_publication,
    retain_undo,
)
from any_document_store import publication_recovery as recovery
from any_document_store_tests.store_support import settings

if TYPE_CHECKING:
    from pathlib import Path


def test_listing_returns_sorted_paths_and_absence(tmp_path: Path) -> None:
    paths = [tmp_path / name for name in ("z.yml", "m.yml", "a.yml")]
    for path in paths:
        path.write_bytes(b"1\n")
    assert listing(tmp_path) == tuple(sorted(paths))
    assert listing(tmp_path / "absent") is None


def test_listing_preserves_directory_inspection_failures(tmp_path: Path) -> None:
    path = tmp_path / "ordinary-file"
    path.write_bytes(b"content")
    with pytest.raises(ReloadRefusedError, match="publication directory unavailable for") as caught:
        listing(path)
    assert isinstance(caught.value.__cause__, NotADirectoryError)


@pytest.mark.parametrize("state", ["candidate", "independent", "before", "absent"])
def test_recovery_compares_live_bytes_and_keeps_independent_values(tmp_path: Path, state: str) -> None:
    base = tmp_path / "base"
    base.mkdir()
    target = base / "a.yml"
    images = {"candidate": b"candidate\n", "independent": b"independent\n", "before": b"before\n"}
    if state != "absent":
        target.write_bytes(images[state])
        target.chmod(0o600)
    config = settings(base)
    retain_undo(
        config.journal,
        UndoRecord({target: UndoImage((b"before\n", 0o640), digest_bytes(b"candidate\n", length=64))}, set(), set(), {}, set()),
        config.envelope,
    )
    notices = recover_publication(base, config)
    if state == "candidate":
        assert target.read_bytes() == b"before\n"
        assert target.stat().st_mode & 0o7777 == 0o640
        assert notices == ()
    elif state == "before":
        assert target.read_bytes() == b"before\n"
        assert target.stat().st_mode & 0o7777 == 0o600
        assert notices == ()
    else:
        assert notices == (f"Recovery kept independent value: {target}",)
        if state == "absent":
            assert not target.exists()
        else:
            assert target.read_bytes() == images[state]
    assert recover_publication(base, config) == ()


@pytest.mark.parametrize("name", ["../escape", "/outside", "a/../b", "a//b", "a\\b", "", "a\0b", "."])
def test_invalid_ids_refuse_before_any_write(tmp_path: Path, name: str) -> None:
    store = FilesStore(tmp_path / "base", settings(tmp_path / "base"))
    with pytest.raises(ValueError, match="invalid record id"):
        store.save([Put(name, Document(1))], seen={name: None})
    assert not store.directory.exists()
    assert not store.settings.journal.exists()


@pytest.mark.parametrize("ancestor", ["symlink", "file"])
def test_unsafe_ancestor_refuses_before_journal_or_live_writes(tmp_path: Path, ancestor: str) -> None:
    base, outside = tmp_path / "base", tmp_path / "outside"
    base.mkdir()
    outside.mkdir()
    (outside / "a.yml").write_bytes(b"independent")
    if ancestor == "symlink":
        (base / "nested").symlink_to(outside, target_is_directory=True)
    else:
        (base / "nested").write_bytes(b"not a directory")
    config = settings(base)
    with pytest.raises(ReloadRefusedError, match=r"symlink|[Nn]ot a directory"):
        FilesStore(base, config).save([Put("nested/a", Document(1))], seen={"nested/a": None})
    assert (outside / "a.yml").read_bytes() == b"independent"
    assert not config.journal.exists()


def test_recovery_rejects_outside_paths_before_restoration(tmp_path: Path) -> None:
    base = tmp_path / "base"
    base.mkdir()
    outside = tmp_path / "outside.yml"
    outside.write_bytes(b"candidate")
    config = settings(base)
    retain_undo(
        config.journal,
        UndoRecord({outside: UndoImage((b"before", 0o640), digest_bytes(b"candidate", length=64))}, set(), set(), {}, set()),
        config.envelope,
    )
    with pytest.raises(ReloadRefusedError, match="outside canonical base"):
        recover_publication(base, config)
    assert outside.read_bytes() == b"candidate"
    assert config.journal.exists()


def test_failed_restore_does_not_block_other_paths_and_retry_retires_resolved_paths(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    base = tmp_path / "base"
    base.mkdir()
    a, b = base / "a.yml", base / "b.yml"
    config = settings(base)
    for path in (a, b):
        path.write_bytes(b"candidate")
    record = UndoRecord(
        {path: UndoImage((b"before", 0o640), digest_bytes(b"candidate", length=64)) for path in (a, b)}, set(), set(), {}, set()
    )
    retain_undo(config.journal, record, config.envelope)
    restore = recovery.restore_path

    def fail_one(path: Path, image: UndoImage) -> bool:
        if path == a:
            message = "unavailable"
            raise OSError(message)
        return restore(path, image)

    with monkeypatch.context() as patch:
        patch.setattr(recovery, "restore_path", fail_one)
        with pytest.raises(ReloadRefusedError, match="rollback is unresolved"):
            recover_publication(base, config)
    assert a.read_bytes() == b"candidate"
    assert b.read_bytes() == b"before"
    assert config.journal.exists()
    assert recover_publication(base, config) == ()
    assert a.read_bytes() == b"before"


@pytest.mark.parametrize("retain", [False, True])
def test_consumer_retention_decides_owned_immutable_cleanup(tmp_path: Path, *, retain: bool) -> None:
    base = tmp_path / "base"
    config = replace(settings(base), retain=lambda path: retain)
    store = FilesStore(base, config)

    def refuse() -> None:
        message = "reject"
        raise RuntimeError(message)

    with pytest.raises(RuntimeError, match="reject"):
        store.save([Put("history/x", Document(1))], seen={"history/x": None}, accept=refuse)
    assert (base / "history/x.yml").exists() is retain
    assert not config.journal.exists()
