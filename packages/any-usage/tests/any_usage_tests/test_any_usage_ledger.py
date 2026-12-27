from __future__ import annotations

import json
import stat
from dataclasses import replace
from decimal import Decimal
from typing import TYPE_CHECKING

import pytest

from any_usage import Ledger, LedgerError, Row, spent

if TYPE_CHECKING:
    from pathlib import Path

_RESERVED = Row("a1", 100.0, "team", "smart", reserved_usd=Decimal("2.50"))
_DONE = Row(
    "a1",
    100.0,
    "team",
    "smart",
    state="done",
    provider="vendor",
    tier="deep",
    model_id="smart-4",
    effort="high",
    why="first open",
    run="run-1",
    node="build",
    window="five_hour",
    cli_version="1.2.3",
    resets_at=900.0,
    seconds=12.5,
    input=1200,
    cached=900,
    output=80,
    reasoning=30,
    requests=3,
    incomplete=False,
    cost_usd=Decimal("0.40"),
    on_credits=True,
)
_VALID = {"attempt_id": "a1", "at": 1, "license": "team", "model": "smart"}


def _ledger(tmp_path: Path) -> Ledger:
    return Ledger(tmp_path / "state" / "usage.jsonl")


def test_reserve_then_settle_folds_to_one_row_keeping_the_reservation(tmp_path: Path) -> None:
    ledger = _ledger(tmp_path)
    assert ledger.reserve(_RESERVED) == _RESERVED
    settled = ledger.settle(_DONE)
    assert settled == replace(_DONE, reserved_usd=Decimal("2.50"))
    assert ledger.read() == (settled,)
    assert len(ledger.path.read_text(encoding="utf-8").splitlines()) == 2
    assert spent(ledger.read(), "team", 0.0).settled == Decimal("0.40")


def test_a_crash_between_reserve_and_settle_keeps_the_reservation_as_spend(tmp_path: Path) -> None:
    _ledger(tmp_path).reserve(_RESERVED)
    rows = _ledger(tmp_path).read()
    assert rows == (_RESERVED,)
    assert spent(rows, "team", 5000.0).total == Decimal("2.50")


def test_settle_without_a_reservation_is_allowed(tmp_path: Path) -> None:
    ledger = _ledger(tmp_path)
    assert ledger.settle(_DONE) == _DONE
    assert ledger.read() == (_DONE,)


def test_rows_come_back_in_order_of_first_appearance(tmp_path: Path) -> None:
    ledger = _ledger(tmp_path)
    ledger.reserve(_RESERVED)
    ledger.reserve(replace(_RESERVED, attempt_id="a2"))
    ledger.settle(_DONE)
    assert [row.attempt_id for row in ledger.read()] == ["a1", "a2"]


def test_a_second_reservation_of_one_attempt_is_refused(tmp_path: Path) -> None:
    ledger = _ledger(tmp_path)
    ledger.reserve(_RESERVED)
    with pytest.raises(LedgerError, match="already in the ledger"):
        ledger.reserve(_RESERVED)
    ledger.settle(_DONE)
    with pytest.raises(LedgerError, match="already in the ledger"):
        ledger.reserve(_RESERVED)
    assert len(ledger.path.read_text(encoding="utf-8").splitlines()) == 2


def test_two_ledgers_on_one_path_share_the_attempts(tmp_path: Path) -> None:
    first, second = _ledger(tmp_path), _ledger(tmp_path)
    first.reserve(_RESERVED)
    with pytest.raises(LedgerError, match="already in the ledger"):
        second.reserve(_RESERVED)
    second.settle(_DONE)
    assert first.read() == second.read() == (replace(_DONE, reserved_usd=Decimal("2.50")),)


def test_settling_again_with_the_same_row_writes_nothing(tmp_path: Path) -> None:
    ledger = _ledger(tmp_path)
    ledger.reserve(_RESERVED)
    first = ledger.settle(_DONE)
    before = ledger.path.read_bytes()
    assert ledger.settle(_DONE) == first
    assert ledger.path.read_bytes() == before


def test_settling_again_with_a_different_row_is_conflicting_evidence(tmp_path: Path) -> None:
    ledger = _ledger(tmp_path)
    ledger.settle(_DONE)
    with pytest.raises(LedgerError, match="conflicting attempt evidence"):
        ledger.settle(replace(_DONE, cost_usd=Decimal("0.10")))
    assert ledger.read() == (_DONE,)


def test_conflicting_settled_lines_in_the_file_fail_the_read(tmp_path: Path) -> None:
    ledger = _ledger(tmp_path)
    ledger.settle(_DONE)
    with ledger.path.open("a", encoding="utf-8") as stream:
        stream.write(json.dumps(replace(_DONE, cost_usd=Decimal(9)).to_json()) + "\n")
    with pytest.raises(LedgerError, match=r"usage\.jsonl:2: conflicting attempt evidence"):
        ledger.read()
    assert ledger.salvage() == ((_DONE,), (2,))


def test_the_state_of_a_reservation_and_of_a_settlement_is_checked(tmp_path: Path) -> None:
    ledger = _ledger(tmp_path)
    with pytest.raises(ValueError, match="reservation"):
        ledger.reserve(_DONE)
    with pytest.raises(ValueError, match="settled row"):
        ledger.settle(_RESERVED)
    assert not ledger.path.exists()


def test_annotate_appends_the_verdict_on_a_settled_attempt(tmp_path: Path) -> None:
    ledger = _ledger(tmp_path)
    ledger.settle(_DONE)
    assert ledger.annotate("a1", "accepted") == replace(_DONE, disposition="accepted")
    assert ledger.annotate("a1", "superseded").disposition == "superseded"
    assert ledger.read() == (replace(_DONE, disposition="superseded"),)
    assert ledger.settle(_DONE).disposition == "superseded"
    assert len(ledger.path.read_text(encoding="utf-8").splitlines()) == 3


def test_annotate_refuses_an_unknown_and_an_unsettled_attempt(tmp_path: Path) -> None:
    ledger = _ledger(tmp_path)
    ledger.reserve(_RESERVED)
    with pytest.raises(KeyError):
        ledger.annotate("missing", "accepted")
    with pytest.raises(LedgerError, match="not settled"):
        ledger.annotate("a1", "accepted")
    with pytest.raises(ValueError, match="disposition"):
        ledger.annotate("a1", "")
    assert ledger.read() == (_RESERVED,)


def test_a_missing_file_is_an_empty_ledger(tmp_path: Path) -> None:
    ledger = _ledger(tmp_path)
    assert ledger.read() == ()
    assert ledger.salvage() == ((), ())
    assert not ledger.path.parent.exists()


def test_a_torn_last_line_fails_the_read_and_is_listed_by_salvage(tmp_path: Path) -> None:
    ledger = _ledger(tmp_path)
    ledger.settle(_DONE)
    whole = json.dumps(replace(_DONE, attempt_id="a2").to_json())
    for torn in (whole[:20], whole):
        path = tmp_path / f"torn-{len(torn)}.jsonl"
        path.write_bytes(ledger.path.read_bytes() + torn.encode())
        damaged = Ledger(path)
        with pytest.raises(LedgerError, match=rf"{path.name}:2: torn line"):
            damaged.read()
        assert damaged.salvage() == ((_DONE,), (2,))
        with pytest.raises(LedgerError, match="torn line"):
            damaged.reserve(replace(_RESERVED, attempt_id="a3"))
        assert path.read_bytes().endswith(torn.encode())


@pytest.mark.parametrize(
    "garbage",
    [
        "not json",
        "",
        "[1, 2]",
        '"text"',
        "null",
        '{"attempt_id": "a9"}',
        '{"attempt_id": "a9", "at": 1, "license": "team", "model": "smart", "surprise": 1}',
        '{"attempt_id": "a9", "at": NaN, "license": "team", "model": "smart"}',
        '{"attempt_id": "a9", "disposition": "accepted"}',
        '{"attempt_id": "a1", "disposition": ""}',
        '{"attempt_id": "a1", "at": 100.0, "license": "team", "model": "smart"}',
        "\ufffd\ufffe",
    ],
)
def test_a_bad_line_fails_the_read_and_every_write_and_is_skipped_by_salvage(tmp_path: Path, garbage: str) -> None:
    ledger = _ledger(tmp_path)
    ledger.settle(_DONE)
    later = replace(_DONE, attempt_id="a2")
    with ledger.path.open("ab") as stream:
        stream.write(garbage.encode("utf-8", "surrogatepass") + b"\n" + json.dumps(later.to_json()).encode() + b"\n")
    before = ledger.path.read_bytes()
    with pytest.raises(LedgerError, match=r"usage\.jsonl:2: "):
        ledger.read()
    with pytest.raises(LedgerError, match=r"usage\.jsonl:2: "):
        ledger.reserve(replace(_RESERVED, attempt_id="a3"))
    assert ledger.path.read_bytes() == before
    assert ledger.salvage() == ((_DONE, later), (2,))


def test_bytes_that_are_not_utf8_are_a_bad_line(tmp_path: Path) -> None:
    ledger = _ledger(tmp_path)
    ledger.settle(_DONE)
    with ledger.path.open("ab") as stream:
        stream.write(b"\xff\xfe\n")
    with pytest.raises(LedgerError, match=r"usage\.jsonl:2: "):
        ledger.read()
    assert ledger.salvage() == ((_DONE,), (2,))


def test_the_file_is_private_and_each_record_is_one_line(tmp_path: Path) -> None:
    ledger = _ledger(tmp_path)
    ledger.reserve(_RESERVED)
    ledger.settle(_DONE)
    ledger.annotate("a1", "accepted")
    assert stat.S_IMODE(ledger.path.stat().st_mode) == 0o600
    assert stat.S_IMODE(ledger.path.parent.stat().st_mode) == 0o700
    text = ledger.path.read_text(encoding="utf-8")
    assert text.endswith("\n")
    assert [json.loads(line)["attempt_id"] for line in text.splitlines()] == ["a1", "a1", "a1"]


def test_existing_lines_are_never_rewritten(tmp_path: Path) -> None:
    ledger = _ledger(tmp_path)
    ledger.reserve(_RESERVED)
    first = ledger.path.read_bytes()
    ledger.settle(_DONE)
    second = ledger.path.read_bytes()
    ledger.annotate("a1", "rejected")
    assert second.startswith(first)
    assert ledger.path.read_bytes().startswith(second)


def test_a_symlink_is_refused(tmp_path: Path) -> None:
    target = tmp_path / "elsewhere.jsonl"
    target.write_text("", encoding="utf-8")
    link = tmp_path / "usage.jsonl"
    link.symlink_to(target)
    ledger = Ledger(link)
    with pytest.raises(LedgerError, match="symlink"):
        ledger.reserve(_RESERVED)
    with pytest.raises(LedgerError, match="symlink"):
        ledger.read()
    assert target.read_text(encoding="utf-8") == ""


def test_a_directory_in_place_of_the_file_is_refused(tmp_path: Path) -> None:
    with pytest.raises(LedgerError):
        Ledger(tmp_path).read()


@pytest.mark.parametrize(
    "row",
    [
        _RESERVED,
        _DONE,
        Row("a2", 0.0, "team", "smart", state="failed", exhaustion="window_exhausted", incomplete=True, input=0, cost_usd=Decimal(0)),
        Row("a3", 1.5, "team", "smart", state="unknown", disposition="unverified", cost_usd=Decimal("1.50"), reserved_usd=Decimal("1E+1")),
    ],
)
def test_a_row_round_trips_through_json_exactly(row: Row) -> None:
    stored = json.loads(json.dumps(row.to_json()))
    again = Row.from_json(stored)
    assert again == row
    assert again.to_json() == row.to_json()
    assert str(again.cost_usd) == str(row.cost_usd)
    assert str(again.reserved_usd) == str(row.reserved_usd)


def test_an_unknown_value_is_left_out_and_never_stored_as_zero() -> None:
    assert _RESERVED.to_json() == {
        "attempt_id": "a1",
        "at": 100.0,
        "license": "team",
        "model": "smart",
        "state": "reserved",
        "reserved_usd": "2.50",
    }
    assert Row.from_json(_VALID) == Row("a1", 1.0, "team", "smart")
    assert Row.from_json({**_VALID, "input": None, "cost_usd": None}).input is None


@pytest.mark.parametrize(
    "change",
    [
        {"surprise": 1},
        {"attempt_id": None},
        {"attempt_id": 7},
        {"attempt_id": ""},
        {"license": ""},
        {"model": ""},
        {"state": ""},
        {"state": 3},
        {"at": None},
        {"at": "1"},
        {"at": True},
        {"at": float("nan")},
        {"at": float("inf")},
        {"resets_at": float("-inf")},
        {"resets_at": "soon"},
        {"seconds": -1},
        {"seconds": False},
        {"input": 1.0},
        {"input": True},
        {"input": -1},
        {"output": "3"},
        {"requests": [1]},
        {"incomplete": 1},
        {"incomplete": "no"},
        {"on_credits": 1},
        {"on_credits": "yes"},
        {"cost_usd": 0.4},
        {"cost_usd": 1},
        {"cost_usd": "much"},
        {"cost_usd": "NaN"},
        {"cost_usd": "-1"},
        {"reserved_usd": "Infinity"},
        {"reserved_usd": True},
        {"provider": 1},
        {"why": None, "window": ["five_hour"]},
    ],
)
def test_a_refused_shape_raises_value_error(change: dict[str, object]) -> None:
    with pytest.raises(ValueError, match=r".+"):
        Row.from_json({**_VALID, **change})


def test_a_row_built_in_code_is_held_to_the_same_value_rules() -> None:
    with pytest.raises(ValueError, match="attempt_id"):
        Row("", 1.0, "team", "smart")
    with pytest.raises(ValueError, match="at must be finite"):
        Row("a1", float("nan"), "team", "smart")
    with pytest.raises(ValueError, match="cost_usd"):
        Row("a1", 1.0, "team", "smart", cost_usd=Decimal("-0.01"))
