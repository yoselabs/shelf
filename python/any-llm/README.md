# any-llm

Stop caring which LLM provider is underneath. One async, structured completion
contract returning a rich `Completion` (text + token/cost/latency accounting),
with five shipped backends behind one interface. No dependency on any host
framework — backends **fail loud** with `AnyLLMError`; you translate it into your
own error type, or catch it to degrade, at your own seam.

```python
from any_llm import build_adapter

adapter = build_adapter("claude-code-cli", env=os.environ)   # the edge passes the environment; or -sdk / anthropic-api / openai-compatible
result = await adapter.complete(user="Summarize this.")
print(result.text, result.cost_usd, result.prompt_tokens)
```

## Backends

Base install needs only child-env (pure stdlib). Install `any-llm[agent]` for either CLI backend
(any-agent brings stream-proc). Without it, CLI adapters report unavailable and
completion fails with `hint="install any-llm[agent]"`. The default remains
`claude-code-cli`; consumers using it, including a2kay, must add the extra when upgrading.

- **`claude-code-cli`** *(`any-llm[agent]`)* — subscription-billed `claude -p --output-format json`.
  Scrubs `ANTHROPIC_API_KEY` from the child env and never passes `--bare`, so it
  cannot silently fall back to (and bill) the per-token API. Fails loud on a
  non-zero exit; never retries against the API. A **pure completion**: only your system and
  user text reach the model (system *replaces* the default coding prompt), with no host hooks,
  CLAUDE.md, memory, skills, plugins, MCP or tools, one turn, in an empty temp directory.
  Needs a Claude CLI with `--safe-mode` (checked on 2.1.296).
- **`codex-cli`** *(`any-llm[agent]`)* — CodexHarness with `codex exec --json`,
  a read-only sandbox, the user's Codex config and rules ignored, no session file, and a
  temporary answer file in an empty directory. CLI failures never fall back to the API.
- **`claude-code-sdk`** *(`any-llm[claude-code-sdk]`)* — the OAuth OS session via
  `claude-agent-sdk`. Single-turn pure completion; host CLAUDE.md / skills / MCP
  servers / subagents are all blocked so no personal context leaks in.
- **`anthropic-api`** *(`any-llm[anthropic]`)* — the per-token Messages API via the
  official async SDK, with prompt-cache breakpoints and cache-tier cost accounting.
  The SDK's own `max_retries` handles transient retry; exhaustion fails loud.
- **`openai-compatible`** *(`any-llm[openai]`)* — any `chat/completions` endpoint
  (OpenAI, Gemini-compat, Ollama/LiteLLM, a gateway). `cost_usd` is always `0.0`
  (unknown pricing is never guessed).

## The contract

```python
@dataclass(slots=True)
class Completion:
    text: str
    model: str
    prompt_tokens: int = 0
    completion_tokens: int = 0
    cost_usd: float = 0.0
    latency_ms: int = 0
    raw: dict | None = None

class LLMProvider(Protocol):
    name: str
    async def complete(
        self, *, user: str, system: tuple[str, ...] | str = (), model: str | None = None,
        max_tokens: int = 1024, temperature: float = 0.0, thinking_disabled: bool = True,
        parts: PromptParts | None = None,
    ) -> Completion: ...
    def available(self) -> bool: ...   # cheap probe — usable on this machine now?
```

`build_adapter(provider, config, *, env)` maps a provider name + options to a backend and
raises `AnyLLMError` if the provider is unknown or unavailable. *Where* the config
comes from (a file, env, a settings object) is the host's business.

## Cost guard (`any_llm.cost`)

Refuse expensive model spend *before* the call is issued. A `CostPolicy` is an
allowlist over `(provider, model-glob)` pairs keyed on `ProviderName`;
`with_cost_guard` wraps any provider so every `complete()` asserts the resolved
`(provider.name, model)` pair first — a denied pair raises `CostViolation` and no
network call happens. Because the guarded provider is the only handle you hold,
there is no un-guarded completion path: billing a disallowed model by accident is
impossible, not merely discouraged.

```python
from any_llm import build_adapter, with_cost_guard

provider = with_cost_guard(build_adapter("anthropic-api"))   # DEFAULT_COST_POLICY
await provider.complete(user="hi", model="claude-haiku-4-5")   # ok — Haiku is cheap
await provider.complete(user="hi", model="claude-sonnet-4-6")  # raises CostViolation
```

The default policy encodes *"expensive models only via subscription, never
metered"*: the subscription backends (`claude-code-cli` / `-sdk` / `codex-cli`) allow any model,
metered `anthropic-api` allows Haiku-class only, `openai-compatible` a conservative
cheap allowlist, and any pair not in the table is denied (opt in deliberately).
Pass your own `CostPolicy` to change the rules; the guard raises `CostViolation`,
which the host translates at its own seam if it wants a domain error.

## Migrating v0.1 → v0.2 (breaking)

v0.2.0 evolved the contract to a superset (ADR 0007, the *monotonicity
test*): it only expands exposure and removes nothing. `anyllm-v0.1.0` stays
tagged — upgrade when you're ready.

| v0.1 | v0.2 |
|---|---|
| `LLMAdapter` | `LLMProvider` |
| `text = adapter.complete("prompt")` (sync, `-> str`) | `result = await adapter.complete(user="prompt")` (async, `-> Completion`); read `result.text` |
| provider failure raises `AnyLLMError` | unchanged — still fail-loud (`retryable`/`hint` preserved) |
| `anthropic-api` pulled `httpx` | now `any-llm[anthropic]` (official SDK); the base stays dependency-free (CLI backends now need `any-llm[agent]`) |

New in v0.2: token/cost/latency on every result, prompt-cache breakpoints
(`PromptParts`), and two more backends (`claude-code-sdk`, `openai-compatible`).

## Testing helpers

`any_llm.testing.hermetic_llm_env(monkeypatch, extra_env=())` removes the provider variables
(`SCRUBBED_ENV`, plus a consumer's own key names) and reports the Claude Code CLI and SDK
backends unavailable, so a test sees no LLM it did not configure. A test that wants one sets
its own variable or patches `available` after it. It does not cover an adapter added later
with its own probe; add it there.

CLI accounting comes from the harness summary. `model` echoes the requested model
(or an empty string when omitted): summaries do not report a resolved model.
Codex supplies tokens but no price (`cost_usd=0.0` means unknown). Latency is
measured around supervision. CLI adapters do not expose max_tokens, temperature,
or thinking_disabled controls; prompt parts are flattened.
