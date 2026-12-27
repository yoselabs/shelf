import json
import os
import shutil
from pathlib import Path

import pytest
import stream_proc

from any_agent import (
    CodexAccess,
    CodexApproval,
    CodexGranular,
    CodexHarness,
    CodexReviewer,
    CodexSandbox,
    CodexShellInherit,
    LaunchInputs,
    probe,
)
from any_agent.probe import ProbeExit


def pairs(access: CodexAccess) -> set[str]:
    cfg = access.config()
    return {cfg[i + 1] for i in range(0, len(cfg), 2) if cfg[i] == "-c"}


def test_nothing_chosen_emits_nothing() -> None:
    assert CodexAccess().config() == []


@pytest.mark.parametrize("resume", [None, "opaque-ref"])
@pytest.mark.parametrize(("model", "effort"), [("", ""), ("m", ""), ("", "high")])
def test_system_and_typed_access_on_fresh_and_resume(resume, model, effort):
    access = CodexAccess(
        approval=CodexApproval.NEVER,
        network=False,
        ignore_user_config=True,
        ignore_rules=True,
        compaction_token_limit=250_000,
        skip_git_repo_check=True,
    )
    spec = CodexHarness(env={}).launch_spec(
        LaunchInputs(
            exe="codex",
            cwd="/w",
            model=model,
            effort=effort,
            prompt="brief",
            system='pin\n"quoted"',
            env={},
            access_policy=access,
            resume=resume,
        )
    )
    assert ("-m" in spec.argv) == bool(model)
    assert any(v.startswith("model_reasoning_effort=") for v in spec.argv) == bool(effort)
    assert 'developer_instructions="pin\\n\\"quoted\\""' in spec.argv
    assert "--skip-git-repo-check" in spec.argv
    assert "--ignore-user-config" in spec.argv
    assert "--ignore-rules" in spec.argv
    assert {'approval_policy="never"', "sandbox_workspace_write.network_access=false", "model_auto_compact_token_limit=250000"} <= set(
        spec.argv
    )
    assert spec.stdin == "brief"
    if resume:
        assert spec.argv[-2:] == [resume, "-"]


GRANULAR_ALL = (
    "approval_policy={granular={sandbox_approval=true,rules=true,skill_approval=true,request_permissions=true,mcp_elicitations=true}}"
)
GRANULAR_SOME = (
    "approval_policy={granular={sandbox_approval=true,rules=false,skill_approval=false,request_permissions=true,mcp_elicitations=false}}"
)


@pytest.mark.parametrize(
    ("approval", "argv"),
    [
        (None, []),
        (CodexApproval.NEVER, ["-c", 'approval_policy="never"']),
        (CodexApproval.ON_REQUEST, ["-c", 'approval_policy="on-request"']),
        (CodexApproval.UNTRUSTED, ["-c", 'approval_policy="untrusted"']),
        (CodexGranular(), ["-c", GRANULAR_ALL]),
        (CodexGranular(rules=False, skill_approval=False, mcp_elicitations=False), ["-c", GRANULAR_SOME]),
    ],
)
def test_an_approval_is_one_config_value_codex_parses(approval: CodexApproval | CodexGranular | None, argv: list[str]) -> None:
    assert CodexAccess(approval=approval).config() == argv


@pytest.mark.parametrize("approval", ["on-failure", "sometimes", {"rules": True}])
def test_an_approval_codex_no_longer_tells_apart_is_refused(approval: object) -> None:
    assert not hasattr(CodexApproval, "ON_FAILURE")
    with pytest.raises(ValueError, match="not a valid CodexApproval"):
        CodexAccess(**json.loads(json.dumps({"approval": approval})))


def launched(access: CodexAccess, resume: str | None = None) -> list[str]:
    inputs = LaunchInputs(exe="codex", cwd="/w", model="", effort="", prompt="p", env={}, access_policy=access, resume=resume)
    return CodexHarness(env={}).launch_spec(inputs).argv


REVIEWED = ["--approvals-reviewer", "auto_review", "-c", 'approval_policy="on-request"']


@pytest.mark.parametrize(
    ("access", "resume", "argv"),
    [
        (CodexAccess(reviewer=CodexReviewer.AUTO_REVIEW), None, ["codex", "exec", "-s", "workspace-write", *REVIEWED, "--json", "-"]),
        (
            CodexAccess(reviewer=CodexReviewer.AUTO_REVIEW),
            "th-1",
            ["codex", "exec", "resume", "-c", 'sandbox_mode="workspace-write"', *REVIEWED, "--json", "th-1", "-"],
        ),
        (
            CodexAccess(sandbox=CodexSandbox.READ_ONLY, reviewer=CodexReviewer.AUTO_REVIEW, approval=CodexApproval.UNTRUSTED),
            None,
            ["codex", "exec", "-s", "read-only", "--approvals-reviewer", "auto_review", "-c", 'approval_policy="untrusted"', "--json", "-"],
        ),
        (
            CodexAccess(sandbox=CodexSandbox.DANGER_FULL_ACCESS, reviewer=CodexReviewer.USER),
            None,
            ["codex", "exec", "-s", "danger-full-access", "--approvals-reviewer", "user", "--json", "-"],
        ),
        (CodexAccess(), None, ["codex", "exec", "-s", "workspace-write", "--json", "-"]),
    ],
)
def test_a_reviewer_is_named_by_its_own_flag_on_fresh_and_resumed_runs(access: CodexAccess, resume: str | None, argv: list[str]) -> None:
    assert launched(access, resume) == argv
    assert "--approve-for-me" not in argv


@pytest.mark.parametrize(
    ("sandbox", "approval", "why"),
    [
        (CodexSandbox.DANGER_FULL_ACCESS, None, "read-only or workspace-write sandbox"),
        (CodexSandbox.WORKSPACE_WRITE, CodexApproval.NEVER, "approval never"),
    ],
)
def test_automatic_review_is_refused_where_nothing_would_be_reviewed(
    sandbox: CodexSandbox, approval: CodexApproval | None, why: str
) -> None:
    with pytest.raises(ValueError, match=why):
        CodexAccess(reviewer=CodexReviewer.AUTO_REVIEW, sandbox=sandbox, approval=approval)
    with pytest.raises(ValueError, match="not a valid CodexReviewer"):
        CodexAccess(**json.loads('{"reviewer": "guardian"}'))


@pytest.mark.parametrize(
    ("access", "argv"),
    [
        (CodexAccess(shell_inherit=CodexShellInherit.CORE), ["-c", 'shell_environment_policy.inherit="core"']),
        (CodexAccess(shell_inherit=CodexShellInherit.NONE), ["-c", 'shell_environment_policy.inherit="none"']),
        (CodexAccess(shell_inherit=CodexShellInherit.ALL), ["-c", 'shell_environment_policy.inherit="all"']),
        (CodexAccess(shell_ignore_default_excludes=False), ["-c", "shell_environment_policy.ignore_default_excludes=false"]),
        (CodexAccess(shell_ignore_default_excludes=True), ["-c", "shell_environment_policy.ignore_default_excludes=true"]),
        (CodexAccess(shell_exclude=("AWS_*", "*SECRET*")), ["-c", 'shell_environment_policy.exclude=["AWS_*", "*SECRET*"]']),
        (CodexAccess(shell_include_only=("PATH", "HOME")), ["-c", 'shell_environment_policy.include_only=["PATH", "HOME"]']),
        (CodexAccess(shell_include_only=()), ["-c", "shell_environment_policy.include_only=[]"]),
        (
            CodexAccess(shell_inherit=CodexShellInherit.CORE, shell_include_only=("PATH",), shell_env=(("TMPDIR", "/t"),)),
            [
                *("-c", 'shell_environment_policy.inherit="core"'),
                *("-c", 'shell_environment_policy.include_only=["PATH"]'),
                *("-c", 'shell_environment_policy.set.TMPDIR="/t"'),
            ],
        ),
        (CodexAccess(shell_env=(("TMPDIR", "/t"),)), ["-c", 'shell_environment_policy.set.TMPDIR="/t"']),
    ],
)
def test_the_shell_environment_the_model_sees_is_chosen_key_by_key(access: CodexAccess, argv: list[str]) -> None:
    assert access.config() == argv


def test_a_shell_inheritance_codex_does_not_know_is_refused() -> None:
    with pytest.raises(ValueError, match="not a valid CodexShellInherit"):
        CodexAccess(**json.loads('{"shell_inherit": "some"}'))


def test_each_typed_field_is_its_own_key() -> None:
    got = pairs(
        CodexAccess(
            compaction_token_limit=90000, include_skill_instructions=False, multi_agent=False, recommended_plugins=False, writable_roots=()
        )
    )
    assert got == {
        "model_auto_compact_token_limit=90000",
        "skills.include_instructions=false",
        "features.multi_agent=false",
        "features.recommended_plugins=false",
        "sandbox_workspace_write.writable_roots=[]",
    }


def test_an_explicit_empty_root_list_is_not_the_same_as_none() -> None:
    assert "sandbox_workspace_write.writable_roots=[]" in pairs(CodexAccess(writable_roots=()))
    assert not any("writable_roots" in p for p in pairs(CodexAccess(writable_roots=None)))
    with pytest.raises(ValueError, match="workspace-write sandbox only"):
        CodexAccess(sandbox=CodexSandbox.READ_ONLY, writable_roots=())


def test_a_compaction_limit_must_be_positive() -> None:
    with pytest.raises(ValueError, match="compaction_token_limit must be positive"):
        CodexAccess(compaction_token_limit=0)


def test_the_probe_runs_the_script_under_the_same_policy() -> None:
    access = CodexAccess(writable_roots=("/r",), tool_output_token_limit=3000)
    argv = access.probe_argv("codex", ["/r"], {"TMPDIR": "/r"})
    cut = argv.index("--")
    assert argv[:2] == ["codex", "sandbox"]
    assert 'sandbox_workspace_write.writable_roots=["/r"]' in argv[:cut]
    assert argv[cut + 2 :] == ["-c", probe.SCRIPT, "sh", "1", "TMPDIR", "/r", "/r"]
    with pytest.raises(ValueError, match="identifiers"):
        access.probe_argv("codex", ["/r"], {"A B": "x"})


def run_script(env: dict[str, str], roots: list[str], expect: dict[str, str]) -> int:
    argv = probe.command(roots, expect)
    argv[0] = shutil.which("sh") or "sh"
    return stream_proc.capture(argv, env=env, timeout=20).exit


def test_the_script_names_what_it_found(tmp_path: Path) -> None:
    tools = os.pathsep.join(str(Path(shutil.which(tool) or tool).parent) for tool in ("mktemp", "rmdir"))
    env = {"PATH": tools, "TMPDIR": str(tmp_path), "UV_OFFLINE": "1"}
    ok = run_script(env, [str(tmp_path)], {"TMPDIR": str(tmp_path), "UV_OFFLINE": "1"})
    assert ok in (ProbeExit.OK, ProbeExit.TMP_WRITABLE)
    assert run_script(env, [str(tmp_path)], {"UV_OFFLINE": "0"}) == ProbeExit.ENV_MISSING
    assert run_script(env, [str(tmp_path / "missing")], {}) == ProbeExit.ROOT_NOT_WRITABLE
    assert "does not enforce" in probe.verdict(ProbeExit.TMP_WRITABLE)
    assert "instead of a verdict" in probe.verdict(77)
