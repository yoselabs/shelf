"""Claude's launch rules, in one place: never --bare, never an API key in the child's environment."""

import dataclasses
import json
import shlex
from collections.abc import Callable

import pytest

from any_agent import ClaudeAccess, PolicyHook
from any_agent.harnesses import claude
from any_agent.harnesses.claude import ClaudeHarness, launch_argv, launch_env
from any_agent.protocol import LaunchInputs

replace_inputs: Callable[..., LaunchInputs] = dataclasses.replace

INPUTS = LaunchInputs(
    exe="/bin/claude",
    cwd="/w",
    model="m",
    effort="high",
    prompt="brief",
    env={},
    session="12345678-1234-5678-1234-567812345678",
    system="r",
    settings="{}",
)


def make(**kw: object) -> LaunchInputs:
    return replace_inputs(INPUTS, **kw)


def test_the_api_key_never_reaches_the_child():
    env = {"ANTHROPIC_API_KEY": "sk-x", "PATH": "/bin", "HOME": "/h"}
    spec = ClaudeHarness(env={}).launch_spec(make(env=env))
    assert spec.env == {"PATH": "/bin", "HOME": "/h"}
    assert env["ANTHROPIC_API_KEY"] == "sk-x"  # the caller's dict is not touched
    assert launch_env({"ANTHROPIC_API_KEY": "k"}) == {}


def test_an_api_key_lane_keeps_its_key_and_needs_one():
    env = {"ANTHROPIC_API_KEY": "sk-x", "PATH": "/bin"}
    assert ClaudeHarness(env={}).launch_spec(make(env=env, auth="api_key")).env == env
    with pytest.raises(ValueError, match="needs ANTHROPIC_API_KEY"):
        launch_env({"PATH": "/bin"}, "api_key")
    with pytest.raises(ValueError, match="one of subscription, api_key"):
        launch_env({}, "both")


def test_a_launch_never_passes_bare():
    kws: list[dict[str, object]] = [{}, {"write": True}, {"resume": "old"}]
    for kw in kws:
        assert "--bare" not in launch_argv(make(**kw))


def test_the_rule_is_enforced_not_just_followed(monkeypatch):
    monkeypatch.setattr(claude, "FORBIDDEN_FLAGS", ("--bare", "-p"))  # a flag the argv does carry
    with pytest.raises(ValueError, match="never launched with -p"):
        launch_argv(make())


def test_an_ambient_bare_marker_never_reaches_a_subscription_child():
    """CLAUDE_CODE_SIMPLE=1 is what --bare sets: claude then reads an API key only and never the login."""
    env = {"CLAUDE_CODE_SIMPLE": "1", "PATH": "/bin"}
    assert launch_env(env) == {"PATH": "/bin"}
    assert ClaudeHarness(env={}).launch_spec(make(env=env)).env == {"PATH": "/bin"}
    sealed = ClaudeHarness(env={})
    try:
        assert "CLAUDE_CODE_SIMPLE" not in sealed.launch_spec(make(env=env, sealed=True)).env
    finally:
        sealed.cleanup()


@pytest.mark.parametrize("name", ["ANTHROPIC_AUTH_TOKEN", "CLAUDE_CODE_USE_BEDROCK", "CLAUDE_CODE_USE_VERTEX", "CLAUDE_CODE_USE_FOUNDRY"])
def test_a_variable_that_moves_the_lane_is_refused_not_ignored(name):
    with pytest.raises(ValueError, match=name):
        launch_env({name: "1", "PATH": "/bin"})
    harness = ClaudeHarness(env={})
    try:
        with pytest.raises(ValueError, match=name):
            harness.launch_spec(make(env={name: "1"}, sealed=True))
    finally:
        harness.cleanup()


@pytest.mark.parametrize("value", ["", "0", "false", "False"])
def test_a_lane_variable_set_off_is_not_refused(value):
    assert launch_env({"CLAUDE_CODE_USE_BEDROCK": value, "PATH": "/bin"})["PATH"] == "/bin"


def test_the_api_key_lane_keeps_every_variable_it_was_given():
    env = {"ANTHROPIC_API_KEY": "k", "CLAUDE_CODE_SIMPLE": "1", "CLAUDE_CODE_USE_BEDROCK": "1"}
    assert launch_env(env, "api_key") == env


@pytest.mark.parametrize("resume", [None, "opaque-ref"])
@pytest.mark.parametrize(("model", "effort"), [("", ""), ("m", ""), ("", "high")])
def test_native_defaults_and_system_placement_on_fresh_and_resume(resume, model, effort):
    h = ClaudeHarness(env={})
    session = "12345678123456781234567812345678"
    spec = h.launch_spec(make(session=session, resume=resume, model=model, effort=effort, system="pin\ntext"))
    assert ("--model" in spec.argv, "--effort" in spec.argv) == (bool(model), bool(effort))
    flag = "--resume" if resume else "--session-id"
    ref = resume or "12345678-1234-5678-1234-567812345678"
    assert spec.argv[spec.argv.index(flag) + 1] == ref
    assert h.evidence.ref == ref
    assert spec.argv[spec.argv.index("--append-system-prompt") + 1] == "pin\ntext"
    assert spec.stdin == "brief"


@pytest.mark.parametrize("resume", [None, "opaque-ref"])
def test_typed_hook_and_read_roots_serialize_without_caller_settings(resume):
    command = ("/python path/python", "/policy script.py", "--read-only")
    access = ClaudeAccess(policy_hook=PolicyHook(command=command, timeout=17))
    spec = ClaudeHarness(env={}).launch_spec(make(access_policy=access, read_roots=("/brief dir",), resume=resume))
    settings = json.loads(spec.argv[spec.argv.index("--settings") + 1])
    assert settings == {
        "hooks": {"PreToolUse": [{"matcher": "", "hooks": [{"type": "command", "command": shlex.join(command), "timeout": 17}]}]},
        "permissions": {"additionalDirectories": ["/brief dir"]},
    }


def test_typed_hook_refuses_conflicting_raw_hooks():
    with pytest.raises(ValueError, match="hooks"):
        ClaudeHarness(env={}).launch_spec(
            make(access_policy=ClaudeAccess(policy_hook=PolicyHook(command=("guard",))), settings='{"hooks": {}}')
        )


def test_fresh_session_requires_uuid_but_resume_is_opaque():
    with pytest.raises(ValueError, match="UUID"):
        ClaudeHarness(env={}).launch_spec(make(session="invalid"))
    spec = ClaudeHarness(env={}).launch_spec(make(session="invalid", resume="opaque-ref"))
    assert spec.argv[spec.argv.index("--resume") + 1] == "opaque-ref"


def test_read_roots_preserve_settings_and_existing_permissions():
    spec = ClaudeHarness(env={}).launch_spec(
        make(
            read_roots=("/old", "/new"),
            settings='{"other": true, "permissions": {"deny": ["Read(x)"], "additionalDirectories": ["/old"]}}',
        )
    )
    assert json.loads(spec.argv[spec.argv.index("--settings") + 1]) == {
        "other": True,
        "permissions": {"deny": ["Read(x)"], "additionalDirectories": ["/old", "/new"]},
    }


@pytest.mark.parametrize("settings", ["[]", '{"permissions": []}', '{"permissions": {"additionalDirectories": false}}'])
def test_invalid_typed_read_root_settings_fail_loud(settings):
    with pytest.raises(TypeError):
        ClaudeHarness(env={}).launch_spec(make(read_roots=("/brief",), settings=settings))
