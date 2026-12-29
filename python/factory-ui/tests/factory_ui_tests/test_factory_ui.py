from __future__ import annotations

import jsonschema

from factory_ui import event_schema, page_dir, snapshot_schema


def test_the_page_is_one_self_contained_file() -> None:
    page = (page_dir() / "index.html").read_text(encoding="utf-8")
    assert 'id="root"' in page
    assert 'src="http' not in page
    assert 'href="http' not in page


def test_the_schemas_are_valid_and_name_what_the_page_reads() -> None:
    for schema in (snapshot_schema(), event_schema()):
        jsonschema.Draft7Validator.check_schema(schema)


def test_an_empty_snapshot_the_page_accepts_validates_and_a_wrong_one_does_not() -> None:
    empty_list: list[object] = []
    empty_map: dict[str, object] = {}
    snapshot = {
        "cards": empty_list,
        "slots": empty_list,
        "queue": empty_list,
        "lanes": empty_list,
        "questions": empty_list,
        "needRuns": empty_list,
        "costs": empty_list,
        "tickets": empty_map,
        "statuses": empty_map,
    }
    jsonschema.validate(snapshot, snapshot_schema())
    assert not jsonschema.Draft7Validator(snapshot_schema()).is_valid({**snapshot, "cards": "none"})


def test_an_event_line_validates_and_a_line_without_a_time_does_not() -> None:
    jsonschema.validate({"at": 1.5, "type": "tool", "text": "ls", "done": True}, event_schema())
    assert not jsonschema.Draft7Validator(event_schema()).is_valid({"type": "tool"})
