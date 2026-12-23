"""Headless agent CLIs (claude, codex, opencode, pi) behind one Harness protocol, supervised to a classified outcome.

A harness builds the launch and parses the CLI's stream into typed events once; `run` spawns it in a session of its own, watches it
(silence, first event, answer grace, a limit its own log reports, the network) and stops its whole tree; `classify` turns what the
vendor said into one reason. Callers inject what they own: the live sink, the lane-gone check, the secret policy, the network probe.
"""

from any_agent import access, activity, credentials, events, probe, readiness, stoplog, vendors
from any_agent.access import (
    AccessPolicy,
    ClaudeAccess,
    ClaudePermissionMode,
    CodexAccess,
    CodexApproval,
    CodexSandbox,
    PiAccess,
)
from any_agent.answer import Answer, DecodedAnswer, InvalidAnswer, MissingAnswer, RuleBrokenError, decode_answer, exact_keys, repair_prompt
from any_agent.answer_schema import strict_problems, strict_schema
from any_agent.attempt import AttemptOutcome, AttemptProblem, AttemptResult, Transcript, attempt_outcome, finish_attempt
from any_agent.classify import Exhaustion, Outcome, UnsupportedModel, classify
from any_agent.context import ContextUsage
from any_agent.harnesses.claude import ClaudeHarness
from any_agent.harnesses.codex import CodexHarness
from any_agent.harnesses.opencode import OpenCodeHarness, Profile
from any_agent.harnesses.pi import PiHarness
from any_agent.host import HostConversation, host_conversation
from any_agent.pin import CanaryError, HarnessDriftError, HarnessPin, canary, check_stream, installed_version, require_pin
from any_agent.policy_hook import HookCall, PolicyHook, deny, hook_input
from any_agent.probe import ProbeExit
from any_agent.protocol import Evidence, Harness, LaunchInputs, LaunchSpec, Summary
from any_agent.quota import QuotaReading, QuotaWindow, RateLimit, quota_windows
from any_agent.readiness import LoginState, Readiness
from any_agent.rollout import RolloutTurn, rollout_turns
from any_agent.stop import StopCause, StopReason, describe_stop
from any_agent.supervisor import (
    AnyAgentError,
    IntentNotRecordedError,
    LiveSink,
    LogWatcher,
    NullSink,
    RunHooks,
    RunOutcome,
    Stop,
    StopIntent,
    Supervisor,
    run,
)
from any_agent.usage import Usage, sum_usage
from any_agent.version import HarnessVersion, harness_version
from any_agent.version_check import check_version
from any_agent.watch import HARNESS_LIMITS, Limits

__all__ = [
    "HARNESS_LIMITS",
    "AccessPolicy",
    "Answer",
    "AnyAgentError",
    "AttemptOutcome",
    "AttemptProblem",
    "AttemptResult",
    "CanaryError",
    "ClaudeAccess",
    "ClaudeHarness",
    "ClaudePermissionMode",
    "CodexAccess",
    "CodexApproval",
    "CodexHarness",
    "CodexSandbox",
    "ContextUsage",
    "DecodedAnswer",
    "Evidence",
    "Exhaustion",
    "Harness",
    "HarnessDriftError",
    "HarnessPin",
    "HarnessVersion",
    "HookCall",
    "HostConversation",
    "IntentNotRecordedError",
    "InvalidAnswer",
    "LaunchInputs",
    "LaunchSpec",
    "Limits",
    "LiveSink",
    "LogWatcher",
    "LoginState",
    "MissingAnswer",
    "NullSink",
    "OpenCodeHarness",
    "Outcome",
    "PiAccess",
    "PiHarness",
    "PolicyHook",
    "ProbeExit",
    "Profile",
    "QuotaReading",
    "QuotaWindow",
    "RateLimit",
    "Readiness",
    "RolloutTurn",
    "RuleBrokenError",
    "RunHooks",
    "RunOutcome",
    "Stop",
    "StopCause",
    "StopIntent",
    "StopReason",
    "Summary",
    "Supervisor",
    "Transcript",
    "UnsupportedModel",
    "Usage",
    "access",
    "activity",
    "attempt_outcome",
    "canary",
    "check_stream",
    "check_version",
    "classify",
    "credentials",
    "decode_answer",
    "deny",
    "describe_stop",
    "events",
    "exact_keys",
    "finish_attempt",
    "harness_version",
    "hook_input",
    "host_conversation",
    "installed_version",
    "probe",
    "quota_windows",
    "readiness",
    "repair_prompt",
    "require_pin",
    "rollout_turns",
    "run",
    "stoplog",
    "strict_problems",
    "strict_schema",
    "sum_usage",
    "vendors",
]
