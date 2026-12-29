# any-route

**Stop hand-writing "which model, on which plan, runs this next?".** A catalogue names every model by a short alias and orders them
in three tiers; licenses are the plans and keys you pay for; `pick` answers with one (license, model, effort) or a time to wait.
Stdlib only, no I/O, no clock, no harness import: the caller reads its own configuration file, keeps its own launch rows and
supplies the time.

Default view: `routes_from(mapping)` checks a routes file, `closed(rows, now)` reads the launch rows, and
`pick(routes, tier, closed, now)` returns a `Pick` (license, model, effort) or a `Wait` (until, why).
Opt-ins: `Routes.step_down` for a lower tier after a long wait, `pick(spare_on=)` with `spare` for unused weekly quota,
`Catalog.override` and `routes.where` to add or drop models, `pick_model(routes, selector, closed, now)` for a model asked for
by name, `routes.for_project(path)` and `routes.route(name)` for a named route per project, `pace` to word a window for a display.

```python
import time, tomllib
from any_route import closed, pick, routes_from, Wait

routes = routes_from(tomllib.loads(text))  # the routes file below
shut = closed(rows, time.time())  # rows: one mapping per earlier launch, oldest first
choice = pick(routes, routes.tier_for("build"), shut, time.time())
if isinstance(choice, Wait):
    ...  # nothing is open before choice.until
else:
    launch(choice.license, choice.model.id, choice.effort)
```

## The routes file

Account names, personal limits, login folders and project roots belong in the caller's local configuration file, never in this
package; the names and paths below are made up. Every field is checked; an unknown one fails. Only `[[license]]` is required.

```toml
wait_under_s = 900        # the defaults, shown
max_wait_s = 21600
retry_unknown_s = 1800
step_down = false

[[license]]               # in order of preference
name = "claude-plan"
provider = "claude"
credits = false           # the default: no paid overage
parallel = 2
login_dir = "/srv/logins/claude-plan"

[[license]]
name = "codex-plan"
provider = "codex"

[[license]]
name = "claude-key"
provider = "claude"
kind = "api_key"
key_env = "ANTHROPIC_API_KEY"
budget_usd = 25
period_days = 30
only = ["haiku"]

[[license]]
name = "box"
provider = "pi"

[[models]]                # adds a model, or replaces the catalogued one of the same alias
alias = "local"
provider = "pi"
id = "box/some-model"
explicit = false          # the default, as are premium = false and note = ""

[tiers]                   # replaces whole tiers; may name an added alias
low = ["local", "luna", "haiku"]

[training]                # per provider: no, yes or unknown; what your own plan's terms say
pi = "no"
claude = "no"

[roles]                   # the caller's own role names, each to a tier
scout = "low"
build = "mid"
think = "high"

[route.work]              # a named route: some of the licenses, in its own order
licenses = ["claude-key", "claude-plan"]
allow_training = false    # the default: keep only providers whose training fact is "no"
step_down = false         # overrides the top-level value

[route.work.roles]        # overrides entries of [roles]
build = "high"

[route.work.tiers]        # replaces whole tiers for this route
high = ["opus", "fable"]

[route.play]
licenses = ["box", "codex-plan"]
allow_training = true

[[project]]               # the longest matching root decides
root = "/srv/repos/acme"
route = "work"

[[project]]
root = "/srv/repos/acme/vendor/toy"
route = "play"

[[project]]               # no route: every license, as without projects
root = "/srv/repos/notes"
```

## Rules

- **Tier order is the priority.** `Catalog.tiers` lists aliases in order; the first open model runs and the rest are the fallback
  inside the tier. A model runs on the licenses of its own provider, in the order the licenses are listed. `DEFAULT` carries the
  catalogue promoted from delegate: low = luna, haiku, deepseek, grok, glm; mid = sol, sonnet; high = sol, opus, astra, fable.
  An explicit-only model (pi) never runs by tier, only when named: `Catalog.resolve` takes an alias, a model id or
  `provider:model-id`. `Catalog.override(models=, tiers=, training=)` adds or replaces models by alias and replaces whole tiers
  (an empty list switches one off); unknown names fail. A machine's own models come in this way, from its routes file.
- **Roles are the caller's.** No role name is built in. `Routes.roles` maps a role to a tier and `tier_for(role, default="mid")`
  reads it. delegate: scout low, build mid, think high. yosefactory: shape, plan and review high, implement mid, reflect and
  summarize low.
- **Only typed evidence closes.** `closed` reads `exhaustion` of `window_exhausted`, `credit_exhausted`, `usage_credits` or
  `spent_usd`. A whole-plan window (`five_hour`, `seven_day`, `primary`, `secondary`), credit or budget closes the license; any other
  window closes that model alone, so Opus's own weekly cap leaves Fable and Sonnet open. A generic rate limit, a hang or a lost
  login closes nothing. Only a launch that finished reopens early. A reset nobody named is retried `retry_unknown_s` after the launch.
- **A reset is believed only within bounds.** The row's end is `at + seconds` (`now` when `at` is missing or later than `now`). A
  `resets_at` more than 8 days after it is cut to 8 days; one at or before it names no reset, so a loop cannot spin on a stale
  one. The test is against the row's end, not `now`: the same rows read later give the same times.
- **A license names things, it holds no secret and no path to run.** `key_env` is the NAME of an environment variable
  (`[A-Z_][A-Z0-9_]*`), never a value. `exe` is a bare program name: no `/` or `\`, no leading `-`, no space or control
  character. `login_dir` is an absolute path with no `..` part and no `~`, on a subscription license only; nothing is resolved or
  read. `License(...)` built directly is held to the same.
- **A named model runs as itself or waits.** `pick_model(routes, selector, closed, now)` resolves the selector as
  `Catalog.resolve` does and offers the model's own provider's licenses in order, `only` and `where` respected. The first open one
  is the `Pick`; its tier is the model's own, `""` with effort `""` for a model in no tier. It never runs as another model and
  never steps down: every license closed is a `Wait` for the soonest. No license able to run it is a `ValueError`. An
  explicit-only model is allowed here.
- **A route per project.** `[route.<name>]` lists licenses by name in its own order, with at most one subscription per provider
  (a second is a second account of the same plan). `routes.route(name)` is a `Routes` narrowed to it, with its tiers, roles and
  `step_down` applied, ready for `pick`, `pick_model` and `closed`. Unless the route sets `allow_training`, only providers whose
  training fact is "no" stay: state it in `[training]`, since most are "unknown". `routes.for_project(path)` compares paths
  only (resolve symlinks first) and the longest matching `[[project]]` root wins. With projects configured a path under none is a
  `ValueError`, so an unlisted repository never runs on a default; with none configured it returns the same `Routes`. Project
  roots, account names and personal limits are local configuration, never in this package.
- **Never a lower tier, unless asked.** `Routes.step_down` is off by default. With it on, a wait longer than `max_wait_s` tries the
  next tier down.
- **Wait rather than switch when the wait is short.** A first choice that reopens within `wait_under_s` yields `Wait`: a switch
  throws its warm prompt cache away.
- **Spare weekly quota.** `spare(used_percent, window_minutes, resets_at, now)` is true for a weekly window three quarters gone with
  usage a quarter or more behind. Name such licenses in `pick(spare_on=)` and mid work runs on their high models first.
- **Paid overage is off by default.** `License.credits` is False unless configured. The caller stops a launch that starts billing
  usage credits and writes a row with `exhaustion="usage_credits"`.
- **Limits are data here, enforced by the caller.** `License.parallel` (concurrent runs), `budget_usd` and `period_days` (api_key
  only) are validated and carried; a lease counts the slots and a spend ledger reports `spent_usd`.
- `routes.where(ready)` keeps the (license, model) pairs `ready(license, model)` accepts: drop what cannot launch now, or keep
  only providers whose training fact is "no" with `lambda _, m: routes.catalog.trains(m.provider) == "no"`.
- `Pick.effort` follows the tier it ran as (`TIER_EFFORT`: high, medium, low); `up(tier)` is one tier stronger.
- `pace(used_percent, window_minutes, resets_at, at, now)` names how a window is going (healthy, watch, will-run-out, exhausted
  now, gathering pace, stale, unknown) for a display.

Not [any-agent](../any-agent/README.md) (launches and classifies a run; its `Outcome.exhaustion` and `RateLimit` are what the rows
here are made from), not [any-budget](../any-budget/README.md) (judges spend against a ceiling), not
[any-llm](../any-llm/README.md)'s cost guard.
