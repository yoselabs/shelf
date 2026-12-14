"""Typed access policy: what a worker may do, chosen by the caller as a closed vocabulary instead of raw vendor flags.

A harness translates its own policy and refuses another kind's. With `LaunchInputs.access_policy is None`,
Claude keeps `auto` mode and the caller's `settings`; Codex keeps the caller's `sandbox` and `access` flags.
OpenCode takes its `Sandbox` at construction (see `opencode_sandbox`). Pi requires explicit `PiAccess`.
"""

import enum
import json
import shlex
from collections.abc import Mapping, Sequence
from typing import NoReturn

from any_agent import probe
from any_agent._json import Json, record
from any_agent.policy_hook import PolicyHook


class ClaudePermissionMode(enum.StrEnum):
    """`claude --permission-mode`."""

    DEFAULT = "default"
    ACCEPT_EDITS = "acceptEdits"
    PLAN = "plan"
    AUTO = "auto"
    DONT_ASK = "dontAsk"


class CodexSandbox(enum.StrEnum):
    """`codex exec --sandbox`."""

    READ_ONLY = "read-only"
    WORKSPACE_WRITE = "workspace-write"
    DANGER_FULL_ACCESS = "danger-full-access"


class CodexApproval(enum.StrEnum):
    """codex `approval_policy`."""

    NEVER = "never"
    ON_REQUEST = "on-request"
    ON_FAILURE = "on-failure"
    UNTRUSTED = "untrusted"


@record
class ClaudeAccess:
    permission_mode: ClaudePermissionMode = ClaudePermissionMode.AUTO
    settings: str = ""  # `--settings` JSON; empty = LaunchInputs.settings
    policy_hook: PolicyHook | None = None  # command uses Claude's native hook input and refusal protocol

    def __post_init__(self) -> None:
        ClaudePermissionMode(self.permission_mode)  # a plain string must be one of the closed vocabulary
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
        """Native settings with the command hook and extra readable folders; conflicting raw hooks are refused."""
        raw = self.settings or fallback
        if self.policy_hook is None and not read_roots:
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
    approval: CodexApproval | None = None  # None = codex's own default
    network: bool | None = None  # workspace-write network access; None = codex's own default
    writable_roots: tuple[str, ...] | None = None  # workspace-write extra writable folders, absolute; () = explicitly none (overrides the
    # person's config), None = codex's own default
    exclude_slash_tmp: bool | None = None  # workspace-write: /tmp is not writable by default; None = codex's own default
    exclude_tmpdir: bool | None = None  # workspace-write: $TMPDIR is not writable by default; None = codex's own default
    tool_output_token_limit: int | None = None
    compaction_token_limit: int | None = None  # `model_auto_compact_token_limit`: the context size that triggers codex's own compaction
    include_skill_instructions: bool | None = None  # `skills.include_instructions`: False keeps the skill catalogue out of the prompt
    multi_agent: bool | None = None  # `features.multi_agent`: False stops codex starting sub-agents
    recommended_plugins: bool | None = None  # `features.recommended_plugins`: False stops its plugin suggestions
    ignore_user_config: bool = False  # `exec` only: the person's config.toml is not read
    ignore_rules: bool = False  # `exec` only: the person's exec rules are not read
    skip_git_repo_check: bool = False  # accept cwd outside a trusted Git repository
    shell_env: tuple[tuple[str, str], ...] = ()  # variables only the agent's shell commands get (shell_environment_policy.set)
    policy_hook: PolicyHook | None = None

    def __post_init__(self) -> None:
        CodexSandbox(self.sandbox)  # a plain string must be one of the closed vocabulary
        if self.approval is not None:
            CodexApproval(self.approval)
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
        """The `codex exec` options of this policy (`codex sandbox` takes none of them)."""
        flags = [
            f
            for f, on in (
                ("--ignore-user-config", self.ignore_user_config or self.policy_hook is not None),
                ("--ignore-rules", self.ignore_rules),
                ("--skip-git-repo-check", self.skip_git_repo_check),
            )
            if on
        ]
        return flags + (["--dangerously-bypass-hook-trust"] if self.policy_hook is not None else [])

    def config(self) -> list[str]:
        """The `-c key=value` flags the choices beyond the sandbox mode itself need; `exec` and `sandbox` both take them."""
        pairs: list[tuple[str, object]] = []
        if self.approval is not None:
            pairs.append(("approval_policy", str(self.approval)))
        pairs += [("sandbox_workspace_write." + k, v) for k, v in self._write_keys()]
        pairs += [(k, v) for k, v in self._tuning() if v is not None]
        pairs += [("shell_environment_policy.set." + k, v) for k, v in self.shell_env]
        return [part for k, v in pairs for part in ("-c", f"{k}={json.dumps(v)}")] + (
            self.policy_hook.config() if self.policy_hook is not None else []
        )

    def _tuning(self) -> list[tuple[str, object]]:
        # keys: https://developers.openai.com/codex/config-reference; `codex features list` names the features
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
        """`codex sandbox` running `command` under this policy: the mode as a config key, then `config()`. The person's Codex config is
        read beneath these keys, as `codex sandbox` has no `--ignore-user-config`; the use of this to prove the host can enforce the
        policy before a launch is `probe_argv`."""
        if self.policy_hook is not None:
            msg = "policy hooks apply to codex exec, not codex sandbox probes"
            raise ValueError(msg)
        return [exe, "sandbox", "-c", "sandbox_mode=" + json.dumps(str(self.sandbox)), *self.config(), "--", *command]

    def probe_argv(self, exe: str, roots: Sequence[str], expect_env: Mapping[str, str] | None = None) -> list[str]:
        """The `codex sandbox` argv proving the host enforces this policy before a launch (`probe.run` runs it, `probe.verdict` reads the
        exit): `expect_env` reached the shell, every root of `roots` is writable, and `/tmp` is not."""
        return self.sandbox_argv(exe, probe.command(roots, expect_env or {}))


@record
class PiAccess:
    """Explicitly accept PI's unsandboxed process. Tool allowlists and project trust do not constrain filesystem or shell access.

    Constrained lanes must refuse PI until an external sandbox is enforced and probed. This policy grants no sandbox guarantee.
    """

    trust_project: bool = False


type AccessPolicy = ClaudeAccess | CodexAccess | PiAccess


def refuse(kind: str, access: AccessPolicy) -> NoReturn:
    msg = f"{kind} cannot take a {type(access).__name__} access policy"
    raise ValueError(msg)
