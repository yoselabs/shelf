import dataclasses
import json
from collections.abc import Callable

import pytest

from any_agent import ClaudeAccess, ClaudePermissionMode, ClaudeSandbox, CodexAccess, CodexApproval, CodexSandbox
from any_agent.harnesses.claude import ClaudeHarness, launch_argv
from any_agent.harnesses.codex import CodexHarness
from any_agent.protocol import LaunchInputs

replace_inputs: Callable[..., LaunchInputs] = dataclasses.replace
sandbox: Callable[..., ClaudeSandbox] = ClaudeSandbox

INPUTS = LaunchInputs(
    exe="/bin/x",
    cwd="/w",
    model="m",
    effort="high",
    prompt="brief",
    env={},
    session="12345678-1234-5678-1234-567812345678",
    system="r",
    settings='{"a": 1}',
)


def make(**kw: object) -> LaunchInputs:
    return replace_inputs(INPUTS, **kw)


def after(argv: list[str], flag: str) -> str:
    return argv[argv.index(flag) + 1]


def test_claude_without_a_policy_keeps_auto_and_the_callers_settings():
    argv = launch_argv(make())
    assert after(argv, "--permission-mode") == "auto"
    assert after(argv, "--settings") == '{"a": 1}'
    assert launch_argv(make(access_policy=ClaudeAccess())) == argv


def test_claude_takes_the_chosen_mode_and_settings():
    policy = ClaudeAccess(permission_mode=ClaudePermissionMode.ACCEPT_EDITS, settings='{"b": 2}')
    argv = ClaudeHarness(env={}).launch_spec(make(access_policy=policy)).argv
    assert after(argv, "--permission-mode") == "acceptEdits"
    assert after(argv, "--settings") == '{"b": 2}'


def test_claude_refuses_what_is_not_in_the_vocabulary():
    with pytest.raises(ValueError, match="not a valid ClaudePermissionMode"):
        ClaudeAccess(permission_mode="bypassPermissions")  # type: ignore[arg-type]
    with pytest.raises(ValueError, match="not JSON"):
        ClaudeAccess(settings="{")
    with pytest.raises(ValueError, match="JSON object"):
        ClaudeAccess(settings="[]")


@pytest.mark.parametrize(
    ("field", "value", "message"),
    [
        ("allowed_domains", "github.com", "tuple"),
        ("allowed_domains", ("",), "allowed_domains"),
        ("allowed_domains", ("https://github.com",), "allowed_domains"),
        ("allowed_domains", ("github.com/x",), "allowed_domains"),
        ("allowed_domains", ("git hub.com",), "allowed_domains"),
        ("allowed_domains", ("*",), "allowed_domains"),
        ("allowed_domains", ("example.*",), "allowed_domains"),
        ("allowed_domains", ("api.*.example.com",), "allowed_domains"),
        ("allow_write", "/srv", "tuple"),
        ("allow_write", ("",), "allow_write"),
        ("allow_write", ("build",), "allow_write"),
        ("allow_write", ("./build",), "allow_write"),
        ("allow_write", ("/",), "allow_write"),
        ("allow_write", ("~",), "allow_write"),
        ("allow_write", ("~/",), "allow_write"),
        ("excluded_commands", "docker *", "tuple"),
        ("excluded_commands", ("",), "excluded_commands"),
        ("excluded_commands", (" ",), "excluded_commands"),
        ("excluded_commands", ("*",), "excluded_commands"),
        ("fail_if_unavailable", 0, "fail_if_unavailable"),
        ("allow_unsandboxed", "no", "allow_unsandboxed"),
    ],
)
def test_claude_sandbox_refuses_what_would_widen_or_be_ignored(field: str, value: object, message: str) -> None:
    with pytest.raises((TypeError, ValueError), match=message):
        sandbox(**{field: value})


@pytest.mark.parametrize(
    ("field", "value"),
    [
        ("allowed_domains", ("github.com", "*.github.com", "localhost:8080", "[::1]:443", "10.0.0.1")),
        ("allow_write", ("/srv/build", "~/.cache/tool", "//srv/out")),
        ("excluded_commands", ("docker compose *", "docker")),
    ],
)
def test_claude_sandbox_accepts_the_documented_shapes(field: str, value: tuple[str, ...]) -> None:
    assert getattr(sandbox(**{field: value}), field) == value


def test_claude_refuses_a_sandbox_that_is_not_the_typed_record() -> None:
    with pytest.raises(TypeError, match="ClaudeSandbox"):
        ClaudeAccess(**json.loads('{"sandbox": {"enabled": true}}'))


def test_a_harness_refuses_another_harnesss_policy():
    with pytest.raises(ValueError, match="claude cannot take a CodexAccess"):
        launch_argv(make(access_policy=CodexAccess()))
    with pytest.raises(ValueError, match="codex cannot take a ClaudeAccess"):
        CodexHarness(env={}).launch_spec(make(access_policy=ClaudeAccess()))


def test_codex_without_a_policy_or_system_keeps_raw_access():
    spec = CodexHarness(env={}).launch_spec(make(system="", sandbox="workspace-write", access=["-c", "x=1"]))
    head = ["/bin/x", "exec", "-m", "m", "-c", 'model_reasoning_effort="high"']
    assert spec.argv == [*head, "-s", "workspace-write", "-c", "x=1", "--json", "-"]


def test_codex_policy_translates_sandbox_approval_network_and_roots():
    policy = CodexAccess(sandbox=CodexSandbox.WORKSPACE_WRITE, approval=CodexApproval.NEVER, network=False, writable_roots=("/t",))
    argv = CodexHarness(env={}).launch_spec(make(access_policy=policy)).argv
    assert after(argv, "-s") == "workspace-write"
    assert 'approval_policy="never"' in argv
    assert "sandbox_workspace_write.network_access=false" in argv
    assert 'sandbox_workspace_write.writable_roots=["/t"]' in argv
    resumed = CodexHarness(env={}).launch_spec(make(access_policy=policy, resume="r1")).argv
    assert 'sandbox_mode="workspace-write"' in resumed
    assert "-s" not in resumed


def test_codex_refuses_choices_its_sandbox_cannot_honour():
    with pytest.raises(ValueError, match="workspace-write sandbox only"):
        CodexAccess(sandbox=CodexSandbox.READ_ONLY, network=True)
    with pytest.raises(ValueError, match="must be absolute"):
        CodexAccess(writable_roots=("rel",))
    with pytest.raises(ValueError, match="not a valid CodexSandbox"):
        CodexAccess(sandbox="yolo")  # type: ignore[arg-type]


def test_codex_policy_covers_the_factorys_restrictive_access_and_its_sandbox_probe():
    policy = CodexAccess(
        approval=CodexApproval.NEVER,
        network=False,
        writable_roots=("/t", "/c"),
        exclude_slash_tmp=True,
        exclude_tmpdir=True,
        tool_output_token_limit=3000,
        ignore_user_config=True,
        ignore_rules=True,
        shell_env=(("TMPDIR", "/t"),),
    )
    argv = CodexHarness(env={}).launch_spec(make(access_policy=policy)).argv
    assert {"--ignore-user-config", "--ignore-rules"} <= set(argv)
    for key in (
        "sandbox_workspace_write.exclude_slash_tmp=true",
        "sandbox_workspace_write.exclude_tmpdir_env_var=true",
        "tool_output_token_limit=3000",
        'shell_environment_policy.set.TMPDIR="/t"',
    ):
        assert key in argv
    probe = policy.sandbox_argv("/bin/codex", ["/bin/sh", "-c", "true"])
    assert probe[:4] == ["/bin/codex", "sandbox", "-c", 'sandbox_mode="workspace-write"']
    assert probe[-4:] == ["--", "/bin/sh", "-c", "true"]
    assert not {"--ignore-user-config", "--ignore-rules"} & set(probe)


def test_codex_refuses_a_temp_exclusion_outside_workspace_write_and_a_bad_limit():
    with pytest.raises(ValueError, match="workspace-write sandbox only"):
        CodexAccess(sandbox=CodexSandbox.READ_ONLY, exclude_slash_tmp=True)
    with pytest.raises(ValueError, match="must be positive"):
        CodexAccess(tool_output_token_limit=0)
