"""The public behaviour: fold equals replay, unknown kinds are refused, a torn tail is ignored, order is deterministic."""

from __future__ import annotations

import json
from dataclasses import asdict
from enum import StrEnum
from typing import TYPE_CHECKING

import pytest
from hypothesis import given
from hypothesis import strategies as st

if TYPE_CHECKING:
    from pathlib import Path

from any_eventlog import Event, EventLog, EventLogError


class Kind(StrEnum):
    ADD = "add"
    SET = "set"


def _add(state: int, event: Event[Kind]) -> int:
    return state + int(str(event.data["n"]))


def _set(state: int, event: Event[Kind]) -> int:
    value = int(str(event.data["n"]))
    if value < 0:
        msg = "negative"
        raise ValueError(msg)
    return value


REDUCERS = {Kind.ADD: _add, Kind.SET: _set}


def make(path: Path) -> EventLog[Kind, int]:
    return EventLog(path, Kind, REDUCERS, 0)


def event(n: int, kind: Kind = Kind.ADD, value: int = 1) -> Event[Kind]:
    return Event(f"e{n:03d}", f"2026-12-04T09:{n:02d}:00Z", "t", kind, {"n": value})


def test_state_is_a_fold_and_equals_replay(tmp_path: Path) -> None:
    log = make(tmp_path / "log.jsonl")
    log.append(event(1, value=2))
    log.append(event(2, Kind.SET, 10))
    log.append(event(3, value=5))
    assert log.state() == 15
    assert make(tmp_path / "log.jsonl").state() == log.state()
    assert [e.event_id for e in log.events()] == ["e001", "e002", "e003"]


def test_a_missing_log_is_the_initial_state(tmp_path: Path) -> None:
    assert make(tmp_path / "none.jsonl").state() == 0


def test_an_unknown_kind_on_disk_is_refused_with_its_offset(tmp_path: Path) -> None:
    path = tmp_path / "log.jsonl"
    log = make(path)
    log.append(event(1))
    row = {"event_id": "e2", "ts": "2026-12-04T09:02:00Z", "actor": "t", "kind": "delete", "data": {}}
    with path.open("a", encoding="utf-8") as out:
        out.write(json.dumps(row) + "\n")
    with pytest.raises(EventLogError, match=r"unknown kind 'delete'") as caught:
        log.state()
    assert caught.value.offset is not None


def test_append_refuses_a_kind_of_another_enum(tmp_path: Path) -> None:
    class Other(StrEnum):
        ADD = "add"

    with pytest.raises(ValueError, match="not a kind"):
        make(tmp_path / "log.jsonl").append(Event("e1", "t", "t", Other.ADD, {"n": 1}))  # type: ignore[arg-type]


def test_reducers_must_cover_the_enum_exactly(tmp_path: Path) -> None:
    with pytest.raises(ValueError, match="differing: set"):
        EventLog(tmp_path / "log.jsonl", Kind, {Kind.ADD: _add}, 0)


def test_a_refusing_reducer_fails_the_read(tmp_path: Path) -> None:
    log = make(tmp_path / "log.jsonl")
    log.append(event(1, Kind.SET, -1))
    with pytest.raises(EventLogError, match=r"refused: negative"):
        log.state()


def test_a_malformed_line_in_the_middle_fails_loudly(tmp_path: Path) -> None:
    path = tmp_path / "log.jsonl"
    log = make(path)
    log.append(event(1))
    with path.open("a", encoding="utf-8") as out:
        out.write("{not json\n")
    log.append(event(2))
    with pytest.raises(EventLogError, match="not valid JSON"):
        log.state()


def test_a_torn_last_line_is_ignored_and_the_next_append_removes_it(tmp_path: Path) -> None:
    path = tmp_path / "log.jsonl"
    log = make(path)
    log.append(event(1, value=3))
    with path.open("ab") as out:
        out.write(b'{"event_id": "e2", "ts": "2026-12-04T09:02')
    assert log.state() == 3
    log.append(event(3, value=4))
    assert log.state() == 7
    assert path.read_bytes().endswith(b"\n")
    assert [e.event_id for e in log.events()] == ["e001", "e003"]


def test_an_exact_duplicate_line_is_dropped_but_a_conflicting_one_is_refused(tmp_path: Path) -> None:
    path = tmp_path / "log.jsonl"
    log = make(path)
    log.append(event(1, value=2))
    log.append(event(1, value=2))
    assert log.state() == 2
    log.append(event(1, value=9))
    with pytest.raises(EventLogError, match="appears twice with different content"):
        log.state()


@given(st.lists(st.tuples(st.sampled_from(Kind), st.integers(0, 50)), max_size=12), st.randoms(use_true_random=False))
def test_the_state_does_not_depend_on_the_order_lines_were_written(
    tmp_path_factory: pytest.TempPathFactory, steps: list[tuple[Kind, int]], rng: object
) -> None:
    events = [event(i, kind, value) for i, (kind, value) in enumerate(steps)]
    shuffled = list(events)
    rng.shuffle(shuffled)  # type: ignore[attr-defined]
    paths = [tmp_path_factory.mktemp("log") / "log.jsonl" for _ in range(2)]
    # Replay order is the property: writing fixtures once avoids measuring per-event fsync.
    for path, items in zip(paths, (events, shuffled), strict=True):
        path.write_text("".join(json.dumps(asdict(item)) + "\n" for item in items), encoding="utf-8")
    ordered, scrambled = map(make, paths)
    assert scrambled.state() == ordered.state()
    assert scrambled.events() == ordered.events()
