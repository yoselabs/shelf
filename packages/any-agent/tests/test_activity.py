"""Activity: recorded Codex and Claude Code streams folded into display records with durations and waits, and the line codec."""

import json
from pathlib import Path

import pytest

from any_agent import events as ev
from any_agent.activity import Activity, Timeline, decode, encode, fold_commands
from any_agent.harnesses.claude import ClaudeHarness
from any_agent.harnesses.codex import CodexHarness
from any_agent.harnesses.opencode import OpenCodeHarness

GOLDEN = Path(__file__).resolve().parent / "golden"


def test_command_folding_retains_latest_finished_evidence_in_first_seen_order():
    timeline = Timeline("attempt:", output_cap=8)
    items = timeline.add(ev.Cmd(id="a", text="rg needle"), 1.0)
    items += timeline.add(ev.Msg(text="permission denied"), 2.0)
    items += timeline.add(ev.CmdEnd(id="a", text="rg needle", exit=1, out=""), 3.0)
    items += timeline.add(ev.CmdEnd(id=None, text="make", exit=None), 4.0)
    items += timeline.add(ev.CmdEnd(id="b", text="rg needle", exit=1, out="Permission denied" + "x" * 20), 5.0)
    items += timeline.add(ev.Cmd(id="open", text="make"), 6.0)
    items += timeline.add(ev.CmdEnd(id=None, text="test -f a", exit=1), 7.0)
    folded = fold_commands(iter([*items, items[2]]))
    assert len(folded) == 4
    assert [a.id for a in folded] == ["attempt:a", None, "attempt:b", None]
    first, unknown, denied, predicate = folded
    assert first.exit_meaning is not None
    assert (first.duration_ms, first.output, first.exit_meaning.kind, first.exit_meaning.reason) == (2000, "", "benign", "no_match")
    assert unknown.exit_meaning is None and unknown.output is None
    assert denied.output == "x" * 8 and denied.output_truncated
    assert denied.exit_meaning is not None
    assert denied.exit_meaning.kind == "failed" and denied.reason == "denied"
    assert predicate.exit_meaning is not None and predicate.exit_meaning.kind == "benign"
    assert [decode(encode(a)) for a in folded] == list(folded)


def test_command_meaning_uses_full_command_before_display_cut():
    text = "printf '" + "x" * 700 + "'; rg needle"
    (done,) = Timeline().add(ev.CmdEnd(id="a", text=text, exit=1), 1.0)
    assert done.text.endswith("; rg needle") and done.exit_meaning is not None and done.exit_meaning.kind == "benign"


def test_heredoc_keeps_both_ends_and_module_evidence_through_codec():
    text = "python3 <<'PY'\n" + "# filler\n" * 100 + "import PIL\nPY"
    timeline = Timeline(output_cap=1)
    (started,) = timeline.add(ev.Cmd(id="a", text=text), 1.0)
    (done,) = timeline.add(ev.CmdEnd(id="a", text=text, exit=1, out="ModuleNotFoundError: No module named 'PIL'"), 2.0)
    assert started.text == done.text
    assert len(done.text) == 600 and done.text.startswith("python3 <<'PY'\n") and done.text.endswith("import PIL\nPY")
    assert "…" in done.text and done.module == "PIL"
    back = decode(encode(done))
    assert back == done and back.exit_meaning is not None and back.exit_meaning.module == "PIL"


def replay(harness, name, step=2.0):
    """Every line of a golden stream arrives `step` seconds after the previous one."""
    timeline, found, now = Timeline(), [], 100.0
    for line in (GOLDEN / name).read_text().splitlines():
        now += step
        for event in harness.parse_line(line):
            found += timeline.add(event, now)
    return found


class TestCodex:
    def test_a_command_is_written_running_then_finished_with_its_duration_and_the_wait_before_it(self):
        found = [a for a in replay(CodexHarness(env={}), "codex_session.jsonl") if a.kind == "command"]
        assert [(a.state, a.text, a.id) for a in found] == [("running", "ls", "c1"), ("finished", "ls", "c1")]
        running, finished = found
        assert running.waited_ms is None
        assert finished.at == running.at
        assert finished.duration_ms == 4000  # the item.updated line sits between its start and its completion
        assert finished.exit_code == 0

    def test_a_message_follows_the_end_of_the_previous_action(self):
        found = replay(CodexHarness(env={}), "codex_session.jsonl")
        message = next(a for a in found if a.kind == "message")
        assert message.text == "done" and message.state == "finished" and message.waited_ms is not None

    def test_reasoning_text_is_a_think_line_and_unknown_lines_make_no_activity(self):
        found = replay(CodexHarness(env={}), "codex_session.jsonl")
        assert [a.text for a in found if a.kind == "think"] == ["plan the change"]
        assert "secret" not in " ".join(a.text for a in found)

    def test_a_retry_and_a_failure_are_waiting_and_error(self):
        kinds = {a.kind for a in replay(CodexHarness(env={}), "codex_reconnecting.jsonl")}
        assert "waiting" in kinds
        assert {a.kind for a in replay(CodexHarness(env={}), "codex_bad_request.jsonl")} >= {"error"}


class TestClaude:
    def test_bash_is_a_command_and_other_tools_are_tools_and_an_error_result_has_an_exit_code(self):
        found = replay(ClaudeHarness(env={}), "claude_session.jsonl")
        commands = [a for a in found if a.kind == "command" and a.state == "finished"]
        assert [(a.text, a.exit_code) for a in commands] == [("ls", None), ("git push", 1)]
        tool = next(a for a in found if a.kind == "tool" and a.state == "finished")
        assert (tool.name, tool.text) == ("Edit", "x.py")
        assert [a.text for a in found if a.kind == "message"] == ["let me look", "all done"]


class TestTimeline:
    @pytest.mark.parametrize("cap", [1, 8, 1500, 2000])
    def test_finished_command_keeps_a_bounded_tail_and_classifies_the_full_output(self, cap):
        output = "zsh: operation not permitted\n" + "字" * 2000
        timeline = Timeline(output_cap=cap)
        timeline.add(ev.Cmd(id="a", text="make"), 10.0)
        (done,) = timeline.add(ev.CmdEnd(id="a", text="make", exit=1, out=output), 12.5)
        assert done.output == output[-cap:]
        assert done.output_truncated is True
        assert done.reason == "denied"  # the diagnostic was outside the retained tail
        assert (done.duration_ms, done.exit_code) == (2500, 1)
        assert decode(encode(done)) == done

    @pytest.mark.parametrize("output", [None, "", "x" * 1500])
    def test_absent_empty_and_exactly_at_cap_output_remain_distinct(self, output):
        (done,) = Timeline().add(ev.CmdEnd(id="a", text="make", exit=None, out=output), 1.0)
        assert done.output == output and not done.output_truncated
        assert done.reason is None and done.exit_code is None
        encoded = json.loads(encode(done))
        assert ("out" in encoded) == (output is not None)
        assert "x" not in encoded and "reason" not in encoded
        assert decode(encode(done)) == done

    def test_the_default_output_tail_is_1500_characters(self):
        (done,) = Timeline().add(ev.CmdEnd(id=None, text="make", exit=0, out="prefix" + "x" * 1500), 1.0)
        assert done.output == "x" * 1500 and done.output_truncated
        assert done.reason == "ok" and json.loads(encode(done))["x"] == 0

    @pytest.mark.parametrize("cap", [0, -1])
    def test_a_nonpositive_output_cap_is_refused(self, cap):
        with pytest.raises(ValueError, match="output_cap"):
            Timeline(output_cap=cap)

    def test_a_harness_measured_duration_wins_over_ours(self):
        timeline = Timeline()
        timeline.add(ev.Cmd(id="a", text="make"), 10.0)
        (done,) = timeline.add(ev.CmdEnd(id="a", text="make", exit=2, secs=1.5), 30.0)
        assert (done.duration_ms, done.exit_code, done.at) == (1500, 2, 10.0)

    def test_a_finish_without_a_start_is_still_one_record(self):
        (done,) = Timeline().add(ev.CmdEnd(id="a", text="make", exit=0), 30.0)
        assert (done.at, done.duration_ms) == (30.0, None)

    def test_a_shell_wrapper_is_not_shown(self):
        wrapped = ("/run/bin/bash -lc 'ls -la'", "sh -c \"echo 'a b'\"", "bash -lc", "ls -la")
        assert [Timeline().add(ev.Cmd(id="a", text=t), 1.0)[0].text for t in wrapped] == ["ls -la", "echo 'a b'", "bash -lc", "ls -la"]

    def test_thinking_is_a_line_only_when_the_harness_gave_words(self):
        timeline = Timeline()
        (found,) = timeline.add(ev.Think(text="check the schema first"), 5.0)
        assert (found.kind, found.state, found.text) == ("think", "finished", "check the schema first")
        assert timeline.add(ev.Think(text="  "), 6.0) == []  # a redacted or empty block invents no line

    def test_text_is_cut_to_its_cap(self):
        (found,) = Timeline().add(ev.Msg(text="x" * 5000), 1.0)
        assert len(found.text) == 2000 and found.text.endswith("…")


class TestCodec:
    def test_old_records_and_unknown_new_keys_decode_without_invented_evidence(self):
        a = decoded('{"k":"command","s":"finished","at":1,"t":"make","future":42}')
        assert a.output is None and not a.output_truncated and a.reason is None

    @pytest.mark.parametrize(
        "fields",
        [
            {"out": 42, "out_cut": "true", "reason": "future"},
            {"out": None, "out_cut": 1, "reason": ["denied"]},
        ],
    )
    def test_malformed_optional_command_evidence_is_unknown(self, fields):
        a = decoded(json.dumps({"k": "command", "s": "finished", "at": 1, "t": "make", **fields}))
        assert a.output is None and not a.output_truncated and a.reason is None

    def test_a_record_round_trips(self):
        a = Activity(kind="tool", state="finished", at=12.5, text="x.py", id="t", name="Edit", waited_ms=7, duration_ms=9, exit_code=0)
        assert decode(encode(a)) == a

    def test_anything_else_decodes_to_none(self):
        for line in (
            "",
            "[truncated]",
            "{",
            "[]",
            '{"k":"command"}',
            '{"k":"nope","s":"running","at":1,"t":""}',
            '{"k":"message","s":"finished","at":true,"t":""}',
        ):
            assert decode(line) is None


def decoded(line):
    found = decode(line)
    assert found is not None
    return found


class TestHostileLines:
    def test_a_time_that_is_not_finite_is_not_a_record(self):
        for at in ("NaN", "Infinity", "-Infinity", "1e999", "1" + "0" * 400):
            assert decode(f'{{"k":"message","s":"finished","at":{at},"t":"x"}}') is None

    def test_counts_are_whole_non_negative_and_bounded(self):
        a = decoded('{"k":"command","s":"finished","at":1,"t":"x","w":2.6,"d":-5,"x":1}')
        assert (a.waited_ms, a.duration_ms, a.exit_code) == (3, 0, 1)
        b = decoded('{"k":"command","s":"finished","at":1,"t":"x","w":NaN,"d":1e30}')
        assert (b.waited_ms, b.duration_ms) == (None, 10**12)
        assert decoded('{"k":"command","s":"finished","at":1,"t":"x","d":"7"}').duration_ms is None

    def test_an_id_and_a_name_are_capped_on_both_sides(self):
        a = Activity(kind="tool", state="running", at=1.0, text="t", id="i" * 500, name="n" * 500)
        back = decoded(encode(a))
        assert back.id is not None and (len(back.id), len(back.name)) == (200, 200)
        assert len(decoded(f'{{"k":"tool","s":"running","at":1,"t":"x","id":"{"j" * 900}"}}').id or "") == 200


class TestScope:
    def test_two_runs_that_restart_ids_do_not_share_one(self):
        first, second = Timeline("a:"), Timeline("b:")
        one = first.add(ev.Cmd(id="item_1", text="ls"), 1.0)[0]
        two = second.add(ev.Cmd(id="item_1", text="pwd"), 2.0)[0]
        assert one.id == "a:item_1" and two.id == "b:item_1"
        (done,) = second.add(ev.CmdEnd(id="item_1", text="pwd", exit=0), 3.0)
        assert done.id == "b:item_1" and done.duration_ms == 1000


@pytest.mark.parametrize(
    ("harness", "name", "expected"),
    [
        (CodexHarness, "codex_session.jsonl", [("a b", 0, "ok")]),
        (ClaudeHarness, "claude_session.jsonl", [("a b", None, None), ("denied", 1, "failed")]),
        (OpenCodeHarness, "opencode_session.jsonl", [("done", 0, "ok"), ("cat: Operation not permitted", 1, "denied")]),
    ],
)
def test_each_harness_command_output_reaches_the_activity_reader(harness, name, expected):
    commands = [a for a in replay(harness(env={}), name) if a.kind == "command" and a.state == "finished"]
    assert [(a.output, a.exit_code, a.reason) for a in commands] == expected
    assert [decode(encode(a)) for a in commands] == commands


@pytest.mark.parametrize("output", [None, "", "diagnostic"])
def test_claude_preserves_absent_and_empty_command_output(output):
    harness, timeline = ClaudeHarness(env={}), Timeline()
    start = {"type": "assistant", "message": {"content": [{"type": "tool_use", "id": "a", "name": "Bash", "input": {"command": "make"}}]}}
    result = {"type": "tool_result", "tool_use_id": "a", **({} if output is None else {"content": output})}
    for event in harness.parse_line(json.dumps(start)):
        timeline.add(event, 1.0)
    (event,) = harness.parse_line(json.dumps({"type": "user", "message": {"content": [result]}}))
    (done,) = timeline.add(event, 2.0)
    assert done.output == output


@pytest.mark.parametrize("output", [None, "", "diagnostic"])
def test_opencode_preserves_absent_and_empty_command_output(output):
    state = {"status": "completed", "input": {"command": "make"}, **({} if output is None else {"output": output})}
    line = {"type": "tool_use", "part": {"callID": "a", "tool": "bash", "state": state}}
    (event,) = OpenCodeHarness(env={}).parse_line(json.dumps(line))
    (done,) = Timeline().add(event, 1.0)
    assert done.output == output
