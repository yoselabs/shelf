import dataclasses
import json
import shlex
from collections.abc import Callable

import pytest

from any_agent import ClaudeAccess, ClaudeSandbox, PolicyHook
from any_agent.harnesses import claude
from any_agent.harnesses.claude import ClaudeHarness, launch_argv, launch_env
from any_agent.protocol import LaunchInputs

replace_inputs: Callable[..., LaunchInputs] = dataclasses.replace
replace_access: Callable[..., ClaudeAccess] = dataclasses.replace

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
    assert env["ANTHROPIC_API_KEY"] == "sk-x"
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


@pytest.mark.parametrize(
    ("budget", "build"),
    [
        pytest.param(None, launch_argv, id="rest-175-0"),
        pytest.param(None, claude.sealed_argv, id="rest-175-1"),
        pytest.param(0.0, launch_argv, id="rest-175-2"),
        pytest.param(0.0, claude.sealed_argv, id="rest-175-3"),
    ],
)
def test_native_budget_is_optional_on_each_launch(build, budget):
    argv = build(make(budget_usd=budget))
    assert ("--max-budget-usd" in argv) == (budget is not None)
    if budget is not None:
        assert argv[argv.index("--max-budget-usd") + 1] == str(budget)


def test_the_rule_is_enforced_not_just_followed(monkeypatch):
    monkeypatch.setattr(claude, "FORBIDDEN_FLAGS", ("--bare", "-p"))
    with pytest.raises(ValueError, match="never launched with -p"):
        launch_argv(make())


def test_an_ambient_bare_marker_never_reaches_a_subscription_child():
    env = {"CLAUDE_CODE_SIMPLE": "1", "PATH": "/bin"}
    assert launch_env(env) == {"PATH": "/bin"}
    assert ClaudeHarness(env={}).launch_spec(make(env=env)).env == {"PATH": "/bin"}
    sealed = ClaudeHarness(env={})
    try:
        assert "CLAUDE_CODE_SIMPLE" not in sealed.launch_spec(make(env=env, sealed=True)).env
    finally:
        sealed.cleanup()


@pytest.mark.parametrize("auth", ["subscription", "api_key"])
@pytest.mark.parametrize("name", claude.LANE_ENV)
def test_a_variable_that_moves_the_lane_is_refused_not_ignored(name, auth):
    env = {name: "sk-test-FAKE123", "ANTHROPIC_API_KEY": "sk-test-FAKE123"}
    with pytest.raises(ValueError, match=name):
        launch_env(env, auth)
    harness = ClaudeHarness(env={})
    try:
        with pytest.raises(ValueError, match=name):
            harness.launch_spec(make(env=env, auth=auth, sealed=True))
    finally:
        harness.cleanup()


@pytest.mark.parametrize("value", ["", "0", "false", "False"])
def test_a_lane_variable_set_off_is_not_refused(value):
    assert launch_env({"CLAUDE_CODE_USE_BEDROCK": value, "PATH": "/bin"})["PATH"] == "/bin"


@pytest.mark.parametrize("sealed", [False, True])
def test_named_key_is_mapped_once_without_leaking(sealed, caplog):
    secret = "sk-test-FAKE123"
    inputs = make(
        env={"WORKER_KEY": secret, "PATH": "/bin", "CLAUDE_CODE_SIMPLE": "1"},
        auth="api_key",
        api_key_env="WORKER_KEY",
        sealed=sealed,
        budget_usd=1.25,
    )
    harness = ClaudeHarness(env={})
    try:
        spec = harness.launch_spec(inputs)
        assert set(spec.env) == {"PATH", "ANTHROPIC_API_KEY"}
        assert spec.env["ANTHROPIC_API_KEY"] == secret
        assert inputs.env["WORKER_KEY"] == secret
        assert spec.argv[spec.argv.index("--max-budget-usd") + 1] == "1.25"
        assert secret not in repr(spec) + repr(inputs) + repr(harness.summary(0, "", "", None, False)) + caplog.text
    finally:
        harness.cleanup()


@pytest.mark.parametrize(
    ("name", "env", "message"),
    [
        ("", {}, "api_key_env"),
        ("WORKER_KEY", {}, "WORKER_KEY"),
        ("WORKER_KEY", {"WORKER_KEY": ""}, "WORKER_KEY"),
        ("ANTHROPIC_API_KEY", {"ANTHROPIC_API_KEY": ""}, "ANTHROPIC_API_KEY"),
        ("WORKER_KEY", {"WORKER_KEY": "sk-test-FAKE123", "ANTHROPIC_API_KEY": "other"}, "ANTHROPIC_API_KEY"),
    ],
)
def test_key_reference_must_identify_one_nonempty_key(name, env, message, caplog):
    with pytest.raises(ValueError, match=message) as error:
        launch_env(env, "api_key", name)
    assert "sk-test-FAKE123" not in str(error.value) + caplog.text


@pytest.mark.parametrize("auth", ["subscription", "api_key"])
@pytest.mark.parametrize("value", ["0", "false", "sk-test-FAKE123"])
def test_nonempty_tokens_are_never_treated_as_disabled_switches(auth, value, caplog):
    with pytest.raises(ValueError, match="ANTHROPIC_AUTH_TOKEN") as error:
        launch_env({"ANTHROPIC_AUTH_TOKEN": value, "ANTHROPIC_API_KEY": "sk-test-FAKE123"}, auth)
    assert "sk-test-FAKE123" not in str(error.value) + caplog.text


@pytest.mark.parametrize(
    ("resume", "model", "effort"),
    [
        pytest.param(None, "", "", id="rest-174-0"),
        pytest.param(None, "m", "", id="rest-174-1"),
        pytest.param(None, "", "high", id="rest-174-2"),
        pytest.param("opaque-ref", "", "", id="rest-174-3"),
    ],
)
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


CLOSED: dict[str, object] = {
    "enabled": True,
    "failIfUnavailable": True,
    "allowUnsandboxedCommands": False,
    "network": {"allowedDomains": [], "strictAllowlist": True},
}
HOOK = PolicyHook(command=("/guard",))


@pytest.mark.parametrize(
    ("sandbox", "expected"),
    [
        (ClaudeSandbox(), CLOSED),
        (
            ClaudeSandbox(allowed_domains=("github.com", "*.npmjs.org", "api.example.com:443")),
            CLOSED | {"network": {"allowedDomains": ["github.com", "*.npmjs.org", "api.example.com:443"], "strictAllowlist": True}},
        ),
        (
            ClaudeSandbox(allow_write=("/srv/build", "~/.cache/tool")),
            CLOSED | {"filesystem": {"allowWrite": ["/srv/build", "~/.cache/tool"]}},
        ),
        (ClaudeSandbox(excluded_commands=("docker compose *",)), CLOSED | {"excludedCommands": ["docker compose *"]}),
        (ClaudeSandbox(allow_unsandboxed=True), CLOSED | {"allowUnsandboxedCommands": True}),
        (ClaudeSandbox(fail_if_unavailable=False), CLOSED | {"failIfUnavailable": False}),
    ],
)
def test_typed_sandbox_serializes_closed_unless_asked(sandbox: ClaudeSandbox, expected: dict[str, object]) -> None:
    spec = ClaudeHarness(env={}).launch_spec(make(access_policy=ClaudeAccess(sandbox=sandbox), settings=""))
    assert json.loads(spec.argv[spec.argv.index("--settings") + 1]) == {"sandbox": expected}


@pytest.mark.parametrize("resume", [None, "opaque-ref"])
@pytest.mark.parametrize(
    ("access", "inputs", "rest"),
    [
        ({}, {"settings": ""}, {}),
        ({}, {"settings": '{"model": "m"}'}, {"model": "m"}),
        ({"settings": '{"own": 1}'}, {"settings": '{"model": "m"}'}, {"own": 1}),
        ({}, {"settings": "", "read_roots": ("/brief",)}, {"permissions": {"additionalDirectories": ["/brief"]}}),
        (
            {"policy_hook": HOOK, "settings": '{"own": 1}'},
            {"read_roots": ("/brief",)},
            {
                "own": 1,
                "permissions": {"additionalDirectories": ["/brief"]},
                "hooks": {"PreToolUse": [{"matcher": "", "hooks": [{"type": "command", "command": "/guard", "timeout": 10}]}]},
            },
        ),
    ],
)
def test_typed_sandbox_reaches_argv_beside_every_other_settings_source(
    access: dict[str, object], inputs: dict[str, object], rest: dict[str, object], resume: str | None
) -> None:
    policy = replace_access(ClaudeAccess(sandbox=ClaudeSandbox()), **access)
    spec = ClaudeHarness(env={}).launch_spec(make(access_policy=policy, resume=resume, **inputs))
    assert json.loads(spec.argv[spec.argv.index("--settings") + 1]) == rest | {"sandbox": CLOSED}


@pytest.mark.parametrize(
    ("access", "inputs"),
    [
        ({"settings": '{"sandbox": {"enabled": false}}'}, {}),
        ({}, {"settings": '{"sandbox": {}}'}),
        ({"policy_hook": HOOK}, {"settings": '{"sandbox": {"allowUnsandboxedCommands": true}}', "read_roots": ("/brief",)}),
    ],
)
def test_typed_sandbox_refuses_a_raw_sandbox_block(access: dict[str, object], inputs: dict[str, object]) -> None:
    with pytest.raises(ValueError, match="sandbox"):
        ClaudeHarness(env={}).launch_spec(make(access_policy=replace_access(ClaudeAccess(sandbox=ClaudeSandbox()), **access), **inputs))


def test_a_raw_sandbox_block_passes_untouched_without_the_typed_option() -> None:
    raw = '{"sandbox": {"enabled": true}}'
    spec = ClaudeHarness(env={}).launch_spec(make(settings=raw))
    assert spec.argv[spec.argv.index("--settings") + 1] == raw
