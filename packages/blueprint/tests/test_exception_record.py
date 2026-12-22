"""`ExceptionRecord`: one parser and writer for the shapes a repo records an exception in, with its kind (ADR 0042)."""

from __future__ import annotations

from datetime import UTC, date, datetime

import pytest
from blueprint import stdlib_shadow
from blueprint.exemption import ExceptionRecord, Kind, Shape

TODAY = date(2026, 12, 23)
_END = date(2027, 1, 15)


@pytest.mark.parametrize(
    ("shape", "entry", "want"),
    [
        (Shape.OVERRIDE, {"id": "stack.x", "scope": " a ", "expires": _END}, ("stack.x", "a", Kind.DISAGREEMENT, _END)),
        (Shape.OVERRIDE, {"id": "detection", "scope": "evals", "expires": "2027-01-15"}, ("detection", "evals", Kind.FACT, _END)),
        (Shape.WAIVER, {"id": " gate.x ", "until": "2027-01-15"}, ("gate.x", "", Kind.DISAGREEMENT, _END)),
        (Shape.IGNORE, {"path": "evals", "expires": _END}, ("detection", "evals", Kind.FACT, _END)),
        (Shape.SHARED, {"path": "schema", "reason": "r"}, ("", "schema", Kind.FACT, None)),
        (Shape.BASELINE, {"name": "ruff", "until": None}, ("", "ruff", Kind.DEBT, None)),
    ],
)
def test_each_table_shape_reads_its_own_keys(shape: Shape, entry: dict[str, object], want: tuple[object, ...]) -> None:
    got = shape.parse(entry)
    assert (got.row, got.subject, got.kind, got.until) == want


@pytest.mark.parametrize(
    ("entry", "reason", "kind", "until"),
    [
        ("kept on purpose", "kept on purpose", Kind.FACT, None),
        ({"reason": "r"}, "r", Kind.FACT, None),
        ({"reason": "r", "until": _END}, "r", Kind.DEBT, _END),
        ({"reason": "r", "until": "2027-01-15"}, "r", Kind.DEBT, _END),
        ({"reason": "r", "until": datetime(2027, 1, 15, 12, tzinfo=UTC)}, "r", Kind.DEBT, _END),
        (3, "", Kind.FACT, None),
    ],
)
def test_an_allow_entry_is_a_bare_reason_or_a_table(entry: object, reason: str, kind: Kind, until: date | None) -> None:
    got = Shape.ALLOW.parse(entry, subject="a/b.py", row="stack.hidden-files")
    assert (got.reason, got.kind, got.until, got.subject, got.row) == (reason, kind, until, "a/b.py", "stack.hidden-files")


def test_a_quoted_date_in_an_allow_file_runs_out_like_any_other() -> None:
    found = {"a/json.py": "json"}
    lines = stdlib_shadow.problems(found, {"a/json.py": {"reason": "r", "until": "2026-12-01"}}, TODAY)
    assert any("ran out on 2026-12-01" in line for line in lines)


@pytest.mark.parametrize(
    ("record", "why"),
    [
        (ExceptionRecord(Shape.WAIVER, "g", decided_by="agent"), 'decided_by is not "owner"'),
        (ExceptionRecord(Shape.WAIVER, "g", decided_by="owner"), "no confirmed_on date"),
        (ExceptionRecord(Shape.OVERRIDE, "g", decided_by="owner", confirmed_on=_END), "confirmed_on 2027-01-15 is in the future"),
        (ExceptionRecord(Shape.OVERRIDE, "g", decided_by="owner", confirmed_on=TODAY), None),
        (ExceptionRecord(Shape.OVERRIDE, "detection", "evals"), None),
        (ExceptionRecord(Shape.BASELINE, subject="ruff"), None),
        (ExceptionRecord(Shape.SHARED, subject="schema"), None),
    ],
)
def test_only_a_disagreement_needs_the_owners_yes(record: ExceptionRecord, why: str | None) -> None:
    assert record.unconfirmed(TODAY) == why


def test_an_override_is_written_as_the_table_to_paste() -> None:
    record = ExceptionRecord(Shape.OVERRIDE, "shell.x", "a.sh", "why", until=_END)
    assert record.toml() == ('[[override]]\nid = "shell.x"\nscope = "a.sh"\nreason = "why"\ndecided_by = "agent"\nexpires = 2027-01-15')
    assert ExceptionRecord(Shape.OVERRIDE, "shell.x", reason="why", adr="0042").toml().endswith('adr = "0042"')


def test_a_waiver_is_written_with_quoted_dates_and_no_decider() -> None:
    record = ExceptionRecord(Shape.WAIVER, "gate.x", reason="why", since=TODAY, until=_END)
    assert record.toml() == ('[[tool.blueprint.waivers]]\nid = "gate.x"\nreason = "why"\nsince = "2026-12-23"\nuntil = "2027-01-15"')


@pytest.mark.parametrize("shape", [Shape.OVERRIDE, Shape.WAIVER])
def test_the_writer_never_writes_the_owners_yes(shape: Shape) -> None:
    for record in (
        ExceptionRecord(shape, "g", reason="r", until=_END, decided_by="owner"),
        ExceptionRecord(shape, "g", reason="r", until=_END, confirmed_on=TODAY),
    ):
        with pytest.raises(ValueError, match="owner"):
            record.toml()
