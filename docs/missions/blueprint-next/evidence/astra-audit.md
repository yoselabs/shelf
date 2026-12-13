# Blueprint next — design and experience audit

**Verdict: 0.43.7 is a capable standards checker with a partial installer. It is not ready to be the owner's upgrade-and-run product.**

The strongest evidence is a2kay. Upgrading preserved all 130 checkpoint verdicts, yet required 49 pin replacements, 62 seconds of locking, environment intervention and an unverified application upgrade. The experiment encountered no new failing checkpoint, so it never exercised remediation. [Upgrade experiment](file:///private/tmp/claude-501/s/934900331124/scratchpad/xrepo/a2kay-upgrade.md)

The convergence epic's supplied figure of **0/6 consumers current on December 9** is the product metric to improve. Checkpoint count is a poor substitute.

## 1. Readiness

| Capability | Verdict | Why it fails today | Cheapest decisive experiment |
|---|---|---|---|
| Upgrade and run | **NOT READY** | `init` normalizes root `pyproject.toml`, missing a2kay's `backend/` manifest. `plan` groups findings without executing a migration. No upgrade verb. [init.py](packages/blueprint/src/blueprint/init.py) · [CLI](packages/blueprint/src/blueprint/__main__.py) | Replay a2kay and ogy from their measured pins with one target-version invocation. Plant a stale recipe and renamed dependency. Require zero manual edits, green gates and an empty second diff. |
| Footprint reduction | **NOT READY** | Seven identical agent docs cost 450 lines per rendering repo. Only two files are universally identical. No file becomes identical through repo-name substitution. [Comparison](file:///private/tmp/claude-501/s/934900331124/scratchpad/xrepo/comparison.md) | Remove the seven copies in a scratch consumer, preserve agent discovery and offline access, measure tracked files and lines before/after. |
| Preset/bundle | **NOT READY** | The current preset compares local TOML fields. Its Ruff reader does not resolve inherited configuration. A shared base would invalidate its evidence. [preset.py](packages/blueprint/src/blueprint/preset.py) | Move Ruff defaults into one pinned base. Compare effective settings, diagnostics, formatting and editor discovery against the current copy. Plant a weakened rule. |
| Customization taxonomy | **NOT READY** | Waivers, dated overrides, ADR-backed overrides, plugin switches and profile facts overlap. A valid unscoped override can turn `NOT_CHECKED` into passing. [runner.py](packages/blueprint/src/blueprint/runner.py) · [plugins.py](packages/blueprint/src/blueprint/plugins.py) | Classify all eight supplied a2kay/ogy exceptions. Require an explicit disposition for each, preserve project scope, and test expired, missing-ADR and unchecked cases. |
| Feedback loop | **NOT READY** | Survey and relay capture friction, but delivery back to the affected consumer depends on people. The relay prints a block. [relay.py](packages/blueprint/src/blueprint/relay.py) · [skill §5–6](skills/blueprint/SKILL.md) | Take one ogy gap through intake, regression test, release and consumer retry. Require traceability to the removed exception. |
| Plugin-repo shape | **UNTESTED** | The stale detection result cannot establish current support. Blueprint's own plugin mechanism groups checkpoints. It does not establish Claude plugin repository support. [profile.py](packages/blueprint/src/blueprint/profile.py) · [plugin mission](docs/missions/blueprint-plugins/proposal.md) | Audit current delegate and a minimal Markdown-plus-console fixture. Compare detected facts, expected checks and rendered outputs. Plant one broken plugin artifact. |
| Config location | **NOT READY** | Three locations are read. Only root fails the location check. The skill and templates still prescribe the legacy docs path. [config.py](packages/blueprint/src/blueprint/config.py) · [layout check](packages/blueprint/src/blueprint/concerns/layout/blueprint_toml.py) · [template](packages/any-knowledge/src/any_knowledge/templates/agents/constitution.md) | Exercise root, docs, `.config`, duplicate and malformed fixtures. Require lossless migration or an explicit conflict, then search rendered guidance for stale paths. |
| Mise trust / fresh clone | **NOT READY** | The shim can prevent even the initial uv invocation. The audit clone already attempts trust, installation and sync, but its successful end-to-end execution remains unverified. [clone implementation](packages/blueprint/src/blueprint/concerns/gate/gate_clone.py) | Start with standalone uv and an empty cache. Time every bootstrap stage through local `just check`. Repeat with untrusted config and missing tools. |

**What is ready to reuse:** manifest detection, project-scoped findings, checkpoint version hashes, structured plans, rename/removal data, deterministic rendering and expiry notices. Keep these building blocks. [plan.py](packages/blueprint/src/blueprint/plan.py) · [shelf_sources.toml](packages/blueprint/src/blueprint/shelf_sources.toml) · [render.py](packages/blueprint/src/blueprint/render.py) · [runner.py](packages/blueprint/src/blueprint/runner.py)

## 2. Blueprint next in five lines

1. One explicit upgrade invocation through uvx selects the newest reviewed Blueprint release and discovers the consumer's actual installed state.
2. Blueprint owns the standard, tool versions, migration knowledge, generated configuration and verification.
3. Consumers own their application, durable repository facts and individually justified, expiring exceptions.
4. An authorized upgrade applies deterministic repairs, preserves local work, verifies the local gate and becomes a no-op on repetition.
5. Every unresolved standard deficiency has a traceable route from consumer evidence through a shelf release back to that consumer.

## 3. Architecture decisions

| Option | Verdict | Reason |
|---|---|---|
| Keep copying presets and improve drift checks | **Reject as the destination** | Every consumer remains responsible for integrating every improvement. ADR 0004 explicitly accepts that drift. |
| Universal inherited configuration | **Reject** | Tool resolution and merge semantics differ. Blueprint would need an independently verified implementation for each tool. |
| Versioned, hash-verified resources shipped inside Blueprint | **Adopt experimentally** | One release can carry the standard and its expected digests. Materialize stable local paths where necessary. A separate downloaded bundle adds another version and failure boundary without demonstrated need. |
| Generate every config into ignored storage | **Reject** | Fresh-clone discovery, editor behavior, hooks and the gate itself must work before generated state exists. Prove each removal individually. |
| Retain thin tracked entrypoints, locks and genuine deltas | **Adopt** | Keeps discovery and reproducibility while allowing Blueprint to absorb standard policy. |
| Replace all tool installation with uvx immediately | **Reject** | There is no demonstrated installation path for the complete existing native tool inventory. ADR 0024 currently assigns that responsibility to mise. |
| Separate Blueprint from the application's shelf snapshot | **Defer pending experiment** | Attractive because upgrades currently move runtime libraries too. Mixed shelf sources have resolver constraints. Test an isolated uvx engine against an unchanged application lock before promising independent upgrades. [shelf_sources.py](packages/blueprint/src/blueprint/shelf_sources.py) |

**Native inheritance has narrower support than the earlier proposal implies.**

- **Ruff — verified.** `extend` inherits another configuration file. The documentation establishes file inheritance, without establishing direct resolution from an installed Python distribution. [Ruff configuration](https://docs.astral.sh/ruff/configuration/)
- **Biome — verified.** `extends` accepts relative paths and installed package specifiers. Lists combine and later scalar settings win. Use local paths for the uv-only pilot. [Biome configuration](https://biomejs.dev/reference/configuration/#extends)
- **Gitleaks — verified with restrictions.** `[extend].path` resolves relative to the invocation directory, cannot coexist with `useDefault`, and chaining has depth two. Blueprint's generic relative-path remediation deserves a regression test. [Gitleaks configuration](https://github.com/gitleaks/gitleaks#configuration) · [one_config.py](packages/blueprint/src/blueprint/concerns/layout/one_config.py)
- **Everything else — unverified.** Keep existing configuration until the pinned tool, editor and gate demonstrate equivalent behavior.

**Ownership rule:** durable shape describes a positive fact, such as ogy's `ui` module, a stack contract, application paths or a genuine `[agents]` value. A Blueprint deficiency requires a scoped exception with reason, original date, expiry, responsible party and shelf issue. Preserve the existing 90-day waiver ceiling. Ordinary consumer defects remain failures.

Reject automatic conversion of every existing override into durable shape. A missing dependency capability needs upstream work. A stale reason needs correction. A layout exception needs evidence that the layout is legitimate. [waivers.py](packages/blueprint/src/blueprint/waivers.py) · [ADR 0026](docs/adr/0026-checkpoints-follow-facts.md)

## 4. Roadmap

Each numbered slice should be independently reviewable, with failing scenarios written first. Targets below are proposed acceptance criteria.

### Phase 1 — Establish trustworthy state and bootstrap

**1.1 — Make migration safe.** Read the actual resolved engine version, source tag, stack roots, current configuration, generated output and applicable checkpoints. Compare managed bytes against the previous release's expected output.

Acceptance: recognize all four measured repositories, including delegate's non-Blueprint tag. Modified managed files, missing resources and conflicting state produce zero destructive writes.

**1.2 — Canonicalize configuration.** Move to `.config/blueprint.toml` in the migration, update the skill and upstream templates, and eliminate legacy instructions.

Acceptance: all five location fixtures pass, one canonical state file remains, second execution changes nothing. Existing ADR 0035 supports this directly.

**1.3 — Prove bootstrap.** Make the target engine runnable through standalone uvx before consumer environment setup. Report trust, install, sync and gate timings separately.

Acceptance: an untrusted clone receives an actionable diagnosis before mutation. An authorized cold-clone run completes `just check` within its measured budget. Every interrupted step identifies itself.

**Owner decision:** rewrite ADR 0024 before replacing mise installation. Under the uv/uvx-only constraint, unsupported native prerequisites must be reported honestly. Never silently grant trust or claim a complete bootstrap.

### Phase 2 — Deliver the upgrade operation

Depends on Phase 1.

**2.1 — One migration plan.** Extend the existing plan with concrete file changes, dependency changes, affected runtime packages, tool updates and decisions. Reuse rename/removal intelligence.

Acceptance: reproduce a2kay's 49 source changes without hand edits, detect ogy's removed dependency before locking, preserve unrelated configuration, and leave no ambiguous migration silently accepted.

**2.2 — Apply and verify.** Introduce one idempotent upgrade operation. Stage and validate changes before replacement, lock and sync through uv, render, rerun affected checks and execute local `just check`.

Acceptance: a2kay 0.43.4 and ogy 0.43.0 reach the target or identify a specific unresolved owner decision. Injected lock failure preserves the original files. A successful rerun writes zero files. Publish cold and warm timings separately.

**2.3 — Own tool currency.** Ship reviewed exact tool pins with the release. Assess intervening release notes centrally under [constitution XI](docs/constitution.md). Reject floating `latest` during ordinary gates.

Acceptance: installed versions match the release inventory, every held-back pin names its blocker and lifting condition, and a changed runtime dependency triggers application verification.

**Owner decision:** change ADR 0018 if the isolated-engine experiment replaces the single-snapshot rollout. Retain explicit owner decisions for consequential application migrations.

### Phase 3 — Reduce the consumer footprint

Depends on proven Phase 2 convergence.

**3.1 — Consolidate customization.** Represent durable differences as validated facts. Unify temporary suppression semantics and prevent unchecked findings from becoming passes.

Acceptance: classify all eight measured exceptions, reject expired or unjustified exemptions, validate durable decisions, and report a stale exemption after its underlying issue disappears.

**3.2 — Ship the shared-base pilot.** Start with Ruff and the seven identical docs. Keep an accessible tracked agent entrypoint. Generate ignored resources only after proving cold-start discovery.

Acceptance: remove at least seven tracked copies and 450 duplicated lines per participating rendering repo, with identical effective lint findings, working agent navigation and successful offline operation after bootstrap.

**3.3 — Shrink the gate.** Trial a thin root justfile backed by packaged resources. Preserve local recipes, declared modules, affected-test selection and drift detection.

Acceptance: identical reachable gate steps and planted-violation outcomes on shelf, a2kay and ogy. Report tracked file count, authored settings, generated bytes and lock bytes separately.

**Owner decisions:** rewrite [ADR 0004](docs/adr/0004-linters-are-a-config-preset.md) for shared preset ownership, [ADR 0029](docs/adr/0029-the-justfile-imports-blueprint-rendered-parts.md) before removing rendered parts, and ADRs 0018/0022/0026 where the unified exception contract changes their rules.

### Phase 4 — Close the consumer loop

Start evidence collection in Phase 1. Release acceptance depends on Phases 2–3.

**4.1 — Qualify delegate.** Establish the plugin repository's actual facts, add missing detection and require a passing and planted-failure fixture per new checkpoint.

**4.2 — Prove convergence.** Exercise the released artifact against all six consumers in the supplied epic. Extend existing local consumer smoke and corpus comparison. The current smoke collects tests without executing them and runs ordinary `check`. [consumer_smoke.py](tools/consumer_smoke/consumer_smoke.py)

Acceptance: six explicit adoption outcomes, zero unexplained laggards, at least one upstream fix verified back in its originating consumer. Target 6/6 current, with blocked consumers reported separately. No CI.

## 5. Feedback loop

1. **Capture.** Keep `survey.toml`, the skill's `blueprint lacks:` convention and the four existing friction classes. Validate survey answers and evidence automatically. [survey.toml](packages/blueprint/src/blueprint/survey.toml) · [relay.py](packages/blueprint/src/blueprint/relay.py)
2. **Identify.** Attach consumer, project, resolved version, checkpoint ID/version, minimal reproduction, expected outcome, actual outcome and manual effort. Preserve evidence of unsuccessful runs.
3. **Route.** Engine and template deficiencies become deduplicated shelf beads. Harness failures and agent mistakes go to their respective owners. Consumer defects stay local.
4. **Connect.** A temporary exception references its shelf bead. Relay includes the bead ID and expiry. A repeated observation updates the existing issue.
5. **Repair.** Require a failing reproduction, upstream fix, positive scenario and planted failure. Publish the first fixed release alongside the bead.
6. **Return.** On the consumer's next explicitly requested upgrade, identify fixed issues, evaluate the underlying checks without their exemptions, remove obsolete exceptions and verify the gate.
7. **Measure.** Record adoption or rejection through the existing RECEIVE verdict workflow. Track time to fix, time to adoption, repeat friction and exception age. [Agent loop](docs/agent-loop.md)

**Reject relay-only completion.** The shelf fix is delivered when released. The consumer problem is resolved when the originating repository verifies the fix.

## 6. Top five risks

| Rank | Risk | Required control |
|---|---|---|
| 1 | **Destructive migration.** Missing `any-knowledge` templates can produce an empty render set, making header-marked agent docs appear stale and eligible for deletion. | Fail before writes when template resources are unavailable. Compare previous managed content before replacement. [template.py](packages/blueprint/src/blueprint/template.py) · [agents_docs.py](packages/blueprint/src/blueprint/agents_docs.py) |
| 2 | **False green.** Blueprint gaps are excluded from exit status, and unscoped overrides can excuse unchecked outcomes. | Preserve raw verdicts and coverage of applicable capabilities independently from effective gate status. [runner.py](packages/blueprint/src/blueprint/runner.py) |
| 3 | **Application breakage hidden by tooling upgrades.** a2kay also moved any-agent, lean-wire and verbs. | Show the complete runtime delta and require application verification before declaring success. |
| 4 | **Bootstrap circularity.** An ignored configuration or untrusted installer can prevent the command responsible for preparing it from starting. | Standalone uvx entrypoint, explicit prerequisite diagnosis and a cold-clone acceptance scenario. |
| 5 | **Cosmetic footprint wins.** Delegate's mise metadata alone accounts for 3,566 of 4,041 measured lines. Deleting locks would flatter the metric while sacrificing reproducibility. | Separate authored policy, generated copies and lock metadata. Require behavioral equivalence for every removed file. |

**Recommendation:** authorize Phase 1 first. The first release worth calling Blueprint next should demonstrate one real upgrade, one repaired defect, one preserved customization and one empty rerun. Bundle distribution earns its place after that proof.

*Read-only audit. No files changed, repository bookkeeping or tracker commands executed, or experiments rerun. The epic figures and consumer measurements use the supplied evidence. Native inheritance claims were checked against the tools' own documentation. The earlier interrupted clean-clone runs remain unexplained.*