from __future__ import annotations

import json
from pathlib import Path
from typing import TYPE_CHECKING

import pytest

from beads_client import Bd, BdError
from beads_client.testing import FakeBdRunner

if TYPE_CHECKING:
    from beads_client.testing import Script

FIXTURES = Path(__file__).parent / "fixtures"


def fixture(name: str) -> str:
    return (FIXTURES / name).read_text(encoding="utf-8")


def test_show_parses_recorded_bd_json(bd: Bd, script: Script) -> None:
    script.say(fixture("show.json"))
    bead = bd.show("zz-6q8")
    assert bead is not None
    assert (bead.id, bead.title, bead.status, bead.priority) == ("zz-6q8", "T one", "open", 2)
    assert script.calls == [["bd", "--actor", "tester", "show", "zz-6q8", "--json"]]


def test_show_unknown_bead_is_none(bd: Bd, script: Script) -> None:
    script.say(fixture("not_found.json"), err="Issue zz-x not found", code=1)
    assert bd.show("zz-x") is None


def test_show_empty_list_reply_is_malformed(bd: Bd, script: Script) -> None:
    script.say("[]")
    with pytest.raises(BdError) as caught:
        bd.show("zz-x")
    assert caught.value.kind == "malformed"


@pytest.mark.parametrize("out", ["", "not json", '{"no": "id"}', '[{"id": ""}]', "[1]"])
def test_show_malformed_reply_raises_never_absence(bd: Bd, script: Script, out: str) -> None:
    script.say(out)
    with pytest.raises(BdError) as e:
        bd.show("zz-1")
    assert e.value.kind == "malformed"


def test_show_unreachable_bd_raises(bd: Bd, script: Script) -> None:
    script.say(err="Error: database busy", code=1)
    with pytest.raises(BdError) as e:
        bd.show("zz-1")
    assert e.value.kind == "other"


def test_show_missing_binary(bd: Bd, script: Script) -> None:
    script.say(err="bd: No such file", code=127)
    with pytest.raises(BdError) as e:
        bd.show("zz-1")
    assert e.value.kind == "missing_binary"


def test_timeout(bd: Bd, script: Script) -> None:
    script.say(err="bd: no answer in 5s", code=124)
    with pytest.raises(BdError) as e:
        bd.find()
    assert e.value.kind == "timeout"


def test_list_and_ready_empty_output_is_no_rows(bd: Bd, script: Script) -> None:
    script.say("").say("  \n")
    assert bd.find() == []
    assert bd.ready() == []


def test_find_argv(bd: Bd, script: Script) -> None:
    script.say(f"[{fixture('show.json').strip()[1:-1]}]")
    assert [b.id for b in bd.find(status="open", label="shelf", include_closed=True)] == ["zz-6q8"]
    assert script.calls[0][3:] == ["list", "-n", "0", "--all", "--status", "open", "--label", "shelf", "--json"]


def test_list_dependency_shapes_are_normalised(bd: Bd, script: Script) -> None:
    script.say(
        '[{"id": "a-1", "dependencies": [{"depends_on_id": "a-0", "type": "blocks"}, {"id": "a-9", "dependency_type": "parent-child"}]}]'
    )
    deps = bd.find()[0].dependencies
    assert [(d.id, d.type) for d in deps] == [("a-0", "blocks"), ("a-9", "parent-child")]


def test_comments(bd: Bd, script: Script) -> None:
    script.say(fixture("comments.json"))
    assert [(c.author, c.text) for c in bd.comments("zz-6q8")] == [("tester", "hi")]


def test_comments_malformed(bd: Bd, script: Script) -> None:
    script.say('{"oops": 1}')
    with pytest.raises(BdError):
        bd.comments("zz-6q8")


def test_version_gate(bd: Bd, script: Script) -> None:
    script.say(fixture("version.json"))
    assert bd.check_version() == "1.3.1"
    script.say('{"version": "1.4.0"}')
    with pytest.raises(BdError) as e:
        bd.check_version()
    assert e.value.kind == "version"
    script.say('{"version": "1.2.9"}')
    with pytest.raises(BdError):
        bd.check_version()


def test_at_asks_another_tracker(script: Script) -> None:
    seen: list[str | None] = []

    def run(argv: list[str], cwd: str | None):
        seen.append(cwd)
        return script(argv, cwd)

    Bd("t", exe="bd", run=run).at("/x").ready()
    assert seen == ["/x"]


@pytest.mark.parametrize(
    ("field", "value"),
    [
        pytest.param("title", None, id="rest-026-0"),
        pytest.param("title", 1, id="rest-026-1"),
        pytest.param("description", None, id="rest-026-5"),
        pytest.param("description", 1, id="rest-026-6"),
        pytest.param("acceptance_criteria", None, id="rest-026-10"),
        pytest.param("acceptance_criteria", 1, id="rest-026-11"),
    ],
)
def test_present_consumed_text_is_never_silently_erased(bd: Bd, script: Script, field: str, value: object) -> None:
    script.say(json.dumps([{"id": "a-1", field: value}]))
    with pytest.raises(BdError) as caught:
        bd.show("a-1")
    assert caught.value.kind == "malformed"


@pytest.mark.parametrize(
    "dependencies",
    [
        pytest.param(None, id="rest-023-0"),
        pytest.param([None], id="rest-023-3"),
        pytest.param([{}], id="rest-023-5"),
        pytest.param([{"id": "a-0"}], id="rest-023-6"),
        pytest.param([{"type": "blocks"}], id="rest-023-7"),
        pytest.param([{"id": "", "type": "blocks"}], id="rest-023-8"),
        pytest.param([{"id": "   ", "type": "blocks"}], id="rest-023-9"),
        pytest.param([{"id": "a-0", "type": ""}], id="rest-023-10"),
        pytest.param([{"id": "a-0", "type": 1}], id="rest-023-11"),
        pytest.param([{"id": "a-0", "type": "blocks", "title": None}], id="rest-023-12"),
        pytest.param([{"id": "a-0", "type": "blocks", "status": []}], id="rest-023-13"),
        pytest.param([{"id": 1, "depends_on_id": "a-0", "type": "blocks"}], id="rest-023-14"),
        pytest.param([{"id": "a-0", "dependency_type": None, "type": "blocks"}], id="rest-023-15"),
    ],
)
def test_malformed_dependencies_are_never_dropped(bd: Bd, script: Script, dependencies: object) -> None:
    script.say(json.dumps([{"id": "a-1", "dependencies": dependencies}]))
    with pytest.raises(BdError) as caught:
        bd.show("a-1")
    assert caught.value.kind == "malformed"


@pytest.mark.parametrize("rows", [[{"id": "a-2"}], [{"id": "a-1"}, {"id": "a-2"}], [{"id": "a-1"}, {"id": "a-1"}]])
def test_show_requires_one_row_matching_the_requested_identity(bd: Bd, script: Script, rows: list[dict[str, str]]) -> None:
    script.say(json.dumps(rows))
    with pytest.raises(BdError) as caught:
        bd.show("a-1")
    assert caught.value.kind == "malformed"


def test_omitted_optional_fields_keep_the_documented_empty_defaults(bd: Bd, script: Script) -> None:
    script.say('{"id":"a-1","future_key":42}')
    bead = bd.show("a-1")
    assert bead is not None
    assert (bead.title, bead.description, bead.acceptance_criteria, bead.dependencies) == ("", "", "", ())


@pytest.mark.parametrize("kind", ["blocks", "parent-child", "related", "custom-relationship"])
def test_show_preserves_dependency_relationships_and_optional_details(bd: Bd, script: Script, kind: str) -> None:
    script.say(
        json.dumps(
            [
                {
                    "id": "a-1",
                    "dependencies": [
                        {"id": "a-0", "dependency_type": kind, "title": "  Raw target title  ", "status": "closed"},
                        {"depends_on_id": "a-parent", "type": "parent-child"},
                    ],
                }
            ]
        )
    )
    bead = bd.show("a-1")
    assert bead is not None
    assert [(d.id, d.type, d.title, d.status) for d in bead.dependencies] == [
        ("a-0", kind, "  Raw target title  ", "closed"),
        ("a-parent", "parent-child", "", ""),
    ]


@pytest.mark.parametrize(
    ("out", "err"),
    [
        ("", "database not found"),
        ('{"error":"table not found"}', ""),
        ("", "no issue table is available: database unavailable"),
        ('{"error":"no issues found matching the provided IDs"}', "database not found"),
        ("", "Issue zz-x not found\nError: connection refused"),
        ('{"error":"backend unavailable"}', "Issue zz-x not found"),
    ],
)
def test_backend_failures_and_mixed_diagnostics_never_become_absent(bd: Bd, script: Script, out: str, err: str) -> None:
    script.say(out, err=err, code=1)
    with pytest.raises(BdError) as caught:
        bd.show("zz-x")
    assert caught.value.kind == "other"
    assert err in caught.value.text


def test_find_filters_on_the_external_ref_and_reads_it_back(bd: Bd, script: Script) -> None:
    script.say('[{"id": "z-1", "title": "T", "external_ref": "kb:a", "comment_count": 2}]')
    [bead] = bd.find(include_closed=True, external_ref="kb:a")
    assert script.calls[0][3:] == ["list", "-n", "0", "--all", "--external-ref", "kb:a", "--json"]
    assert (bead.external_ref, bead.comment_count) == ("kb:a", 2)


def test_a_bead_with_no_ref_or_count_reads_as_empty_and_zero(bd: Bd, script: Script) -> None:
    script.say(fixture("show.json"))
    bead = bd.show("zz-6q8")
    assert bead is not None
    assert (bead.external_ref, bead.comment_count) == ("", 0)


def _row(title: str, status: str, when: str, description: str = "d") -> dict[str, object]:
    return {"CommitHash": when, "CommitDate": when, "Issue": {"id": "z-1", "title": title, "description": description, "status": status}}


def test_history_is_the_states_oldest_first_without_the_commits_that_changed_nothing(bd: Bd, script: Script) -> None:
    newest_first = [_row("B", "open", "t3"), _row("B", "open", "t2"), _row("A", "open", "t1"), _row("A", "open", "t0")]
    script.say(json.dumps(newest_first))
    assert [(r.title, r.status) for r in bd.history("z-1")] == [("A", "open"), ("B", "open")]
    assert script.calls[0][3:] == ["history", "z-1", "--json"]


@pytest.mark.parametrize("out", ["", "{}", "[1]", '[{"Issue": 3}]'])
def test_history_malformed_reply_raises(bd: Bd, script: Script, out: str) -> None:
    script.say(out)
    with pytest.raises(BdError) as e:
        bd.history("z-1")
    assert e.value.kind == "malformed"


def test_history_reads_the_acceptance_criteria_and_a_change_of_only_that_is_a_state(bd: Bd, script: Script) -> None:
    def row(when: str, acceptance: str) -> dict[str, object]:
        issue = {"id": "z-1", "title": "A", "description": "d", "status": "open", "acceptance_criteria": acceptance}
        return {"CommitHash": when, "CommitDate": when, "Issue": issue}

    script.say(json.dumps([row("t1", "new"), row("t0", "old")]))
    assert [r.acceptance_criteria for r in bd.history("z-1")] == ["old", "new"]


def test_a_workspace_is_a_tracker(bd: Bd, script: Script) -> None:
    script.say(fixture("where_present.json"))
    assert bd.has_tracker() is True
    assert script.calls == [["bd", "--actor", "tester", "where", "--json"]]


def test_no_workspace_is_no_tracker_not_an_error(bd: Bd, script: Script) -> None:
    script.say(fixture("where_absent.json"), code=1)
    assert bd.has_tracker() is False


def test_an_empty_tracker_is_still_a_tracker(bd: Bd, script: Script) -> None:
    script.say(fixture("where_present.json")).say("[]")
    assert bd.has_tracker() is True
    assert bd.find() == []


def test_the_probe_only_ever_asks_where(bd: Bd, script: Script) -> None:
    script.say(fixture("where_absent.json"), code=1)
    bd.has_tracker()
    assert [call[3] for call in script.calls] == ["where"]


@pytest.mark.parametrize(
    ("out", "err", "code"),
    [("", "Error: database busy", 1), ('{"error": "something_else"}', "", 1), ("", "", 0), ("[]", "", 0), ('{"path": ""}', "", 0)],
    ids=["busy", "other-error", "empty-ok", "wrong-shape", "empty-path"],
)
def test_anything_else_is_a_failure_never_absence(bd: Bd, script: Script, out: str, err: str, code: int) -> None:
    script.say(out, err=err, code=code)
    with pytest.raises(BdError):
        bd.has_tracker()


def test_the_fake_runner_has_a_tracker() -> None:
    assert Bd("tester", exe="bd", run=FakeBdRunner()).has_tracker() is True
