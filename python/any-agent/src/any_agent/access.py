import enum
import json
import shlex
from collections.abc import Mapping, Sequence
from typing import NoReturn

from any_agent import probe
from any_agent._json import Json, record
from any_agent.claude_sandbox import ClaudeSandbox
from any_agent.policy_hook import PolicyHook


class ClaudePermissionMode(enum.StrEnum):
    DEFAULT = "default"
    ACCEPT_EDITS = "acceptEdits"
    PLAN = "plan"
    AUTO = "auto"
    DONT_ASK = "dontAsk"


class CodexSandbox(enum.StrEnum):
    READ_ONLY = "read-only"
    WORKSPACE_WRITE = "workspace-write"
    DANGER_FULL_ACCESS = "danger-full-access"


class CodexApproval(enum.StrEnum):
    NEVER = "never"
    ON_REQUEST = "on-request"
    UNTRUSTED = "untrusted"


class CodexShellInherit(enum.StrEnum):
    ALL = "all"
    CORE = "core"
    NONE = "none"


class CodexReviewer(enum.StrEnum):
    USER = "user"
    AUTO_REVIEW = "auto_review"


@record
class CodexGranular:
    sandbox_approval: bool = True
    rules: bool = True
    skill_approval: bool = True
    request_permissions: bool = True
    mcp_elicitations: bool = True

    def toml(self) -> str:
        asked = (
            ("sandbox_approval", self.sandbox_approval),
            ("rules", self.rules),
            ("skill_approval", self.skill_approval),
            ("request_permissions", self.request_permissions),
            ("mcp_elicitations", self.mcp_elicitations),
        )
        return "{granular={" + ",".join(f"{name}={json.dumps(on)}" for name, on in asked) + "}}"


@record
class ClaudeAccess:
    permission_mode: ClaudePermissionMode = ClaudePermissionMode.AUTO
    settings: str = ""
    policy_hook: PolicyHook | None = None
    sandbox: ClaudeSandbox | None = None

    def __post_init__(self) -> None:
        ClaudePermissionMode(self.permission_mode)
        if self.sandbox is not None and not isinstance(self.sandbox, ClaudeSandbox):
            msg = "claude sandbox must be a ClaudeSandbox"
            raise TypeError(msg)
        if self.settings:
            try:
                parsed = json.loads(self.settings)
            except ValueError as x:
                msg = f"claude settings are not JSON: {x}"
                raise ValueError(msg) from x
            if not isinstance(parsed, dict):
                msg = "claude settings must be a JSON object"
                raise ValueError(msg)

    def settings_json(self, read_roots: tuple[str, ...] = (), fallback: str = "") -> str:
        raw = self.settings or fallback
        if self.policy_hook is None and self.sandbox is None and not read_roots:
            return raw
        value: Json = json.loads(raw or "{}")
        if not isinstance(value, dict):
            msg = "claude settings must be a JSON object"
            raise TypeError(msg)
        if self.policy_hook is not None:
            if "hooks" in value:
                msg = "typed Claude policy_hook cannot combine with raw hooks"
                raise ValueError(msg)
            hook = self.policy_hook
            value["hooks"] = {
                "PreToolUse": [
                    {
                        "matcher": "",
                        "hooks": [
                            {"type": "command", "command": shlex.join(hook.command), "timeout": hook.timeout},
                        ],
                    }
                ]
            }
        if self.sandbox is not None:
            if "sandbox" in value:
                msg = "typed Claude sandbox cannot combine with a raw sandbox block"
                raise ValueError(msg)
            value["sandbox"] = self.sandbox.settings()
        if read_roots:
            permissions = value.get("permissions", {})
            if not isinstance(permissions, dict):
                msg = "claude permissions must be a JSON object"
                raise TypeError(msg)
            roots = permissions.get("additionalDirectories", [])
            if not isinstance(roots, list) or any(not isinstance(root, str) for root in roots):
                msg = "claude additionalDirectories must be a list of paths"
                raise TypeError(msg)
            permissions["additionalDirectories"] = list(dict.fromkeys([*roots, *read_roots]))
            value["permissions"] = permissions
        return json.dumps(value)


@record
class CodexAccess:
    sandbox: CodexSandbox = CodexSandbox.WORKSPACE_WRITE
    approval: CodexApproval | CodexGranular | None = None
    reviewer: CodexReviewer | None = None
    network: bool | None = None
    writable_roots: tuple[str, ...] | None = None
    exclude_slash_tmp: bool | None = None
    exclude_tmpdir: bool | None = None
    tool_output_token_limit: int | None = None
    compaction_token_limit: int | None = None
    include_skill_instructions: bool | None = None
    multi_agent: bool | None = None
    recommended_plugins: bool | None = None
    ignore_user_config: bool = False
    ignore_rules: bool = False
    skip_git_repo_check: bool = False
    shell_inherit: CodexShellInherit | None = None
    shell_ignore_default_excludes: bool | None = None
    shell_exclude: tuple[str, ...] | None = None
    shell_include_only: tuple[str, ...] | None = None
    shell_env: tuple[tuple[str, str], ...] = ()
    policy_hook: PolicyHook | None = None

    def __post_init__(self) -> None:
        CodexSandbox(self.sandbox)
        if self.approval is not None and not isinstance(self.approval, CodexGranular):
            CodexApproval(self.approval)
        if self.reviewer is not None and CodexReviewer(self.reviewer) == CodexReviewer.AUTO_REVIEW:
            if self.sandbox == CodexSandbox.DANGER_FULL_ACCESS:
                msg = "codex auto_review needs a read-only or workspace-write sandbox"
                raise ValueError(msg)
            if self.approval == CodexApproval.NEVER:
                msg = "codex auto_review cannot combine with approval never: nothing would be asked, so nothing reviewed"
                raise ValueError(msg)
        if self.shell_inherit is not None:
            CodexShellInherit(self.shell_inherit)
        tuned = (self.network, self.exclude_slash_tmp, self.exclude_tmpdir)
        if self.sandbox != CodexSandbox.WORKSPACE_WRITE and (any(t is not None for t in tuned) or self.writable_roots is not None):
            msg = "codex network, writable_roots and the temp-folder exclusions apply to the workspace-write sandbox only"
            raise ValueError(msg)
        for name in ("tool_output_token_limit", "compaction_token_limit"):
            limit = getattr(self, name)
            if limit is not None and limit <= 0:
                msg = f"codex {name} must be positive"
                raise ValueError(msg)
        bad = [r for r in self.writable_roots or () if not r.startswith("/")]
        if bad:
            msg = f"codex writable_roots must be absolute: {', '.join(bad)}"
            raise ValueError(msg)

    def flags(self) -> list[str]:
        flags = [
            f
            for f, on in (
                ("--ignore-user-config", self.ignore_user_config or self.policy_hook is not None),
                ("--ignore-rules", self.ignore_rules),
                ("--skip-git-repo-check", self.skip_git_repo_check),
            )
            if on
        ]
        flags += ["--dangerously-bypass-hook-trust"] if self.policy_hook is not None else []
        return flags + (["--approvals-reviewer", str(self.reviewer)] if self.reviewer is not None else [])

    def config(self) -> list[str]:
        chosen = CodexApproval.ON_REQUEST if self.approval is None and self.reviewer == CodexReviewer.AUTO_REVIEW else self.approval
        approval = chosen.toml() if isinstance(chosen, CodexGranular) else json.dumps(chosen)
        head = [] if chosen is None else ["-c", "approval_policy=" + approval]
        pairs: list[tuple[str, object]] = []
        pairs += [("sandbox_workspace_write." + k, v) for k, v in self._write_keys()]
        pairs += [(k, v) for k, v in self._tuning() if v is not None]
        pairs += [("shell_environment_policy." + k, v) for k, v in self._shell_policy() if v is not None]
        pairs += [("shell_environment_policy.set." + k, v) for k, v in self.shell_env]
        return [*head, *(part for k, v in pairs for part in ("-c", f"{k}={json.dumps(v)}"))] + (
            self.policy_hook.config() if self.policy_hook is not None else []
        )

    def _shell_policy(self) -> list[tuple[str, object]]:
        return [
            ("inherit", self.shell_inherit),
            ("ignore_default_excludes", self.shell_ignore_default_excludes),
            ("exclude", None if self.shell_exclude is None else list(self.shell_exclude)),
            ("include_only", None if self.shell_include_only is None else list(self.shell_include_only)),
        ]

    def _tuning(self) -> list[tuple[str, object]]:
        return [
            ("tool_output_token_limit", self.tool_output_token_limit),
            ("model_auto_compact_token_limit", self.compaction_token_limit),
            ("skills.include_instructions", self.include_skill_instructions),
            ("features.multi_agent", self.multi_agent),
            ("features.recommended_plugins", self.recommended_plugins),
        ]

    def _write_keys(self) -> list[tuple[str, object]]:
        keys: list[tuple[str, object]] = [
            ("network_access", self.network),
            ("exclude_slash_tmp", self.exclude_slash_tmp),
            ("exclude_tmpdir_env_var", self.exclude_tmpdir),
        ]
        keys = [(k, v) for k, v in keys if v is not None]
        return keys + ([] if self.writable_roots is None else [("writable_roots", list(self.writable_roots))])

    def sandbox_argv(self, exe: str, command: list[str]) -> list[str]:
        if self.policy_hook is not None:
            msg = "policy hooks apply to codex exec, not codex sandbox probes"
            raise ValueError(msg)
        return [exe, "sandbox", "-c", "sandbox_mode=" + json.dumps(str(self.sandbox)), *self.config(), "--", *command]

    def probe_argv(self, exe: str, roots: Sequence[str], expect_env: Mapping[str, str] | None = None) -> list[str]:
        return self.sandbox_argv(exe, probe.command(roots, expect_env or {}))


@record
class PiAccess:
    trust_project: bool = False


type AccessPolicy = ClaudeAccess | CodexAccess | PiAccess


def refuse(kind: str, access: AccessPolicy) -> NoReturn:
    msg = f"{kind} cannot take a {type(access).__name__} access policy"
    raise ValueError(msg)
