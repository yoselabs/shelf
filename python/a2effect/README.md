# a2effect

Typed-error foundation for Python frameworks. Pydantic-only, no framework
dependency. Inspired by Effect-TS but adapted for Python's type system
(no HKTs, no monads — `Annotated` metadata + `isinstance` dispatch + lint).

## Quickstart

### 1. Subclass `AppError`

```python
from a2effect import AppError

class NotFound(AppError):
    kind = "input"
    code = "not_found"
    http_status = 404
    cli_exit_code = 2
    hint = "verify the id is correct"

class UpstreamUnavailable(AppError):
    kind = "infra"
    code = "upstream_unavailable"
    retryable = True
```

Every concrete class declares a `kind` and a `code` in its own body; a class
missing either fails at definition. `code` is snake_case and names what went
wrong — it is what a caller branches on. An intermediate base opts out with
`class MyAppError(AppError, abstract=True)` and cannot be raised.
`a2effect.codes(MyAppError)` returns `{code: class}` for the whole hierarchy and
raises on a duplicate — a catalogue test and a client rehydrating an envelope
back into its class both use it.

Kinds are `input | auth | policy | infra | bug`. Per-class
`http_status` / `cli_exit_code` ClassVars override the kind defaults
(400/401/403/503/500 and sysexits.h 2/77/77/75/70). `http_status` is resolved at
class definition (every concrete class has one; a value outside 400-599 is a
`TypeError`), so `version_conflict` is `kind="policy"; http_status = 409` and
`not_found` is `kind="input"; http_status = 404`, with no adapter table.

### 2. Annotate the tool's return

```python
from typing import Annotated
from a2effect import Raises

async def fetch(id: str) -> Annotated[Memory, Raises(NotFound, UpstreamUnavailable)]:
    row = await db.get(id)
    if row is None:
        raise NotFound(f"memory id {id!r} does not exist")
    return Memory.model_validate(row)
```

Multiple `Raises(...)` markers in one `Annotated[...]` flatten
additively. `Raises.flatten_from_annotation(fn)` reads them via
`get_type_hints(include_extras=True)`.

### 3. Register an enricher (when integrating with a2kit)

```python
import asyncpg
import a2kit

router = MyRouter()
app = a2kit.App("myapp")

@router.enricher
def pg_enricher(exc: asyncpg.PostgresError) -> UpstreamUnavailable | None:
    # Narrow form: framework dispatches only on isinstance(exc, asyncpg.PostgresError)
    return UpstreamUnavailable(str(exc))

app.add_router(router)
```

The first parameter's annotation chooses the dispatch shape: bare
`Exception` / `BaseException` is wide (called on every raise); a
specific type is narrow (called only on `isinstance`). Return type is
`AppError | None`; the runtime validates and raises `TypeError` if a
non-`AppError` is returned.

### 4. Run contract tests

```python
# python/tests/test_contract.py
from a2effect.testing import contract_tests

import myapp

tests = contract_tests(myapp.build())

def test_envelope_round_trip(): tests["envelope_round_trip"]()
def test_dead_enricher_detection(): tests["dead_enricher"]()
def test_surface_parity(): tests["surface_parity"]()
```

`contract_tests(app)` parametrises across every tool × every Raises
member to assert: envelopes round-trip identically across MCP/HTTP/CLI,
every registered enricher is reachable from some tool's declared raise
set, and the three surfaces agree on the envelope shape.

### 5. Assert on a refusal

```python
from a2effect.testing import assert_refused, envelope_of

envelope_of(result)               # an MCP result, an HTTP body, its JSON text, or the envelope
assert_refused(result, "not_found")   # returns the envelope; None means the call succeeded
```

`a2effect.testing.steps` ships the Gherkin step `the call is refused with "{code}"` (the
`testing` extra brings pytest-bdd). It reads an `outcome` fixture the suite provides: any object
whose `error` holds the last refusal's envelope and whose `last` the last result.

### 6. Return a refusal instead of raising it

```python
from a2effect import Refused, exit_code, refusal_of

outcome = refusal_of(lambda: release(slot), NotReleased)   # T | Refused[NotReleased]; other errors still raise
match outcome:
    case Refused(error=NotReleased()):
        print(outcome.code, outcome.hint)
raise SystemExit(exit_code(outcome))    # 0 for a result, the error's cli_exit_code (else 1) for a Refused
```

`Refused(error)` is a frozen value carrying the same `AppError` (`code`, `hint`, `retryable`,
`exit_code`, `envelope()`); `raise_it()` raises it again for a boundary that wants an exception.
`refusal_of_async` awaits instead. `Outcome[T, E]` is the alias `T | Refused[E]`.

`a2effect.testing.assert_explained(Root, explanations)` fails unless every concrete error under
`Root` has a non-empty `hint` or an `explanations[code]` entry (an adapter's text), and unless every
entry names a real code, so a missing or stale explanation fails a test.

## What you get on the wire

The envelope (v2) is `{code, message, hint, retryable, details,
envelope_version: "2"}`. The class name, the kind and the chained cause stay
server-side: the kind picks HTTP status and exit code, the cause is for the log.

| Surface | Success | Error |
|---|---|---|
| MCP | `content[0].text = json.dumps(model_dump)`, `isError=false` | `content[0].text = prose`, `structuredContent={"error": <envelope>}`, `isError=true` |
| HTTP | `200 + JSON body` | status from kind map (or per-class override), body `{"error": <envelope>}` |
| CLI | stdout = formatted, exit 0 | stderr = prose, exit = `cli_exit_code` (default by kind) |

Prose format: `<KindLabel> (<Type>): <message>\n\nHint: <hint>`. The
`Hint:` block is omitted when `hint` is None.

## Lint rules

```bash
python -m a2effect.lint <your-src>
```

Three rules ship as Python entry points under the `a2lint.rules` group:

- `A2K-RAISES-CLOSURE` (error) — every `raise X(...)` in a tool body
  must be declared in `Raises(...)`, caught and re-raised as something
  declared, or covered by an enricher.
- `A2K-RAISES-UNCOVERED` (warning) — a known-throwing function (per
  `raises_registry` built-in stubs for httpx/asyncpg/redis/sqlalchemy/
  fastapi, or your `[tool.a2effect.raises_registry]` extension) is
  called in a tool body but its raise set isn't covered.
- `A2K-RAISES-NOT-TYPED` (error) — `Raises(...)` contains a class that
  isn't an `AppError` subclass.

## Why no Result monad?

Effect-TS's mechanism leans on HKTs and a fiber runtime. Python has
neither, and `Result[T, E]`-style returns make every call site
ceremonial. The Python-native answer: declare the failure vocabulary in
metadata, dispatch via `isinstance`, and lint the closure. You get
Effect's *guarantee* (no error escapes undeclared) without its
*mechanism* (HKTs, monads).

See `docs/adr/0021-typed-error-foundation.md` in the parent a2kit repo
for the full design rationale.
