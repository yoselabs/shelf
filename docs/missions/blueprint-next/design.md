# blueprint next: design verdicts

Source: Astra audit, [evidence/astra-audit.md](evidence/astra-audit.md). Claims marked unverified were not checked against tool docs.

## Readiness

| capability | verdict | why | cheapest decisive experiment |
|---|---|---|---|
| upgrade and run | not ready | `init` normalizes only the root `pyproject.toml` (a2kay's is `backend/`); `plan` groups findings, no migration | replay a2kay and ogy from their pins with one invocation; zero manual edits, empty second diff |
| footprint reduction | not ready | 7 identical docs cost 450 lines per repo; no file is identical modulo name | remove the 7 copies in a scratch consumer, keep agent discovery, measure |
| preset or bundle | not ready | `preset.py` reads local TOML fields, not inherited ruff | pin one ruff base, compare effective settings, plant a weakened rule |
| customization taxonomy | not ready | waivers, overrides, ADR overrides, plugin switches overlap; unscoped override can excuse NOT_CHECKED | classify the 8 measured exceptions |
| feedback loop | not ready | relay prints a block; delivery depends on people | take one ogy gap through intake, test, release, retry |
| plugin-repo shape | untested | the stale checkout result proves nothing | audit current delegate from `origin/main` |
| config location | not ready | three locations read, only root fails; skill and templates prescribe the old path | five fixtures |
| fresh clone and mise trust | not ready | mise untrusted blocks any command that calls mise | cold-clone timing with uv only |

## Options

| option | verdict | reason |
|---|---|---|
| copy presets, improve drift checks | reject as destination | every consumer integrates every improvement; ADR 0004 accepts drift |
| universal inherited config | reject | merge semantics differ per tool |
| versioned hash-verified resources inside the blueprint release | adopt experimentally | one release carries standard and digests; a separate bundle adds a second version |
| generate every config into ignored storage | reject | fresh-clone discovery, editors, hooks need files before generation |
| thin tracked entrypoints, locks, genuine deltas | adopt | keeps discovery and reproducibility |
| replace all tool install with uvx now | reject | no demonstrated path for the native tool inventory (ADR 0024) |
| isolate the engine from the app's shelf snapshot | defer | resolver limits; test against an unchanged app lock |

Native inheritance verified: ruff `extend` (file path, not an installed distribution), biome `extends`, gitleaks `[extend].path`
(relative to invocation directory, no `useDefault`, depth two). Everything else unverified.

## Customization rule

Durable shape = a positive fact (ogy's `ui` module, a stack contract, an `[agents]` value). A blueprint deficiency = scoped
exception with reason, original date, expiry, responsible party and shelf bead; the 90-day waiver ceiling stays. A consumer's own
defect stays a failure. Never convert existing overrides to shape wholesale.

## Feedback loop

1. Capture: survey, `blueprint lacks:`, four friction classes; validate answers and evidence.
2. Identify: consumer, project, resolved version, checkpoint id and version, minimal reproduction, expected, actual, manual effort.
3. Route: engine and template deficiencies become deduplicated shelf beads; harness and agent mistakes go elsewhere.
4. Connect: a temporary exception names its bead and expiry; a repeat updates the bead.
5. Repair: failing reproduction, fix, positive scenario, planted failure; release with the bead.
6. Return: the consumer's next upgrade re-evaluates checks without the exemption and removes obsolete ones.
7. Measure: time to fix, time to adoption, repeat friction, exception age.

The shelf fix is delivered when released; the consumer problem is resolved when the originating repo verifies it.

## Risks

| rank | risk | control |
|---|---|---|
| 1 | destructive migration: missing any-knowledge templates make rendered docs look stale | fail before writes (`.1`) |
| 2 | false green: unscoped override excuses NOT_CHECKED | `.13` |
| 3 | app breakage hidden inside a tooling upgrade (a2kay also moved any-agent, lean-wire, verbs) | show runtime delta, verify app (`.6`) |
| 4 | bootstrap circularity | uvx entrypoint, cold-clone scenario (`.3`) |
| 5 | cosmetic footprint win: delegate's 3566 mise-lock lines dominate | count authored, generated and lock bytes apart (`.9`) |
