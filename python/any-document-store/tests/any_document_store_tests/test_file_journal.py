from __future__ import annotations

from pathlib import Path
from typing import TYPE_CHECKING

import any_yaml
import pytest
from content_digest import digest_bytes
from hypothesis import given
from hypothesis import strategies as st

from any_document_store import Plain, ReloadRefusedError, UndoImage, UndoRecord, decode, encode, recover_publication
from any_document_store.file_journal import decode_record
from any_document_store_tests.store_support import TinyYAML, settings

if TYPE_CHECKING:
    from collections.abc import Callable

    from hypothesis.strategies import SearchStrategy


_PLAIN: SearchStrategy[Plain] = st.recursive(
    st.none() | st.booleans() | st.integers() | st.floats(allow_nan=False, allow_infinity=False) | st.text(),
    lambda children: st.lists(children) | st.dictionaries(st.text(), children),
    max_leaves=20,
)


def test_current_journal_bytes_are_frozen() -> None:
    path = Path("/base/entries/history/events/x.yml")
    record = UndoRecord(
        {Path("/base/base.yml"): UndoImage((b"old\n", 0o640), "a" * 64)},
        {Path("/base/entries")},
        {path},
        {path: (3, 5)},
        {path.parent / ".owned-x"},
    )
    expected = (
        b"- document-undo\n- 1\n- mutable:\n    /base/base.yml:\n      before:\n"
        b"        bytes: 6f6c640a\n        mode: 416\n"
        b"      after: aaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaa\n"
        b"  missing:\n  - /base/entries\n  planned:\n  - /base/entries/history/events/x.yml\n"
        b"  witnesses:\n    /base/entries/history/events/x.yml:\n      dev: 3\n      ino: 5\n"
        b"  directories:\n  - /base/entries/history/events/.owned-x\n"
    )
    assert encode(record, "document-undo") == expected
    assert decode(expected, Path("/journal"), "document-undo", parse=TinyYAML().decode, invalid_journal="invalid or unsupported") == record


def test_old_journal_recovers_exact_bytes_and_mode(tmp_path: Path) -> None:
    target = tmp_path / "base.yml"
    target.write_bytes(b"after\n")
    config = settings(tmp_path)
    pending = config.journal
    pending.write_bytes(
        (
            "- contract-undo\n- 1\n- mutable:\n"
            f"    {target}:\n      before:\n        bytes: 6f6c640a\n        mode: 416\n"
            f"      after: {digest_bytes(b'after\n', length=64)}\n"
            "  missing: []\n  planned: []\n  witnesses: {}\n  directories: []\n"
        ).encode()
    )
    assert recover_publication(tmp_path, config) == ()
    assert target.read_bytes() == b"old\n"
    assert target.stat().st_mode & 0o7777 == 0o640
    assert not pending.exists()


@pytest.mark.parametrize(
    "defect",
    [
        "envelope",
        "version",
        "boolean-version",
        "extra",
        "missing-field",
        "relative",
        "parent",
        "duplicate",
        "hex",
        "mode",
        "boolean-mode",
        "negative-mode",
        "digest",
        "absent-images",
        "witness",
        "overlap",
        "negative-inode",
    ],
)
def test_strict_journal_refuses_before_mutation(tmp_path: Path, defect: str) -> None:
    target = tmp_path / "base.yml"
    target.write_bytes(b"candidate")
    config = settings(tmp_path)
    before: dict[str, Plain] = {"bytes": "6f6c64", "mode": 0o640}
    image: dict[str, Plain] = {"before": before, "after": "a" * 64}
    mutable: dict[str, Plain] = {str(target): image}
    body: dict[str, Plain] = {"mutable": mutable, "missing": [], "planned": [], "witnesses": {}, "directories": []}
    envelope: list[Plain] = [config.envelope, 1, body]
    corruptions: dict[str, Callable[[], object]] = {
        "envelope": lambda: envelope.__setitem__(0, "other"),
        "version": lambda: envelope.__setitem__(1, 2),
        "boolean-version": lambda: envelope.__setitem__(slice(1, 2), [True]),
        "extra": lambda: body.update(extra=1),
        "missing-field": lambda: body.pop("directories"),
        "relative": lambda: body.update(missing=["relative"]),
        "parent": lambda: body.update(missing=[str(tmp_path / ".." / "escape")]),
        "duplicate": lambda: body.update(missing=[str(tmp_path), str(tmp_path)]),
        "hex": lambda: before.update(bytes="ODD"),
        "mode": lambda: before.update(mode=0o10000),
        "boolean-mode": lambda: before.update(mode=True),
        "negative-mode": lambda: before.update(mode=-1),
        "digest": lambda: image.update(after="not a digest"),
        "absent-images": lambda: image.update(before=None, after=None),
        "witness": lambda: body.update(witnesses={str(target): {"dev": 1, "ino": 2}}),
        "overlap": lambda: body.update(planned=[str(target)]),
        "negative-inode": lambda: body.update(
            planned=[str(tmp_path / "new.yml")], witnesses={str(tmp_path / "new.yml"): {"dev": 1, "ino": -1}}
        ),
    }
    corruptions[defect]()
    raw = any_yaml.dump(envelope).encode()
    config.journal.write_bytes(raw)
    with pytest.raises(ReloadRefusedError, match="invalid or unsupported"):
        recover_publication(tmp_path, config)
    assert target.read_bytes() == b"candidate"
    assert config.journal.read_bytes() == raw


@given(data=st.binary(), mode=st.integers(min_value=0, max_value=0o7777), envelope=st.text())
def test_encode_and_decode_round_trip_bytes_permissions_and_envelope(data: bytes, mode: int, envelope: str) -> None:
    target = Path("/base/a.yml")
    immutable = Path("/base/history/x.yml")
    record = UndoRecord(
        {target: UndoImage((data, mode), digest_bytes(b"candidate", length=64))},
        {Path("/base/history")},
        {immutable},
        {immutable: (3, 5)},
        {Path("/base/history/.owned-x")},
    )
    assert decode(encode(record, envelope), Path("/journal"), envelope, parse=TinyYAML().decode, invalid_journal="unsupported") == record


@given(raw=_PLAIN)
def test_decode_record_accepts_only_valid_records_or_raises_value_error(raw: Plain) -> None:
    try:
        record = decode_record(raw, "contract-undo")
    except ValueError:
        return
    assert isinstance(record, UndoRecord)
    assert all(path.is_absolute() for path in record.paths())
