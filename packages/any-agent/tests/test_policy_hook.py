"""A supplied Codex policy blocks before execution; its wire values survive normalization."""

import json
import tomllib
from pathlib import Path

import pytest

from any_agent import CodexAccess, CodexHarness, LaunchInputs, PolicyHook
from any_agent.policy_hook import HookCall, deny, hook_input


@pytest.mark.parametrize(
    ("fixture", "expected"),
    [
        ("codex_hook_shell.json", HookCall(tool="shell", command="touch DENYME_fresh", paths=(), id="captured-call", name="shell")),
        (
            "codex_hook_patch.json",
            HookCall(
                tool="patch",
                command="*** Begin Patch\n*** Add File: DENYME_patch.txt\n+hello\n*** End Patch",
                paths=("/work/DENYME_patch.txt",),
                id="captured-call",
                name="edit",
            ),
        ),
        (
            "codex_hook_intercepted_patch.json",
            HookCall(
                tool="patch",
                command="*** Begin Patch\n*** Add File: intercepted.txt\n+hello\n*** End Patch",
                paths=("/work/intercepted.txt",),
                id="captured-call",
                name="edit",
            ),
        ),
    ],
)
def test_captured_tool_inputs(fixture: str, expected: HookCall) -> None:
    assert hook_input((Path(__file__).parent / "golden" / fixture).read_text()) == expected


def test_patch_paths_include_moves_and_deletions_without_reading_files() -> None:
    command = "*** Begin Patch\n*** Update File: a\n*** Move to: b\n@@\n-x\n+y\n*** Delete File: ../c\n*** End Patch"
    raw = json.dumps({"hook_event_name": "PreToolUse", "cwd": "/work", "tool_name": "apply_patch", "tool_input": {"command": command}})
    assert hook_input(raw).paths == ("/work/a", "/work/b", "/c")


@pytest.mark.parametrize("raw", ["{", "[]", "{}", '{"hook_event_name":"PostToolUse"}'])
def test_malformed_inputs_fail_loud(raw: str) -> None:
    with pytest.raises(ValueError):
        hook_input(raw)


@pytest.mark.parametrize("name", ["Bash", "apply_patch"])
def test_known_tools_require_a_command(name: str) -> None:
    with pytest.raises(TypeError, match="command"):
        hook_input(json.dumps({"hook_event_name": "PreToolUse", "tool_name": name, "tool_input": {}}))


def test_remote_patch_cannot_be_mistaken_for_a_local_edit() -> None:
    raw = json.dumps(
        {
            "hook_event_name": "PreToolUse",
            "tool_name": "apply_patch",
            "tool_input": {"command": "patch"},
            "cwd": "/work",
            "tool_target_is_remote": True,
        }
    )
    with pytest.raises(ValueError, match="local"):
        hook_input(raw)


def test_other_tools_keep_their_input_for_the_callers_policy() -> None:
    raw = json.dumps({"hook_event_name": "PreToolUse", "tool_name": "mcp__read", "tool_input": {"path": "/work/file"}})
    assert hook_input(raw) == HookCall(tool="other", command='{"path": "/work/file"}', paths=("/work/file",), name="mcp__read")


def test_denial_is_the_verified_wire_shape() -> None:
    assert json.loads(deny('a "reason"\nline')) == {
        "hookSpecificOutput": {
            "hookEventName": "PreToolUse",
            "permissionDecision": "deny",
            "permissionDecisionReason": 'a "reason"\nline',
        }
    }


@pytest.mark.parametrize("command,timeout", [((), 10), (("",), 10), (("python",), 0), (("python",), -1), (("python",), 601)])
def test_hook_refuses_invalid_command_or_timeout(command: tuple[str, ...], timeout: int) -> None:
    with pytest.raises(ValueError):
        PolicyHook(command=command, timeout=timeout)


def test_failure_continuation_is_unsupported() -> None:
    with pytest.raises(ValueError, match="on_failure"):
        PolicyHook(command=("/hook",), on_failure="continue")  # type: ignore[arg-type]


@pytest.mark.parametrize("resume", [None, "thread-1"])
def test_fresh_and_resumed_launches_install_the_same_policy(tmp_path: Path, resume: str | None) -> None:
    real_home = tmp_path / "real"
    real_home.mkdir()
    harness = CodexHarness(env={"CODEX_HOME": str(real_home)})
    hook = PolicyHook(command=("/python", "/hook with spaces.py", "literal;$value"), timeout=4)
    inputs = LaunchInputs(
        exe="codex",
        cwd=str(tmp_path),
        model="m",
        effort="",
        prompt="brief",
        env={},
        resume=resume,
        access_policy=CodexAccess(policy_hook=hook),
    )
    try:
        spec = harness.launch_spec(inputs)
        assert "--dangerously-bypass-hook-trust" in spec.argv
        assert "--ignore-user-config" in spec.argv
        configs = [spec.argv[n + 1] for n, arg in enumerate(spec.argv) if arg == "-c"]
        config: dict[str, object] = {}
        for value in configs:
            config.update(tomllib.loads(value))
        assert config["hooks"] == {
            "PreToolUse": [
                {
                    "hooks": [
                        {
                            "type": "command",
                            "command": "/python '/hook with spaces.py' 'literal;$value'",
                            "timeout": 4,
                            "onFailure": "block",
                        }
                    ]
                }
            ]
        }
        assert "features.hooks=true" in configs
        assert "features.plugins=false" in configs
        generated = Path(spec.env["CODEX_HOME"])
        assert generated != real_home
        assert (generated / "sessions").is_symlink()
        assert harness.transcript("missing") is None
        assert not (real_home / "config.toml").exists()
    finally:
        harness.cleanup()
    assert not generated.exists()


def test_sealed_launch_cannot_silently_discard_a_policy_hook() -> None:
    inputs = LaunchInputs(
        exe="codex",
        cwd="/work",
        model="m",
        effort="",
        prompt="brief",
        env={},
        sealed=True,
        access_policy=CodexAccess(policy_hook=PolicyHook(command=("/hook",))),
    )
    with pytest.raises(ValueError, match="sealed"):
        CodexHarness(env={}).launch_spec(inputs)


@pytest.mark.parametrize("flags", [["--trust"], ["--disable", "hooks"], ["-c", "hooks.PreToolUse=[]"]])
def test_raw_flags_cannot_override_hook_isolation(flags: list[str]) -> None:
    inputs = LaunchInputs(
        exe="codex",
        cwd="/work",
        model="m",
        effort="",
        prompt="brief",
        env={},
        access=flags,
        access_policy=CodexAccess(policy_hook=PolicyHook(command=("/hook",))),
    )
    with pytest.raises(ValueError, match="raw Codex flags"):
        CodexHarness(env={}).launch_spec(inputs)


def test_sandbox_probe_cannot_claim_to_enforce_a_tool_hook() -> None:
    access = CodexAccess(policy_hook=PolicyHook(command=("/hook",)))
    with pytest.raises(ValueError, match="exec"):
        access.sandbox_argv("codex", ["true"])
