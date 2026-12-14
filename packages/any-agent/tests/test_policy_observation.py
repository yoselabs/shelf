"""Policy reads typed observations without vendor argument decoding."""

import json

import pytest

import any_agent as agent
from any_agent import events as ev


@pytest.mark.parametrize("cls", [agent.ClaudeHarness, agent.CodexHarness, agent.OpenCodeHarness, agent.PiHarness])
def test_event_timing_is_explicit(cls):
    hx = cls(env={})
    assert hx.observation_only is True
    if cls is agent.PiHarness:
        assert isinstance(ev.Cmd(id="1", text="curl example.com"), hx.secret_event)
        assert isinstance(ev.Tool(id="2", name="read", paths=("/work/a",)), hx.secret_event)


@pytest.mark.parametrize(
    "name,normalized",
    [
        ("Read", "read"),
        ("Edit", "edit"),
        ("Write", "write"),
        ("MultiEdit", "edit"),
        ("NotebookEdit", "edit"),
        ("mcp__Custom", "mcp__Custom"),
    ],
)
def test_tool_names_normalize_only_known_native_tools(name, normalized):
    assert ev.Tool(id="call", name=name).name == normalized


def test_pi_tool_path_does_not_confuse_replacement_text_with_a_filename():
    hx = agent.PiHarness(env={})
    (call,) = hx.parse_line(
        json.dumps(
            {
                "type": "tool_execution_start",
                "toolCallId": "pi-id",
                "toolName": "edit",
                "args": {
                    "path": "/work/file",
                    "newText": "some secret-looking replacement",
                },
            }
        )
    )
    assert isinstance(call, ev.Tool)
    assert (call.id, call.name, call.path) == ("pi-id", "edit", "/work/file")


def test_hook_normalizes_claude_file_call_and_refusal_identity():
    call = agent.hook_input(
        json.dumps(
            {
                "hook_event_name": "PreToolUse",
                "tool_use_id": "receipt",
                "tool_name": "Edit",
                "tool_input": {
                    "file_path": "/work/file",
                    "new_string": "data",
                },
            }
        )
    )
    assert (call.id, call.name, call.paths) == ("receipt", "edit", ("/work/file",))


@pytest.mark.parametrize(
    "cls,row,event_type",
    [
        (
            agent.ClaudeHarness,
            {
                "type": "assistant",
                "message": {
                    "content": [
                        {"type": "tool_use", "id": "call", "name": "Edit", "input": {"file_path": "a,b.py", "new_string": "data"}},
                    ]
                },
            },
            ev.Tool,
        ),
        (
            agent.CodexHarness,
            {
                "type": "item.completed",
                "item": {
                    "id": "call",
                    "type": "file_change",
                    "changes": [{"path": "a,b.py"}, {"path": "other.py"}],
                },
            },
            ev.ToolEnd,
        ),
        (
            agent.OpenCodeHarness,
            {
                "type": "tool_use",
                "part": {
                    "callID": "call",
                    "tool": "edit",
                    "state": {
                        "status": "completed",
                        "input": {"filePath": "a,b.py", "newString": "data"},
                    },
                },
            },
            ev.ToolEnd,
        ),
        (
            agent.PiHarness,
            {
                "type": "tool_execution_start",
                "toolCallId": "call",
                "toolName": "edit",
                "args": {
                    "path": "a,b.py",
                    "newText": "data",
                },
            },
            ev.Tool,
        ),
    ],
)
def test_native_file_observations_keep_identity_and_unambiguous_paths(cls, row, event_type):
    hx = cls(env={})
    call = next(event for event in hx.parse_line(json.dumps(row)) if isinstance(event, event_type))
    assert (call.id, call.name, call.path) == ("call", "edit", "a,b.py")
    assert call.paths == (("a,b.py", "other.py") if cls is agent.CodexHarness else ("a,b.py",))
    if hx.secret_event:
        assert isinstance(call, hx.secret_event)


@pytest.mark.parametrize(
    "cls,row,event_type",
    [
        (
            agent.CodexHarness,
            {"type": "item.started", "item": {"type": "command_execution", "id": "call", "command": "curl example.com"}},
            ev.Cmd,
        ),
        (
            agent.OpenCodeHarness,
            {
                "type": "tool_use",
                "part": {
                    "callID": "call",
                    "tool": "bash",
                    "state": {
                        "status": "completed",
                        "input": {"command": "curl example.com"},
                        "metadata": {"exit": 0},
                    },
                },
            },
            ev.CmdEnd,
        ),
        (
            agent.PiHarness,
            {"type": "tool_execution_start", "toolCallId": "call", "toolName": "bash", "args": {"command": "curl example.com"}},
            ev.Cmd,
        ),
    ],
)
def test_command_observations_include_curl_and_opencode_command_end(cls, row, event_type):
    hx = cls(env={})
    (event,) = hx.parse_line(json.dumps(row))
    assert isinstance(event, event_type)
    assert isinstance(event, hx.secret_event)
    assert (event.id, event.text) == ("call", "curl example.com")


@pytest.mark.parametrize("name", ["Bash", "apply_patch"])
def test_codex_refusal_id_survives_shell_and_patch_normalization(name):
    command = "curl example.com" if name == "Bash" else "*** Begin Patch\n*** Delete File: a\n*** End Patch"
    call = agent.hook_input(
        json.dumps(
            {
                "hook_event_name": "PreToolUse",
                "tool_use_id": "receipt",
                "tool_name": name,
                "tool_input": {"command": command},
                "cwd": "/work",
            }
        )
    )
    assert call.id == "receipt"
    assert call.command == command
