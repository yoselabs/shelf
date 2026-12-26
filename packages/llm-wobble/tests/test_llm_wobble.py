from __future__ import annotations

import json
import logging
from typing import cast, override

import pytest
from llm_wobble import (
    ParseError,
    WobblePolicy,
    WobbleSkip,
    WobbleTolerance,
    _first_json_object,
    bind,
    emit_wobble,
    is_double_escaped,
    parse_list_with_policy,
    parse_with_policy,
    recovered_fields,
    strip_all_fenced_blocks,
    strip_fenced_json,
    unwrap,
)

_TEST_LOGGER = logging.getLogger("llm_wobble_test")


def _resolve(parsed: dict[str, object], field: str, policy: WobblePolicy) -> object:
    wobbled = parse_with_policy(
        json.dumps(parsed),
        policies={field: policy},
        into=lambda d: d.get(field),
        boundary="test",
        model="m",
        logger=_TEST_LOGGER,
    )
    return unwrap(wobbled)


def _events(caplog: pytest.LogCaptureFixture) -> list[logging.LogRecord]:
    return [r for r in caplog.records if r.getMessage() == "llm_wobble"]


def test_strict_present_returns_value() -> None:
    assert _resolve({"x": 5}, "x", WobblePolicy(WobbleTolerance.STRICT)) == 5


def test_strict_missing_raises_parse_error() -> None:
    with pytest.raises(ParseError, match="missing required field"):
        _resolve({}, "x", WobblePolicy(WobbleTolerance.STRICT))


def test_derive_calls_callable_and_logs(caplog: pytest.LogCaptureFixture) -> None:
    policy = WobblePolicy(WobbleTolerance.DERIVE, derive=lambda p: cast("int", p["base"]) * 2)
    with caplog.at_level(logging.WARNING, logger=_TEST_LOGGER.name):
        out = _resolve({"base": 3}, "x", policy)
    assert out == 6
    events = _events(caplog)
    assert len(events) == 1
    assert events[0].fields["field"] == "x"  # pyrefly: ignore[missing-attribute]
    assert events[0].fields["tolerance"] == "derive"  # pyrefly: ignore[missing-attribute]


def test_default_substitutes_and_logs(caplog: pytest.LogCaptureFixture) -> None:
    with caplog.at_level(logging.WARNING, logger=_TEST_LOGGER.name):
        out = _resolve({}, "x", WobblePolicy(WobbleTolerance.DEFAULT, default="fallback"))
    assert out == "fallback"
    events = _events(caplog)
    assert len(events) == 1
    assert events[0].fields["tolerance"] == "default"  # pyrefly: ignore[missing-attribute]


def test_skip_raises_wobbleskip_and_logs(caplog: pytest.LogCaptureFixture) -> None:
    with caplog.at_level(logging.WARNING, logger=_TEST_LOGGER.name), pytest.raises(WobbleSkip):
        _resolve({}, "x", WobblePolicy(WobbleTolerance.SKIP))
    events = _events(caplog)
    assert len(events) == 1
    assert events[0].fields["tolerance"] == "skip"  # pyrefly: ignore[missing-attribute]


def test_optional_substitutes_without_logging(caplog: pytest.LogCaptureFixture) -> None:
    with caplog.at_level(logging.WARNING, logger=_TEST_LOGGER.name):
        out = _resolve({}, "x", WobblePolicy(WobbleTolerance.OPTIONAL, default=()))
    assert out == ()
    assert _events(caplog) == []


def test_optional_and_default_differ_on_the_same_absent_field(caplog: pytest.LogCaptureFixture) -> None:
    absent: dict[str, object] = {}
    with caplog.at_level(logging.WARNING, logger=_TEST_LOGGER.name):
        lenient = _resolve(absent, "x", WobblePolicy(WobbleTolerance.OPTIONAL, default="empty"))
        quiet_events = len(_events(caplog))
        loud = _resolve(absent, "x", WobblePolicy(WobbleTolerance.DEFAULT, default="empty"))
    assert lenient == loud == "empty"
    assert quiet_events == 0
    assert len(_events(caplog)) == 1


def test_optional_present_value_wins_over_the_default() -> None:
    assert _resolve({"x": ["a"]}, "x", WobblePolicy(WobbleTolerance.OPTIONAL, default=())) == ["a"]


def test_optional_absence_is_not_a_recovered_field() -> None:
    wobbled = parse_with_policy(
        json.dumps({"a": 1}),
        policies={
            "a": WobblePolicy(WobbleTolerance.STRICT),
            "b": WobblePolicy(WobbleTolerance.OPTIONAL, default=None),
            "c": WobblePolicy(WobbleTolerance.DEFAULT, default=0),
        },
        into=dict,
        boundary="test",
        model="m",
    )
    assert recovered_fields(wobbled) == ("c",)


def test_bind_routes_events_to_the_bound_logger(caplog: pytest.LogCaptureFixture) -> None:
    funnel = bind(_TEST_LOGGER)
    with caplog.at_level(logging.WARNING):
        funnel.parse_with_policy(
            json.dumps({}),
            policies={"x": WobblePolicy(WobbleTolerance.DEFAULT, default=1)},
            into=dict,
            boundary="test",
            model="m",
        )
    rec = next(r for r in caplog.records if r.getMessage() == "llm_wobble")
    assert rec.name == _TEST_LOGGER.name


def test_bind_lets_an_explicit_logger_win() -> None:
    other = logging.getLogger("llm_wobble_other")
    funnel = bind(_TEST_LOGGER)
    seen: list[logging.LogRecord] = []

    class _Collect(logging.Handler):
        @override
        def emit(self, record: logging.LogRecord) -> None:
            seen.append(record)

    handler = _Collect()
    other.addHandler(handler)
    try:
        funnel.emit_wobble(boundary="test", field="x", tolerance=WobbleTolerance.DEFAULT, model="m", raw_excerpt="", logger=other)
    finally:
        other.removeHandler(handler)
    assert [r.name for r in seen] == [other.name]


def test_bind_forwards_parameters_it_never_names() -> None:
    funnel = bind(_TEST_LOGGER)
    wobbled = funnel.parse_list_with_policy(
        '[{"a": 1}]',
        item=dict,
        boundary="test",
        model="m",
    )
    assert unwrap(wobbled) == [{"a": 1}]


def test_null_value_treated_as_missing() -> None:
    assert _resolve({"x": None}, "x", WobblePolicy(WobbleTolerance.DEFAULT, default="ok")) == "ok"


def test_derive_without_callable_raises_parse_error() -> None:
    with pytest.raises(ParseError):
        _resolve({}, "x", WobblePolicy(WobbleTolerance.DERIVE))


def test_recovered_fields_names_the_recovery() -> None:
    wobbled = parse_with_policy(
        json.dumps({"a": 1}),
        policies={"a": WobblePolicy(WobbleTolerance.STRICT), "b": WobblePolicy(WobbleTolerance.DEFAULT, default=0)},
        into=dict,
        boundary="test",
        model="m",
    )
    assert recovered_fields(wobbled) == ("b",)


def test_strips_json_fence() -> None:
    wobbled = parse_with_policy(
        '```json\n{"x": 1}\n```',
        policies={"x": WobblePolicy(WobbleTolerance.STRICT)},
        into=lambda d: d["x"],
        boundary="test",
        model="m",
    )
    assert unwrap(wobbled) == 1


def test_recovers_first_object_from_trailing_prose(caplog: pytest.LogCaptureFixture) -> None:
    with caplog.at_level(logging.WARNING, logger="llm_wobble"):
        wobbled = parse_with_policy(
            '{"x": 1} and then some prose the model tacked on',
            policies={"x": WobblePolicy(WobbleTolerance.STRICT)},
            into=lambda d: d["x"],
            boundary="test",
            model="m",
        )
    assert unwrap(wobbled) == 1
    assert any(r.fields["field"] == "_envelope" for r in _events(caplog))  # pyrefly: ignore[missing-attribute]


def test_non_object_root_raises() -> None:
    with pytest.raises(ParseError, match="expected JSON object"):
        parse_with_policy("[1, 2, 3]", policies={}, into=dict, boundary="test", model="m")


def test_non_policied_fields_are_surfaced() -> None:
    wobbled = parse_with_policy(
        json.dumps({"x": 1, "extra": "kept"}),
        policies={"x": WobblePolicy(WobbleTolerance.STRICT)},
        into=dict,
        boundary="test",
        model="m",
    )
    assert unwrap(wobbled)["extra"] == "kept"


def test_raw_excerpt_bounded_in_log(caplog: pytest.LogCaptureFixture) -> None:
    huge = '{"pad": "' + "z" * 5000 + '"}'
    with caplog.at_level(logging.WARNING, logger="llm_wobble"):
        parse_with_policy(
            huge,
            policies={"x": WobblePolicy(WobbleTolerance.DEFAULT, default=0)},
            into=dict,
            boundary="test",
            model="m",
        )
    events = _events(caplog)
    assert len(events) == 1
    assert len(events[0].fields["raw"]) <= 200  # pyrefly: ignore[missing-attribute]


def test_parse_list_filters_malformed_and_logs_indices(caplog: pytest.LogCaptureFixture) -> None:
    with caplog.at_level(logging.WARNING, logger="llm_wobble"):
        wobbled = parse_list_with_policy(
            '[{"k": 1}, "not-an-object", {"k": 2}, {"drop": true}]',
            item=lambda d: d.get("k"),
            boundary="test",
            model="m",
        )
    assert unwrap(wobbled) == [1, 2]
    assert recovered_fields(wobbled) == ("1", "3")
    assert len(_events(caplog)) == 1


def test_parse_list_non_array_root_raises() -> None:
    with pytest.raises(ParseError, match="expected JSON array"):
        parse_list_with_policy('{"not": "a list"}', item=dict, boundary="test", model="m")


def test_first_json_object_extracts_leading_balanced_object() -> None:
    assert _first_json_object('{"a": 1} trailing junk') == '{"a": 1}'
    assert _first_json_object('pre {"a": {"b": 2}} post') == '{"a": {"b": 2}}'
    assert _first_json_object('{"s": "brace } inside"}') == '{"s": "brace } inside"}'
    assert _first_json_object("no object here") is None


def test_injected_logger_receives_events_not_default(caplog: pytest.LogCaptureFixture) -> None:
    injected = logging.getLogger("llm_wobble_test.injected")
    with caplog.at_level(logging.WARNING):
        emit_wobble(
            boundary="b",
            field="f",
            tolerance=WobbleTolerance.DEFAULT,
            model="m",
            raw_excerpt="raw",
            logger=injected,
        )
    rec = next((r for r in caplog.records if r.getMessage() == "llm_wobble"), None)
    assert rec is not None
    assert rec.name == "llm_wobble_test.injected"


def test_strip_fenced_json_removes_a_labelled_json_block() -> None:
    text = 'The page is a 404.\n\n```next_links\n[{"anchor":"x","url":"https://e.com"}]\n```\n'
    assert strip_fenced_json(text) == "The page is a 404."


def test_strip_fenced_json_removes_a_json_labelled_block() -> None:
    assert strip_fenced_json('answer\n\n```json\n{"a": 1}\n```') == "answer"


def test_strip_fenced_json_removes_an_unlabelled_json_block() -> None:
    assert strip_fenced_json("answer\n\n```\n[1, 2, 3]\n```") == "answer"


def test_strip_fenced_json_keeps_real_code_samples() -> None:
    text = "Use this:\n\n```python\nprint('hi')\n```\n\nDone."
    assert strip_fenced_json(text) == text.strip()


def test_strip_fenced_json_drops_malformed_json_too() -> None:
    assert strip_fenced_json('answer\n\n```json\n[{"a": 1,,,\n```') == "answer"


def test_strip_all_fenced_blocks_drops_everything() -> None:
    text = "answer\n\n```python\nprint(1)\n```"
    assert strip_all_fenced_blocks(text) == "answer"


def test_strip_fenced_json_handles_multiple_blocks() -> None:
    text = 'a\n\n```json\n{"x":1}\n```\n\nb\n\n```next_links\n[2]\n```\n\nc'
    assert strip_fenced_json(text) == "a\n\n\n\nb\n\n\n\nc"


def test_strip_fenced_json_is_a_noop_without_fences() -> None:
    assert strip_fenced_json("  just prose  ") == "just prose"


def test_strip_fenced_json_is_the_inverse_of_the_funnel() -> None:
    payload = 'The answer is 42.\n\n```json\n{"value": 42}\n```'
    prose = strip_fenced_json(payload)
    parsed = unwrap(
        parse_with_policy(
            payload,
            policies={"value": WobblePolicy(WobbleTolerance.STRICT)},
            into=lambda d: d,
            boundary="test",
            model="m",
        )
    )
    assert prose == "The answer is 42."
    assert parsed["value"] == 42


def test_a_document_collapsed_onto_one_line_is_caught() -> None:
    assert is_double_escaped("# Title\\n\\nA paragraph.\\n\\nAnother one.") is True


def test_escaped_quotes_count_too() -> None:
    assert is_double_escaped('He said \\"yes\\" and left.') is True


def test_plain_double_quotes_are_not_an_escape() -> None:
    assert is_double_escaped('A vendor blog is "asserted", never "measured".') is False


def test_prose_about_escape_sequences_is_not_caught() -> None:
    text = "Use \\n to break a line.\nUse \\t to indent.\nUse \\r on old systems.\n"
    assert is_double_escaped(text) is False


def test_a_single_escape_is_under_the_threshold() -> None:
    assert is_double_escaped("Write \\n for a newline.") is False


def test_empty_and_plain_text_are_not_caught() -> None:
    assert is_double_escaped("") is False
    assert is_double_escaped("a single line of ordinary text") is False
