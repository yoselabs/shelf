# any-agent

**Stop writing a new supervisor for every agent CLI.** `claude -p`, `codex exec --json` and `opencode run` are long-running,
tool-using processes: each prints its own stream, retries a limit in its own way and ends in its own words. A **harness** is the
one class that knows a CLI: it builds the launch, parses each output line **once** into typed events and evidence, finds the
transcript and probes the login. `run` supervises any harness the same way, and `classify` turns what the vendor said into one
reason. A sibling of [any-llm](../any-llm/README.md), not a merge: any-llm is an async one-shot `complete()`; a harness is a
supervised process.

## Policy observations and native readers

`events.Cmd(id, text, cwd)` and `events.CmdEnd(id, text, exit, out, secs)` carry command text unchanged, including `curl` commands.
`events.Tool` and `events.ToolEnd` carry `id`, canonical native `name`, existing display `arg`, and typed `paths: tuple[str, ...]`;
`.path: str | None` is the first reported path. Paths are native lexical values, relative to the tool's working directory when relative;
replacement text and search patterns never become paths. Native Read/Edit/Write names become `read`/`edit`/`write`;
MultiEdit and NotebookEdit become `edit`. Unknown extension names retain their spelling. Codex edits preserve every changed path.
All event constructors are keyword-only. IDs are native tool-use IDs; missing IDs remain None.
Codex `tool_call` items are `Tool`/`ToolEnd` named by their `tool`. A Codex `error` item is a warning, not the failure:
`HarnessError(kind="warning")`, which never becomes `Evidence.error`; `model rerouted: A -> B (reason)` sets `Evidence.model` and
`Summary.model` to B. `function_call_output`, `hook_prompt`, `sub_agent_activity` and `todo_list` items yield no event; only an
item type this version does not know is `Unknown`.
A Codex `agent_message` whose `phase` is `final_answer` is `Msg(final=True)`, so the answer timer starts at the message; without a
`phase` the turn's end still starts it. Codex `cache_write_input_tokens` is read into `Tokens.cache_write` from `turn.completed`
and the rollout, and `res["tokens"]` / `res["cumulative"]` carry `cache_write` when the CLI reports it (`Usage` has no such field).

`Harness.observation_only: bool` is True for every current stream: a start report cannot authorize or prevent execution.
Pre-execution authorization uses `ClaudeAccess.policy_hook` or `CodexAccess.policy_hook`, independently of stream observation.
`secret_event` selects policy callback observations: Claude None (native hook), Codex `(Cmd, Tool, ToolEnd)`,
Pi `(Cmd, Tool)`, OpenCode `(CmdEnd, ToolEnd)`. Pi requires no subclass to observe both commands and file calls.
Consumers should handle both command event types and both tool event types. Findings from command text are observations;
the caller owns whether a proven secret-path argument warrants stopping subsequent work.

`hook_input(raw_json: str) -> HookCall` decodes Claude/Codex PreToolUse payloads once. Read `.tool` (`shell`, `patch`, `file`, `other`),
`.name` (canonical operation), `.command`, `.paths`, and `.id` (for refusal receipts). Codex patch paths are absolute lexical paths;
remote patches fail loud. `deny(reason: str) -> str` returns the denial JSON accepted by both hooks; print it and exit zero.
The caller supplies policy decisions and refusal wording.

`Harness.quota(env: Mapping[str, str], days: int, *, refresh=False) -> tuple[QuotaReading, ...]` discovers the newest valid Codex report across the last
`days` populated rollout dates. Each reading has `at`, `source` (harness kind), `reached` and `windows`;
each window has `name`, `label`, `used_percent`, `window_minutes`, `resets_at` (epoch seconds or None).
`days` must be positive. No account requests or credential reads occur.
`Harness.turns(path: Path) -> tuple[RolloutTurn, ...]` reads Codex model requests using the existing rollout parser:
`at`, `usage: Usage`, `model`, `duration` (seconds since the previous usage report, not inference latency).
Claude, Pi and OpenCode currently return empty tuples for both readers. Missing quota stores yield no readings;
quota discovery skips unreadable/corrupt rollouts and scans newest mtime first, stopping below the newest report timestamp.
Timestamp ties keep the first report in date/file order. Explicit `quota_windows` and `rollout_turns` file readers still raise on I/O errors.

Codex's opt-in `refresh=True` reads `account/rateLimits/read` through a short-lived `codex app-server` only when saved evidence
is absent or at least five minutes old. It starts no inference turn, uses a minimal environment, discards stderr and always reaps
the child. A ten-second timeout or any unavailable/malformed response retains saved evidence. The returned `QuotaReading.at`
is the live read time. `any_agent.harnesses.codex_quota.read_fresh(env)` collects directly for background refreshers; snapshots
should consume cached readings. Known `codex_other` / `codex_review` buckets use separate `codex:<limit-name>` sources;
unknown buckets and account/credit fields are discarded. Existing callers remain local-only by default.

`Outcome.exhaustion: Exhaustion` is `window_exhausted`, `credit_exhausted` or `none`, independently of the existing reason.
`Summary.rate_limits` and `Evidence.rate_limits` hold `tuple[RateLimit, ...]`: `window: str | None`, `exhausted: bool`,
`resets_at: float | None` (epoch seconds), `status: str | None`, `on_credits: bool`, `used: float | None`. Unknown vendor strings are discarded.
`on_credits` is True when Claude's report says the request was billed to paid usage credits instead of the plan
(`isUsingOverage` or `overageInUse` is the JSON value true); absent or any other value gives False. `used` is the share of
the window used, 0.0 to 1.0, from Claude's `utilization`; absent, non-numeric, non-finite or outside that range gives None.
Codex reports leave `on_credits` False and `used` None; read `QuotaWindow.used_percent` for Codex.
Claude's rejected `rate_limit_event` and Codex quota reports with `reached` prove window exhaustion; existing credit-exhausted
vendor words prove credit exhaustion. Generic HTTP 429, rate-limit text and login failures alone yield `none`.
`reached` is Codex's `rate_limit_reached_type`, never a window name: `QuotaReading.rate_limit()` names the window at or
above 100 % used (the later reset when both are); a credit-depleted type names no
window, and any type with no full window keeps `window` and `resets_at` None. A Codex, OpenCode or Pi error that says `usage limit` and states a
reset `parse_reset` reads (`try again in 3 hours 12 minutes`, `Try again at 3:12 PM.`, `try again at Dec 28th, 2026 3:12 PM.`)
adds `RateLimit(window=None, exhausted=True, resets_at=...)` unless quota telemetry already proved a reset; a limit
message without a stated reset adds nothing.
OpenAI words (`vendors/openai.py`): `spend cap`, `insufficient_quota`, `exceeded your current quota` and Codex's
`Quota exceeded. Check your plan and billing details.` are credit exhaustion; `You’ve hit your usage limit ...` stays a limit.
Pass `summary.rate_limits` to `classify(..., rate_limits=...)`; `attempt_outcome` does this automatically.
A Codex rollout is found by thread id under `sessions/` and `archived_sessions/`, also as a reverted thread's
`rollout-<ts>-<thread>_<rollout>.jsonl` and compressed as `.jsonl.zst`; the newest uncompressed file wins. A `.zst` rollout is read
through the standard library's `compression.zstd` (Python 3.14); on an older interpreter it is found but unreadable: `transcript`
names it, summaries carry no rollout usage or limits from it, quota discovery skips it, and `quota_windows` / `rollout_turns` raise
`OSError`. Quota discovery reads `sessions/` only.

`QuotaReading.rate_limit()` projects parsed Codex telemetry to the same evidence. Codex's `rate_limit_reached_type` is never a
window name: with a reached type, `window` and `resets_at` come from the window at or above 100 percent (the latest reset when
both are full) and `status` keeps a known reached type. `workspace_owner_credits_depleted` and `workspace_member_credits_depleted`
name no window and prove credit exhaustion: `exhaustion` is `credit_exhausted` and a `rate_limited` reason becomes
`credit_exhausted`. Codex summaries read only the current invocation's
rollout reports on resume; quota utilization alone never proves exhaustion. Successful runs still classify as None.

`host_conversation(env: Mapping[str, str], kind: str = "", parent_id: str = "") -> HostConversation | None`
returns `kind`, `parent_id`, `title`. With no explicit pair it discovers `CLAUDE_CODE_SESSION_ID` before `CODEX_THREAD_ID`;
no host returns None. Supply both `kind` and `parent_id` to look up a saved host. Claude uses `CLAUDE_CONFIG_DIR` and Codex `CODEX_HOME`,
otherwise injected `HOME` supplies `.claude`/`.codex`. Titles come from bounded native transcript/index tails;
missing titles remain None. Opaque host IDs are retained but only UUIDs enter file lookup. Unexpected I/O failures raise.

`Summary.usage() -> Usage | None` returns per-invocation tokens and requests; `.cumulative: Usage | None` retains Codex thread totals.
Codex subtracts the resume baseline once; callers use these counts directly. Missing fields/baselines stay None; interrupted counts stay incomplete lower bounds.

`Summary.context: ContextUsage | None` holds `tokens` (latest model call's input, including cached input),
`peak_tokens` (largest observed input this invocation), `window_tokens` (reported capacity), and `compactions`.
All counts are exact integers; unreported fields stay None. Read `RunOutcome.summary.context` or
`AttemptResult.summary.context` after a run, `harness.evidence.context` during it, and `events.Tokens.context`
(also `TurnDone.usage.context`) in the live stream. Context-only changes emit a `ContextUsage` event.
A `LiveSink.feed` caller sees both while the run is going; `Activity` lines carry no context.
Peaks cover observed calls only and remain useful lower bounds after interruption; a compaction boundary does not
replace the latest call's count with the summary's size. Paid/cumulative usage is separate.

| Harness | Latest and peak input | Window | Compactions | During the run |
| --- | --- | --- | --- | --- |
| Codex | `last_token_usage.input_tokens`; rollout recovery scoped to the invocation on resume | `info.model_context_window` | `compacted` / `context_compacted` paired once | All three, read from the rollout file |
| Claude | Main-loop message input plus cache read/write | Answering model's `modelUsage.contextWindow` when reported | Distinct `system/compact_boundary` entries | Tokens and compactions; the window stays None until the result |
| OpenCode | Step input plus cache read/write | None | None | Tokens |
| Pi | Completed message input plus cache read/write | None | `compaction_end` with a result and not aborted | Tokens and compactions |

Codex `--json` stdout never carries token counts or compactions. Once `thread.started` names the thread, the harness reads the
new whole lines of its rollout file as stdout lines arrive, at most once every `codex_rollout.TAIL_EVERY_S` seconds, so a
Codex context reading is as fresh as the last stdout line. No rollout file yet, or a sealed run that writes none, leaves context None.
A Claude message with `parent_tool_use_id` is a subagent's call and never moves the main context.

No window is inferred from a model name. Codex's turn-wide `turn.completed.usage` is accounting, so it cannot
supply per-call context without native token-count evidence. Claude result-wide totals are likewise never context.

`command_exit(command, exit_code, output=None, *, signal=None) -> ExitMeaning | None` distinguishes `CommandReason.MISSING_MODULE` from `MISSING_TOOL`.
`ExitMeaning.module: str | None` carries the missing Python module name; successful output never earns a failure classification.

`Activity.module: str | None` preserves that diagnostic through `Timeline.add`, `encode` and `decode`, even when output is clipped.
Command `Activity.text` retains the first 300 and last 297 characters around `\n…\n` within 600 characters; short commands stay intact.

Stdlib plus [stream-proc](../stream-proc/README.md) (the shelf's one place that signals a process; itself stdlib-only), so a
vendoring consumer copies both. POSIX only. No consumer's names (lanes, routers, state, holds) appear here: those are injected.

```python
from any_agent import ClaudeHarness, LaunchInputs, RunHooks, classify, run

h = ClaudeHarness()
spec = h.launch_spec(
    LaunchInputs(
        exe="claude",
        cwd=".",
        model="m",
        effort="high",
        prompt="brief",
        env=env,
        session=uuid,
        system="rules",
        settings=guard_json,
        write=False,
    )
)
out = run(h, spec, timeout=3600, hooks=RunHooks(ref=save_ref, beat=stamp_lease), policy=secret_path_of, gone=lane_marked_out)

s = out.summary  # text, rc, res (ref, tokens, turns, acct...), vendor, stderr, work
why = classify(s.rc, s.vendor, s.stderr, out.timed_out, s.work, {"watchdog": out.watch.why, "msg": out.watch.msg})
```

## Model refusals (0.43.0)

`Summary.refusal: str` and `Evidence.refusal: str` hold the vendor's own word for a refused run, or `""` when none was seen.
`attempt_outcome` then returns `AttemptOutcome(state="failed", reason="refused", detail=<that word>)` with
`classification == Outcome("refused", <that word>, "harness")`, also when the CLI exited 0. Our own facts (secret, watchdog,
timeout), a measured 401/403/429 and the vendor's credit, limit and login words win over it. Only typed fields decide; the
answer text never does, so a decline written as prose is still an answer.

| Harness | Typed marker read | Value |
|---|---|---|
| Claude | result or assistant `stop_reason: "refusal"`; `system` `model_refusal_no_fallback` | `api_refusal_category` when an event carried one, else `refusal` |
| OpenCode | `step_finish` `part.reason: "content-filter"`; `error.type: "provider.content-filter"` | `content-filter` |
| Pi | final assistant `message_end` with `stopReason: "error"` and `rawStopReason` `refusal`, `sensitive`, `content_filter`, `SAFETY`, `IMAGE_SAFETY` | the `rawStopReason` |
| Codex | none: `exec --json` has no refusal field, a decline in prose exits 0 | always `""` |

Claude `model_refusal_fallback` followed by an answer is not a refusal; a result whose `stop_reason` is another word clears one.
OpenCode and Pi let the last step or assistant message decide. Pi sets `rawStopReason` in its Anthropic adapter; other providers
are unverified, and an OpenAI Responses refusal folded into text is not seen. These shapes come from SDK types, docs and
source reading, not from captured refusals.

A Pi final `stopReason: "length"` does not stand (`stands` and `res["answered"]` false, reason `worker_failed`). A Claude result
with `subtype: "error_max_budget_usd"` classifies as reason `budget`, detail its `errors[]`.

## Rules

- **Two axes, two folders.** A *harness* is a CLI (`harnesses/claude.py`, `codex.py`, `opencode.py`): argv, env, event parser, usage
  arithmetic, transcript, login probe, its measured `limits` and the few words only it speaks (a `--resume` thread it does not know). A
  *vendor* is an API (`vendors/anthropic.py`, `openai.py`, `xai.py`, and `common.py` for what every HTTP API and OS shares): the words its
  errors use for a limit, a spent balance, a login, a refused request, a broken network. One CLI (opencode) speaks to many vendors and
  one vendor (Anthropic) is spoken to by more than one CLI, so the two never share a file. A vendor is data (`Vendor`), added to
  `vendors.registry()`.
- **One Harness protocol.** `protocol.py`: `launch_spec`, `parse_line`, `summary`, `transcript`, `login_probe`, `limits`. `parse_line` is called once
  per line; the live sink, the turn rules and the classifier all read the same `HarnessEvent` records (`any_agent.events`).
- **Claude's launch rules are in one place.** `claude.launch_argv` never passes `--bare` (it skips OAuth and the keychain, so a
  subscription run would need an API key) and raises `ValueError` if it would. `LaunchInputs.auth` picks exactly one of two modes:
  `subscription` (default; `claude.launch_env` drops `ANTHROPIC_API_KEY` so the run stays on the login) or `api_key` (the key must be in
  `env[api_key_env]`, default `ANTHROPIC_API_KEY`, else `ValueError`). The API lane maps that source to `ANTHROPIC_API_KEY` and
  removes its original name; both lanes refuse competing tokens and routing. `ClaudeHarness.launch_spec` applies both.
  Pass matching `auth` and `api_key_env` to `readiness(harness, env, ...)`: API readiness checks the key, subscription readiness checks
  login using the supplied env. Diagnostics discard raw auth output. `LaunchInputs.budget_usd` passes Claude's native
  `--max-budget-usd` on regular and sealed launches; None omits it.
- **A sealed launch is a completion without usable tools.** `LaunchInputs.sealed=True` uses an empty temp cwd and ignores ambient
  configuration. Claude disables tools directly. Codex CLI **0.177.3** disables shell, web, image, browser, agent and plugin tools;
  a built-in, failure-blocking `PreToolUse` hook denies every remaining call, including model-exposed `apply_patch` and resource tools.
  Tool definitions may remain visible; their calls are refused. An isolated `CODEX_HOME` links authentication without reading it and
  inherits no user hooks, skills or session storage. The default for completions (any-llm); an agent leaves it off.
  Call `harness.cleanup()` afterwards to remove both temporary directories. Reverify the CLI pin when upgrading; managed hooks
  remain authoritative. Live probes confirmed shell reads before the fix, then absent shell access and hook-denied patch, clock
  and resource-list calls after it.
- **`run` supervises, the caller injects.** What it needs from the caller comes as callables, never as imports: `live` (a
  `LiveSink`: `started/feed/poll/end`), `gone() -> (why, msg) | None` (the lane was marked out, why = limit|credit|logged_out: stop and say why), `policy(event) -> str | None`
  (a command names a secret path: stop before it uses what it read), `net_up() -> bool` (one probe once the worker has waited
  for the network past 15 s), `log` (a `LogWatcher` over the CLI's own log: opencode retries a limit forever without exiting), and
  `RunHooks` (`started`, `ref`, `beat`, `idle_s`, `unattended`, `stops`).
- **What stops a worker.** The deadline (`timeout`), `Watchdog` (no first line within `first_event_s`; silence past `silence_s`;
  both on a monotonic clock that skips a sleeping laptop), `Turn` (a final message then `grace_s` of quiet = `answer`),
  the lane check, the log watcher, the network. The whole process tree is
  stopped (SIGTERM, grace, SIGKILL); each stop is a `StopReport` in `hooks.stops`. A caller that dies takes its worker along
  (`unattended`).
- **Activity is the display form of the events.** `any_agent.activity.Timeline().add(event, now)` folds the typed events of any harness (and the
  caller's wall-clock time, which no CLI line carries) into `Activity` records: a command or tool as `running` then `finished` with its
  `duration_ms`, the agent's `waited_ms` before it, a message, an error, a wait. `encode`/`decode` carry one as one JSON line, so a consumer
  can keep a file of them and show it without parsing any vendor line. Display only: it decides nothing.
- **One ladder.** `classify(rc, vendor_err, stderr, timed_out, work_seen, structured) -> Outcome(reason, detail, source) | None`.
  First match wins: our own facts (secret, watchdog, timeout), a 4xx status we measured, the vendor's words (credit, limit, login,
  bad request, network), then the exit code. The model's answer is never an argument, so a worker that says "rate limit" cannot
  take its lane out. The ladder merges `common`, every registered vendor (or the ones named in `only=`) and the CLIs' own words. A
  `None` result means the run is done.
- **Limits are caller data.** `HARNESS_LIMITS` is the one defaults table: Codex 2400 s, Claude 600 s, OpenCode/PI 900 s,
  and `default` 900 s for unknown harnesses. `Limits.for_harness(kind)` looks up that table; each harness uses it for
  `harness.limits`. Override with `run(limits=Limits(first_event_s=120, silence_s=2400))` or `RunHooks(idle_s=)`.
  The 120 s first-event deadline applies only before any activity; every stdout/stderr chunk or delta, including reasoning
  start, resets inactivity. There is no separate stall deadline. Expiry yields `hung` and
  `no activity for <N> s (limit <M> s)` in `out.watch.msg` and `out.watch.words`; `attempt_outcome(out)` and
  `finish_attempt` preserve it in `outcome.detail`. Direct `classify` callers pass `structured={"watchdog": "hung", "msg": out.watch.msg}`.
- **Sandboxed opencode.** `OpenCodeHarness(profile, root, sandbox=Sandbox(readable=..., scratch=..., runners=...))` writes a
  `sandbox-exec` shell (macOS) and a permission table; the caller names what it adds.
- **Direct opencode (0.43.0).** `OpenCodeHarness(profile, root, direct=OpenCodeDirect(), env=env)` is the explicit opt-in to an
  unsandboxed OpenCode (Linux, or a Mac host that must not be confined): no shell wrapper, the caller's `SHELL` and tool caches
  stay, `supported()` is True and readiness skips the `sandbox-exec` probe. Nothing confines the process: the permission table is
  the only limit, and OpenCode enforces it itself. `write=True` → `edit` and `bash` `allow` (`engine_only` recipes still denied);
  `write=False` → both `deny`. Secret and `.env` reads, `task` and `external_directory` keep the sandboxed rules (`read_roots` open
  outside folders); `webfetch`/`websearch` are `deny` unless `OpenCodeDirect(web=True)`. No rule says `ask`: a headless `run`
  rejects an ask. An allowed `bash` has the host user's files, processes and network; the caller owns any container around it.
  The private config root, the `OPENCODE_DISABLE_*` switches, the provider profile and the argv are the sandboxed launch's.
  `opencode_direct.RULE` is pin text that does not promise a sandbox. Without `direct` nothing changes.
- **Caller stop (0.43.0).** `run(..., stop=callable)` asks the callable every `POLL_S` (0.5 s); pass `threading.Event().is_set`
  or any `() -> bool`. True stops the whole tree through the same path as every other stop (intent hook, SIGTERM, 5 s grace,
  SIGKILL, report) with `StopReason.CALLER`: `out.stop == "caller"`, `attempt_outcome(out)` → state `stopped`, reason `caller`
  (`classification` keeps what the exit looked like). Counts seen before the stop stay in `Summary.usage()` with
  `incomplete=True`, whatever the harness counted. The stop reaches descendants by parent link, not only by process group: a
  child detached into its own session (Pi's bash children) is signalled too; a process re-parented away before the stop is not
  found. All four CLIs handle the first SIGTERM themselves (Claude 143 without a result, Codex 1 without `turn.completed`, Pi
  and OpenCode 143). A callable that raises ends the run as any caller exception does. `gone=` stays the lane mark (10 s poll).
- **Stops, answers, usage, pin.** `StopReason` (what `StopIntent.reason` holds) maps to a `StopCause`; `describe_stop` says a stop in one sentence and
  `stoplog.StopRecord` keeps it durably (intent before the signal, report after, gone once `reconcile` observed it). `Summary.usage()` types the
  counts (unreported is None). `exact_keys`, `RuleBrokenError`, `repair_prompt` and `strict_schema(Model)` / `strict_problems(schema)` serve a strict answer
  and the same-session repair. `HarnessPin` plus `require_pin`, `check_stream` and `canary` fail loud when the CLI drifts from the version a claim
  was checked against (a cost cap only detects overspend). `CodexAccess.probe_argv` proves the sandbox holds before a launch;
  `credentials.locate` gives the allow-listed environment and the executable.
- **Beside the harnesses.** `reset_parse` reads a limit message into a reset time (`parse_reset`, `limit_until`);
  `drops.looks_dropped` says a stream broke; `CodexOverlay` is a generated Codex home with an auth symlink.

## Launch inputs (0.36.0)

Pass task text as `prompt` and persistent instructions/pin text as `system` on every launch, including resume.
Claude/Pi append the native system prompt; Codex sets `developer_instructions`; OpenCode appends the pin to stdin.
Empty `model`/`effort` selects the native default independently in every harness. A fresh Claude `session` must be a UUID
(compact or dashed); argv and evidence use dashes. Empty `session` lets Claude choose. `resume` stays an opaque reference.

Use `ClaudeAccess(policy_hook=PolicyHook(command=(absolute_python, absolute_policy_script)))` with
`LaunchInputs(read_roots=(brief_directory,), access_policy=access)` to install the native PreToolUse command and
`permissions.additionalDirectories`. Arguments are shell quoted; timeout is serialized. The script receives Claude's native
hook input and uses Claude's exit-2 refusal protocol. Codex's `hook_input`/`deny` and `onFailure` encoding apply to Codex only.
Typed hooks refuse raw `hooks` settings; other settings and existing additional directories are preserved.

`ClaudeAccess(sandbox=ClaudeSandbox())` turns on Claude Code's own Bash sandbox, closed: `sandbox.enabled`,
`failIfUnavailable` (Claude Code exits at startup when the sandbox cannot start, instead of running commands unsandboxed),
`allowUnsandboxedCommands: false` (the `dangerouslyDisableSandbox` retry is ignored) and `network.strictAllowlist` with an empty
`allowedDomains` (no host is reachable, and no permission mode or classifier can add one). Each opening is a named field:

| field | default | setting | effect |
|---|---|---|---|
| `allowed_domains` | `()` | `network.allowedDomains` | hosts sandboxed commands may reach: `example.com`, `*.example.com`, `host:443` |
| `allow_write` | `()` | `filesystem.allowWrite` | writable paths beyond cwd and Claude's temp folder; `/abs` or `~/x` only |
| `excluded_commands` | `()` | `excludedCommands` | patterns that run **outside** the sandbox, e.g. `docker compose *` |
| `allow_unsandboxed` | `False` | `allowUnsandboxedCommands` | lets Claude rerun a command unsandboxed; in `auto` mode nobody is asked |
| `fail_if_unavailable` | `True` | `failIfUnavailable` | `False` → commands run unsandboxed when the sandbox cannot start |

The block merges into `--settings` beside caller settings, the typed hook and `read_roots`; a raw `sandbox` key next to the
typed option is refused. Limits, from Claude Code's docs (checked 2026-12-27):

- Not a security boundary. It covers Bash commands and their children only: Read/Edit/Write, command hooks and MCP servers run
  outside it. To bound the whole CLI, run it in a container or VM.
- macOS, Linux and WSL2 only. Linux and WSL2 need `bubblewrap` and `socat` installed; any-agent does not probe for them, the
  failed start is the signal. Native Windows never starts with `fail_if_unavailable`.
- `failIfUnavailable` checks at startup. A sandbox that passes the check and later fails to initialise keeps the session alive
  and refuses each sandboxed command.
- Sandboxed commands can still read most files. `WebFetch(domain:...)` allow rules and `Edit(...)` allow rules in the caller's
  settings widen the network and write lists; `--restricted` keeps user and project settings out.
- A sealed launch has no tools, so it carries no sandbox block.

`CodexAccess(skip_git_repo_check=True)` accepts cwd outside trusted Git repositories. Approval, network, compaction,
user-config/rules isolation and hooks already have typed fields. Pi requires explicit `PiAccess(trust_project=False)`;
OpenCode retains its constructor's sandbox. Generic callers pass `system`, `session`, `read_roots` and `access_policy`
without editing argv or building native settings JSON.

## Codex access on Codex CLI 0.180.0

Checked against the 0.180.0 binary without a login: each value below passes its configuration load.

**Approval.** `CodexAccess.approval` takes `CodexApproval.NEVER`, `ON_REQUEST`, `UNTRUSTED` or a `CodexGranular` record.
`ON_FAILURE` is removed: Codex now reads `on-failure` as an alias of `on-request`, so the name promised a policy that no
longer exists; callers pass `ON_REQUEST`. `UNTRUSTED` stays because Codex still applies it as its own policy (every command
needs approval unless an exec-policy rule allows it), though Codex documents it as internal to projects marked untrusted.
`CodexGranular(sandbox_approval, rules, skill_approval, request_permissions, mcp_elicitations)` names the five kinds of
request; each defaults to True (the request is asked) and False rejects that kind without asking. It is emitted as the TOML
inline table `-c approval_policy={granular={sandbox_approval=true,...}}` with all five keys; a JSON object is refused by Codex.
Headless `codex exec` has nobody to ask: with the default reviewer every request that is asked is rejected at once.

**Automatic review.** `CodexAccess(reviewer=CodexReviewer.AUTO_REVIEW)` hands every asked request to Codex's reviewing
subagent instead of rejecting it; `CodexReviewer.USER` names the manual reviewer, and None leaves Codex's own default (eligible
OpenAI sessions default to automatic review). The launch passes the dedicated `--approvals-reviewer` flag on fresh and resumed
runs, and with no explicit approval it also sets `approval_policy="on-request"`. Two combinations are refused because nothing
would reach the reviewer: `DANGER_FULL_ACCESS` (no sandbox, nothing to escalate) and `CodexApproval.NEVER` (nothing is asked).
`READ_ONLY` and `WORKSPACE_WRITE` both work. `--approve-for-me` is never used: it conflicts with the sandbox flag. A denied
request arrives as the same `declined` command item as before, so it reads as `Denied`.

**Shell environment.** By default Codex hands the model's commands the whole environment of the `codex` process
(`inherit="all"`, `ignore_default_excludes=true`), names containing `KEY`, `SECRET` or `TOKEN` included. Four optional fields
narrow it, each emitted as its own `-c shell_environment_policy.<key>` and omitted when None:
`shell_inherit` (`CodexShellInherit.ALL`, `CORE`, `NONE`), `shell_ignore_default_excludes` (False restores Codex's own
`*KEY*`/`*SECRET*`/`*TOKEN*` filter), `shell_exclude` and `shell_include_only` (tuples of case-insensitive glob patterns; an
empty `shell_include_only` is emitted as `[]`, which Codex treats as no filter). Codex applies them in one order: inherit,
default excludes, `shell_exclude`, `shell_env`, then `shell_include_only`, so a variable set through `shell_env` must also match
`shell_include_only` when one is given. A clean shell: `CodexAccess(shell_inherit=CodexShellInherit.CORE, shell_ignore_default_excludes=False)`. This
narrows what the model's commands see, not what the `codex` process itself receives: scrub `LaunchInputs.env` as well.

**Generated homes.** A sealed launch and a policy-hook launch each run in a generated `CODEX_HOME`. Codex 0.180 degrades
under the system temp folder (it cannot create its helper binaries there), so the home is made under
`<XDG_CACHE_HOME or HOME/.cache>/any-agent/codex-homes/`, read from the injected env, or under `CodexHarness(env=..., homes=path)`
when the caller names a root; choose one outside the temp folder. `harness.cleanup()` removes it, so a killed supervisor leaves
its folder behind in that root. The home links the real `auth.json`. Codex saves a refreshed login by renaming a new file over
`auth.json`, which replaces the link; on cleanup a login that is no longer the link is written back over the real one,
atomically and with the real file's mode, only when it is a JSON object and newer (a later `last_refresh`, or a later
modification time when either side has none). A failed write-back does not fail cleanup. Two generated homes that refresh
at the same moment still race at OpenAI's end: keep one job stream per login.

**A Codex home per slot.** `CodexHarness(env=..., home=Path("/abs/slots/a/codex-home"))` runs Codex in a persistent home
of the caller's own: every launch sets `CODEX_HOME` to it (over any `CODEX_HOME` in the harness env or `LaunchInputs.env`),
and the rollout lookup, `summary`, `transcript`, `quota`, `effort_levels` and `login_probe` read the same folder. The path
must be absolute and should sit outside the system temp folder; the launch creates the folder when it is missing (Codex
itself refuses a `CODEX_HOME` that does not exist). Sealed and policy-hook launches still run in a generated home, linked to
this one's `auth.json` and, for hooks, its session folders. Without `home` nothing changes: `CODEX_HOME` in the injected env,
else `HOME/.codex`, as before.

any-agent copies no credentials into a home. A fresh home is not logged in, so it needs one of: a copy of an `auth.json`
made by `codex login` (placed by the caller, mode 0600), or `CODEX_API_KEY` in `LaunchInputs.env`. A copied `auth.json`
is a second holder of one refresh token: OpenAI's guidance is one job stream per auth file, so two slots that share a copy
and refresh at once can invalidate each other. The caller serialises that (one lock around refresh, or one slot per login)
and writes a refreshed copy back where it keeps the original. A thread resumes only from the home that holds its rollout,
so record the home with the thread id.

## Synchronous Codex policy hooks (0.30.0)

```python
from any_agent import CodexAccess, CodexApproval, CodexSandbox, PolicyHook

access = CodexAccess(
    sandbox=CodexSandbox.READ_ONLY,
    approval=CodexApproval.NEVER,
    policy_hook=PolicyHook(command=(absolute_python, absolute_policy_script), timeout=10),
)
# Pass access_policy=access in LaunchInputs, then harness.cleanup() after the run.
```

Codex CLI **0.177.3** supports blocking `PreToolUse` hooks in fresh and resumed
`exec`. A supplied hook receives JSON on stdin before a tool executes. Use
`hook_input(raw_json) -> HookCall(tool, command, paths)` and write `deny(reason)`
to stdout, exiting zero, to refuse a call; empty stdout with exit zero allows it.
`PolicyHook.on_failure` is always `"block"`: crashes, timeout and malformed JSON
block the pending tool. Timeout is a whole number of seconds, 1–600.

The launch emits `features.hooks=true`, `features.plugins=false`, and
`hooks.PreToolUse=[{hooks=[{type="command",command="<shell-quoted argv>",timeout=10,onFailure="block"}]}]`
as invocation-local `-c` TOML, plus `--dangerously-bypass-hook-trust` and
`--ignore-user-config`. It creates an isolated `CODEX_HOME`, linking authentication
without reading it and retaining the original session storage for resume/export.
User configuration and hooks are not copied; project configuration stays untrusted.
The supplied script and interpreter must remain available at their absolute paths.
Sealed launches, `sandbox_argv` probes and raw access/isolation flags (except
`--skip-git-repo-check`) refuse this combination. The old CodexOverlay shim/rule
constructor is removed; `CodexOverlay(real_home, root)` owns the isolated home only.

Captured inputs use `tool_name="Bash"` or `"apply_patch"`, with the shell command
or patch text in `tool_input.command`. Intercepted shell patches also carry
`parent_tool_use_id` and `workspace_cwd`. `HookCall.paths` includes add, update,
delete and move paths, lexically made absolute against the hook's `cwd` without
filesystem reads. Shell paths stay empty; other tools retain their input as JSON
in `command`. Invalid shapes raise TypeError or ValueError; remote patches raise ValueError.

Live verification covered denied/allowed shell commands, direct patches, shell
patch interception, fresh/resumed sessions, and failure blocking. A trusted
project's `.codex/hooks.json` ran alongside other hooks; the isolated launch did
not load it. Managed system/enterprise hooks remain authoritative and must be
vetted separately. On a host without those sources this isolates the supplied
hook. Hosted tools and some specialized paths have no hook coverage; later
`write_stdin` input does not get another PreToolUse call. Use sandboxing for effect
prevention and pin/canary checks when upgrading the CLI. Stream policies remain
observations after execution. See the [Codex hook reference](https://learn.chatgpt.com/docs/hooks)
for tool coverage and managed sources.

## What it is not

A router, a lane or lease table, a health or hold record, a cockpit, a publisher or a settler: those stay with the app, which
turns a `classify` reason into effects. It does not install or log in to a CLI, and no part of it calls a model by itself.

`RunHooks.started(worker)` now runs behind stream-proc's exec gate: the process
exists but target execution is withheld until the callback returns. Persist the
Worker's PID, process group, native start token and boot UUID there. Callback or
live-start failure, including BaseException, aborts before target execution. The
callback must be a bounded durable registration operation. This closes the initial
registration window; it does not provide coordinator restart/result collection or
whole-workload custody after a supervisor dies.

## Validated answers from one execution

`decode_answer(text, decode)` parses one complete JSON value and passes it to the
caller's typed decoder. The decoder returns its domain record or raises ValueError
for expected schema rejection; unexpected programming errors propagate.

```python
from any_agent import DecodedAnswer, decode_answer

raw = run(harness, spec, timeout, hooks)  # existing supervised execution, once
answer = decode_answer(raw.summary.text, decode_plan)
# DecodedAnswer(value), MissingAnswer(), or InvalidAnswer(kind="json"|"schema", reason=...)
```

Whitespace-only text is missing; JSON null is a value for the decoder to validate.
Trailing prose/documents, fences, duplicate keys and nonfinite numbers are invalid.
There is no extraction, repair or retry. Forward the caller's corresponding schema
file through nonsealed Codex LaunchInputs.schema; schema forwarding alone does not
validate the returned answer. Keep the raw outcome alongside answer validity:
valid JSON does not establish execution success, and existing answer-grace/stands
facts must not be replaced with an rc-only decision. Usage absent from the harness
remains unknown; `Summary.cost` defaults to None, while a reported zero remains 0.0.
This holds for Claude, OpenCode and Pi: no step with a cost is None, never 0.0 (OpenCode's free profile is a known 0.0).

If harness summary construction fails, `RunOutcome.problems` retains an
`AttemptProblem(stage="summary")` with the original exception. The result keeps
the exit code, output, stderr, stream tail and observed reference, vendor diagnostic
and usage. `finish_attempt` carries that raw result and problem into `AttemptResult`;
its `answer` callback can supply an independently observed final answer.

`harness.effort_levels(model)` returns `None` when local model information is
unknown or unreadable. Callers accept the requested effort in that case; Codex
launches pass the requested value through, including for models absent from its cache.

`Summary.model` is the model id that actually answered (resolved, not the requested
alias) and `Summary.harness_version` the CLI's own version; both are typed `str` fields (not `res` keys), `""` when the
harness cannot tell. Claude reads them from the stream's `system/init` event, codex from
the thread's rollout file, opencode always reports `""`. `Summary.harness` names the CLI (`claude`, `codex`, `opencode`) and `Summary.effort` is the
reasoning effort the run used (codex: the rollout's own value, else what the launch asked for;
`""` for none). Store them per attempt to compare workflows.

Finished command activities carry `output` (the last 1500 characters by default),
`output_truncated`, and a typed `reason`. Set `Timeline(output_cap=3000)` for a larger
tail; the cap must be positive. Classification uses the full output before cutting.
`None` output means unreported; `""` means reported empty. The JSON codec adds optional
`out`, `out_cut` (true when cut), and `reason` keys; old lines decode with unknown evidence,
and readers that ignore unknown keys keep working. Existing `duration_ms` uses the
harness's measurement when present, otherwise the paired start/end arrival times.
An unreported exit remains `None`, distinct from zero.

Structured command evidence uses the same `Activity` value, including its output tail,
truncation marker, duration, exit code and typed reason:

```python
from any_agent.activity import decode, fold_commands
from any_agent.command import command_exit

meaning = command_exit("cd project && rg needle", 1)  # kind="benign", reason="no_match"
commands = fold_commands(item for line in activity_lines if (item := decode(line)) is not None)
failures = [item for item in commands if item.exit_meaning is not None and item.exit_meaning.kind == "failed"]
```

`command_exit(command: str | Sequence[str], exit_code: int | None, output=None, *, signal=None)`
returns `ExitMeaning | None`. Its `kind` is `ok`, `benign`, or `failed`; its `reason`
is a `CommandReason`. Exit 1 means `no_match` for rg/grep/egrep/fgrep, `differs` for
diff/cmp, and `false` for test/[. Measured signals and diagnostic failures take
precedence. Unknown status without diagnostics stays None. `command_word(command)`
returns the executable basename: argv arguments stay literal, while shell text uses
the last simple &&/; segment. Quoting, escapes and comments are respected;
pipelines, background jobs, substitutions, multiline programs and malformed quotes
receive no benign inference. Three-word sh/bash/zsh -c/-lc wrappers are unwrapped.
This is conservative status interpretation, not shell execution or a full shell parser.

`fold_commands(activities: Iterable[Activity]) -> tuple[Activity, ...]` keeps the
latest finished command per id, in first-seen order. Id-less records remain distinct;
running-only commands and other activities are omitted. Use Timeline scopes for
separate attempts. `Activity.exit_meaning` reads the recorded reason, preserving
diagnostics and command meanings computed before text or output was cut. Old records
without reasons stay unknown; folding never reclassifies truncated evidence.
Run summaries, problem wording, retention and recovery decisions belong to the caller.

`from any_agent.command import CommandReason, classify_command` gives the pure command
classifier: `classify_command(exit_code, output=None, *, signal=None)`.
Its closed reasons are `denied`, `crashed`, `missing_module`, `missing_tool`, `missing_file`, `network`,
`failed`, `ok`. A measured signal or negative exit wins; zero is ok despite diagnostic
words in successful output. Otherwise first diagnostic wins in the order above;
exit >= 128 needs signal words for a crash. Shell/env executable lookup and missing
Python modules identify missing tools; other ENOENT text identifies missing path
arguments. These are text heuristics, never authorization to retry. Unknown exit with
no diagnostic returns `None`. This classification describes one command; the run's
`classify` remains the vendor/supervisor outcome ladder.

All three harnesses provide output when their stream carries it: Codex
`aggregated_output`, Claude Bash `tool_result.content`, OpenCode shell `state.output`
or `state.error`. No harness promises every command has output. Claude does not report
a numeric successful command exit; its `is_error` becomes 1 on error, otherwise unknown.
OpenCode's extra provisional subcommand rows have no separate output; only the first
completed row gets the tool's output. Vendor selection (DeepSeek, Grok, ZAI) uses the
same OpenCode stream parser.

Per-run usage already shares `Summary.usage()` (`input`, `cached`, `output`, `requests`,
`cumulative`, `incomplete`) and `Summary.res["turns"]` across all three harnesses.
Turns count Claude's `num_turns`, Codex's completed turns, or OpenCode's token-bearing
steps; these units differ. Unreported counts remain unknown. A killed Claude run can
retain per-message token usage without a result/turn count; a killed Codex run can
retain rollout usage without a completed turn. OpenCode needs a token-bearing
`step_finish` to report counts; no provider's missing counts are estimated.

`any_agent.testing.FakeRun(outcome, refs=())` substitutes for the four-positional-
argument `run(harness, spec, timeout, hooks)` call. Supply an explicit outcome.worker;
the fake calls started, delivers refs, then returns that same raw outcome. It records
calls and refuses a second invocation. Registration refusal propagates before refs
or a return. Consumer tests call the same decode_answer afterward, using raw text
fixtures rather than a fabricated validated answer. The fake supplies no optional
observers, process state, timing, drainage or descendant-stop proof; it accepts
`stop=` like `run` and never asks it.

Ref callbacks must be bounded and nonraising: they run in the real output pump,
where an exception can terminate that thread. Pump joins do not guarantee complete
drainage. Keep accepted registration facts on postpermit uncertainty. Factory-owned
publication/reconciliation and custody remain outside this package. For a surviving
attempt process, explicitly use RunHooks(unattended=False): True watches its parent
and stops work when that parent changes, including coordinator death.

## Vendor telemetry (0.27.0)

```python
from any_agent import quota_windows, rollout_turns, sum_usage

turns = rollout_turns(transcript_path)
total = sum_usage(turn.usage for turn in turns)
latest_quota = max(quota_windows(transcript_path), key=lambda reading: reading.at, default=None)
```

`rollout_turns(path: Path) -> tuple[RolloutTurn, ...]` reads Codex `token_count`
records, nested under `event_msg` or at the top level. Each typed turn holds `at`
(epoch seconds), `usage: Usage` (input includes cached input, output includes
reasoning), `model` from its own preceding `turn_context`, `duration` and
`incomplete`. These are model requests, not user turns. Duration is the positive
interval since the previous valid usage report, in seconds; the first report and
nonpositive intervals have None. It includes idle/tool time and is not inference
latency. Repeated running totals count once; records without totals are distinct.
Missing, negative, boolean or noninteger token counts remain None. Missing core
input/cached/output counts set incomplete; missing reasoning alone does not.
This reports completed request evidence, not an estimate for a request in flight.

`quota_windows(source: Path | Iterable[Json]) -> tuple[QuotaReading, ...]` reads
Codex primary/secondary quota windows from a file's last 262144 bytes or decoded
events. Each reading holds `at`, `windows` and vendor `reached`; each window holds
`name`, `used_percent`, `window_minutes` and optional `resets_at` (epoch seconds).
Percent must be finite and nonnegative (values above 100 are preserved), minutes
positive whole integers representable as finite floats, and reset timestamps
finite or None. Invalid windows are omitted independently; reports without valid
windows are omitted. Reports stay in file/input order: choose the newest by event
time, not filename or mtime. Labels and file discovery belong to the caller.

Both readers ignore malformed/nonobject records and torn final lines; timestamps
require a timezone offset. Missing/unreadable files raise OSError for the caller
to handle. They perform no network, home-directory or account discovery.
Golden shapes come from delegate's `python/tests/test_quota.py` and
`python/tests/rebuild/console_cases.py`, not authenticated telemetry captures.

`sum_usage(usages: Iterable[Usage | None]) -> Usage` sums independent attempts
field by field. A field is None if any attempt lacks it; an empty series is
unknown. Cumulative thread totals are not summed. Explicit incomplete runs retain
their reported counts as lower bounds with incomplete=True; a missing attempt
also sets True. Otherwise unknown completeness stays None and all-False stays
False. `Summary.usage()` preserves an incomplete marker even without counts.
Persist that marker per attempt when projecting records for later aggregation.

## PI JSON harness (0.26.0)

`PiHarness(env=environment)` implements the same Harness protocol for PI 1.12.0.
Pass `access_policy=PiAccess()` in LaunchInputs to explicitly accept an unsandboxed
process. PI has **no built-in sandbox**: `supported()` returns False for constrained
lanes, and sandbox flags, read roots and other harness access policies are refused.
The default launch refuses without PiAccess. Tool allowlists and project trust
provide no filesystem, network or process isolation; read-only tools can still read
any file the process can access. Secret observation cannot prevent or undo reads.

The invocation uses `pi --mode json -p`, stdin for the prompt, explicit
`--no-approve` (or `PiAccess(trust_project=True)` → `--approve`), and disables
extensions, MCP, skills, prompt templates and themes. `write=False` selects
`read,grep,find,ls`; `write=True` selects `read,bash,edit,write,grep,find,ls`.
`resume` emits `--session <ref>`; `session` fixes a new ID with `--session-id`.
Model, thinking effort and appended system instructions use PI's native flags.
Sealed launches and native schema enforcement are unsupported.

Completed assistant `message_end` records supply text, thinking, model and usage;
streaming updates and repeated usage in `turn_end` are not counted. Input includes
fresh input plus cache reads and writes; cached and cache_write remain separate.
Raw usage including provider cost is retained in evidence steps and summary steps.
`Summary.cost` sums `usage.cost.total` over completed assistant messages and compaction summaries
(`compaction_end.result.usage`, kept as a step marked `compaction`); None when no step carried a cost.
Usage on tool-result messages is not counted. A `compaction_end` with a result and `aborted` false adds one to
`ContextUsage.compactions` and emits the `ContextUsage` event; an aborted or failed one does not.
`auto_retry_start` emits `Reconnecting(n=attempt, of=maxAttempts, text=errorMessage)`. PI's other lifecycle events
(`compaction_start`, `queue_update`, `entry_appended`, `session_info_changed`, `thinking_level_changed`,
`summarization_retry_*`, `bash_execution_update`) are silent rather than `Unknown`.
`turn_end` counts turns; only successful `agent_settled` establishes `answered` and
`stands`. Aborted, interrupted or unsettled streams report incomplete usage.
`agent_end` alone is insufficient ([PI JSON reference](https://github.com/earendil-works/pi/blob/main/python/coding-agent/docs/json.md)).
Bash results preserve output for Timeline's command classification and output tails;
unreported exit/output remain None. Other tools retain their complete JSON arguments.

`transcript(ref)` locates native JSONL files under the injected
PI_CODING_AGENT_SESSION_DIR, PI_CODING_AGENT_DIR/sessions, or HOME/.pi/agent/sessions;
an explicit existing JSONL path also works. No authentication files are inspected.
`login_probe` returns `(None, "Cannot tell: ...")`: use provider readiness plus
`require_pin(HarnessPin("pi", "1.12.0"), exe, env)` and a cheap canary to establish
readiness. Launch queries `--version`; a session header's version is a storage
format version, never a CLI version. Deadlines are conservative initial values,
not measured authenticated performance.

The golden `pi_no_credentials.jsonl` is a real PI 1.8.0 tool-free gpt-4o-mini attempt:
stdout contained only the session header, stderr said `No API key found for openai.`,
and exit status was 1; PI 1.12.0 printed the same. `classify(..., harness="pi")` reads `No API key found for <provider>.`
as `logged_out` (a PI word in `classify.HARNESS_LOGIN`, not a vendor word). The successful `pi_session.jsonl` fixture uses documented
event shapes; it is not an authenticated capture. No working credentials were found
by readiness checks for OpenAI, Anthropic, OpenAI Codex or Google.

Release after coordinator review/gates with the immutable tag `any-agent-v0.28.0`.

## Single-attempt finalization and readiness (0.28.0)

```python
from any_agent import finish_attempt, readiness, run

ready = readiness.readiness(harness, environment, model=model)
# ready.state: ready | unverified | not_ready; inspect reason, stage and login.state.
result = finish_attempt(
    harness,
    lambda: run(harness, build_spec(), timeout, hooks, live=sink, policy=guard),
    environment,
    answer=lambda: sink.final_text,
    persist=save_attempt,
)
```

`finish_attempt(harness, execute, env, *, answer=None, persist=None) -> AttemptResult`
calls execute once (include launch setup there), exports/locates the transcript,
attempts cleanup, then calls persist once. Pass the launch environment used for
transcript export. The result keeps `raw`, `summary`, `outcome`, `transcript` and
all staged `AttemptProblem(stage, error)` records with original exceptions.
Inspect problems even when outcome.state is done. A persistence failure is returned
as a problem; it is never retried, and an uncertain write must be reconciled by
the app. The persistence callback sees cleanup problems, but cannot see its own
subsequent failure. Callback bodies own serialization of exceptions and registry
schema. Registration/ref/stop persistence still uses RunHooks inside execute.

`attempt_outcome(raw) -> AttemptOutcome` applies the shared classifier to measured
supervisor facts, including network/secret/watchdog and the answer-grace `stands`
exception. Its state is done, failed, stopped or interrupted; reason, detail and
the original classification are retained. Execution classification is independent
of answer validity and workflow acceptance. A returned failed run stays failed,
even if it contains a partial answer or transcript export later fails.

When summary construction raises, `answer()` supplies an independently observed
final message, preserving it alongside a typed execute problem. Never supply
the last commentary message or unvalidated stream tail. An app policy that
disallows preserving an answer should return an empty string from this callback.
Without a final answer, an execution exception stays failed. Cleanup is attempted
even on BaseException. Cancellation/exit is persisted as interrupted, then the
original exception is re-raised; multiple interruption/finalization failures form
a BaseExceptionGroup. Fallback, quota, role policy, stop reconciliation and final
registry publication remain with the app.

`readiness.readiness(harness, env, *, model="", pin=None, timeout=5) -> Readiness`
finds the executable, queries its version and probes login without a model call.
Use the same injected environment for the harness and this call. `login.state`
is ok, unverified or not_ready, regardless of diagnostic wording. Unverified is
never implicitly admitted: callers may admit PI with a visible warning while
requiring verified login for other harnesses. This API performs the harness's
existing login probe; it does not establish an authenticated canary.

PI requires the documented 1.12.0 exact pin by default; pass a HarnessPin to name
another verified contract. A pin's kind must match. Other CLIs report version
evidence without claiming compatibility unless given a pin; a missing report
is None. OpenCode also requires its sandbox and vendor preflight, and free
profiles require the exact zero-price model check. PI readiness does not claim
sandbox support; launching it still requires explicit PiAccess. A not_ready
result identifies the failed stage and reason. Unexpected programming errors
propagate. Tests use local fake executables and sanitized stream shapes only.

## Semantic Codex launch (0.4.0 API cut)

Fresh and resumed nonsealed launches both use declared LaunchInputs choices:

```python
harness = CodexHarness()
spec = harness.launch_spec(
    LaunchInputs(
        exe="/path/to/codex",
        cwd="/worktree",
        model="chosen-model",
        effort="high",
        sandbox="workspace-write",
        prompt="plan the task",
        env=credential_environment,
        schema="/artifacts/plan-schema.json",
        out_file="/artifacts/answer.txt",
    )
)
```

The harness builds `exec` or explicit `exec resume`; callers do not build vendor
argv. Model uses -m, effort a quoted config string. Fresh sandbox uses -s; resume
uses its supported sandbox_mode config. Cwd, environment and prompt remain the
LaunchSpec process context/stdin. Existing access/isolation lists are passed in
both modes without redesigning those grant capabilities.

Empty model, effort or sandbox omits that choice and leaves native configuration
in effect; no safe default is invented. Factory admission must require its chosen
values. Empty schema/output paths omit those flags; without an output file the
existing summary uses stream evidence. Nonsealed executable/cwd must be nonblank,
and an explicitly empty resume session refuses instead of starting fresh.

LaunchInputs.cli and arbitrary full-command replacement are removed. Old nonsealed
skip-Git extraction is also removed; no replacement skip flag was added. Existing
sealed completion retains its own skip-Git behavior and ignores nonsealed choices
as before. This is an opt-in pre-1.0 breaking release; previous tags are immutable.

## Harness release evidence

`readiness(harness, env, fetch=fetch_latest)` retains its installed `version` string and adds
`harness_version: HarnessVersion | None` with `installed`, `latest`, `behind`, `upgrade`, and optional `pinned` (default None).
`harness_version(kind, installed, latest)` supplies pure version evidence and pin-aware advice; `check_version(kind, installed, env, *, fetch=,
now=, ttl=3600, timeout=1)` owns `$XDG_CACHE_HOME/any-agent/<kind>-version.json` (fallback `~/.cache/any-agent`).
Offline misses are cached too. Missing curl, offline, malformed metadata and cache I/O failures cannot change readiness.
Exact pins still fail on drift. A cold check adds at most about one second per harness; cached evidence lasts one hour.
Grok and ZAI profiles report the OpenCode release and share that cache.

PI is pinned by any-agent to 1.12.0; a newer pi fails readiness. Its `pinned` field names the readiness pin,
`latest` remains upstream evidence, and `behind` is always False: latest is not its target. Compare `installed` with
`pinned` for drift, including a newer installation; readiness rejects it. `pi update` is the native upgrade hint;
it can install a newer release, which still needs adapter verification before moving the exact pin.
Unpinned CLIs retain numeric `behind` comparisons and their native upgrade commands. Existing four-field keyword
construction of `HarnessVersion` remains valid; `dataclasses.asdict()` includes the new `pinned` key.

| CLI | read-only latest source | upgrade command |
|---|---|---|
| codex | [npm @openai/codex](https://registry.npmjs.org/@openai/codex/latest) | `codex update` |
| claude | [native release check](https://downloads.claude.ai/claude-code-releases/latest) | `claude update` |
| opencode | [npm opencode-ai](https://registry.npmjs.org/opencode-ai/latest) | `opencode upgrade` |
| pi | [npm @earendil-works/pi-coding-agent](https://registry.npmjs.org/@earendil-works/pi-coding-agent/latest) | `pi update` |

Commands checked 2026-12-12 through local `--help` and update/upgrade subcommand help: Codex 0.177.3, Claude 2.1.345,
OpenCode 1.19.4, PI 1.8.0. No updater was executed. Claude's `update` installs too, so the check reads the public release
feed used by its [native installer](https://claude.ai/install.sh). CLI-native commands may direct package-manager installs
to their owning manager. PI's upgrade hint uses its own updater; do not manage it through mise, which blocks `pi update`.
`version.PI_PIN` supplies readiness and advisory pin evidence. Re-probe and re-verify before moving an exact pin.

PI 1.8.0 → 1.10.0 assessment (2026-12-14): read the installed `@earendil-works/pi-coding-agent` changelog for
1.9.0, 1.9.1 and 1.10.0, CLI argument parser, JSON serializer, print mode and session manager.
Model ranking affects fuzzy selection; explicit `m5/qwen4-oq4e` and `m5/qwen4-uncensored` IDs remain supported syntax.
The model system-prompt section and llama.cpp thinking fixes require no adapter change. Codemode pending namespaces
and MCP shutdown fixes do not affect this launch, which disables extensions and MCP. Completed `message_end` usage,
`agent_settled`, native launch flags and timestamp/ID JSONL paths still match the adapter. Keep an exact pin: this
assessment establishes no compatibility claim for future releases. `pi --version` reported 1.10.0. A live smoke through
the adapter using the existing configuration and `m5/qwen4-oq4e` completed in 6.67 seconds within a hard 120-second limit
(exit 0, reply `ok`). The JSON stream ended with `turn_end`, `agent_end`, `agent_settled`; the adapter emitted
`Started`, `Msg`, `Tokens`, `TurnDone` and recognized a settled answer. No tool events occurred.

PI 1.10.0 → 1.12.0 assessment (2026-12-27): read the `CHANGELOG.md` entries for 1.11.0 and 1.12.0 in the upstream
repository at 1.12.0 (a changelog reading, not a source diff). 1.11.0 adds classifier/image models, new models, billing
labels, `read` image result text, `@` and Unicode-space path handling and an Anthropic `schema_enforcement_failed` retry;
1.12.0 is a `semver` fix and a bash timeout message fix. Neither lists a change to JSON event shapes or CLI flags. An
installed 1.12.0 binary reproduced the no-credentials output (header only, `No API key found for openai.`, exit 1).
No authenticated 1.12.0 run was made. Keep an exact pin.

`classify(..., harness="codex") -> Outcome | UnsupportedModel | None` recognizes terminal model errors before generic 4xx.
`UnsupportedModel(reason="model_unsupported", detail, source, harness, upgrade)` retains the error and adds
`model unsupported: upgrade <harness> (<command>)`. Authentication, quota and supervisor facts keep priority.
PI uses `pi update` and appends `pinned by any-agent 1.12.0; a newer pi fails readiness`.
`finish_attempt` and `canary` supply the harness kind. Advice does not assert the model exists or the account has access.
No automatic upgrade or new MCP tool.

Live evidence: in `/tmp`, `codex exec --skip-git-repo-check --ignore-user-config --ignore-rules --ephemeral --json
--sandbox read-only -m gpt-9-nonexistent 'Reply OK only.'` exited 1 with `error` and `turn.failed` events saying
`The 'gpt-9-nonexistent' model is not supported when using Codex with a ChatGPT account.` Captured events:
`python/tests/fixtures/codex_unsupported_model.jsonl`. Its earlier `Model metadata ... not found. Defaulting to fallback metadata`
warning is excluded. OpenCode's equivalent `run --pure --format json -m opencode/gpt-9-nonexistent` probe returned only
`UnknownError: Unexpected server error. Check server logs for details.`; no model-specific live evidence. Claude and PI
model-error wording is unverified; their patterns and `model_not_found` coverage are synthetic, not captured goldens.
Claude was not invoked for a model request.

