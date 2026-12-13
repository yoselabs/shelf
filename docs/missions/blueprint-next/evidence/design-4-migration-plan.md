# shelf-nbmm.4 — A concrete, owner-approved migration plan

**Recommendation:** Extend `blueprint plan` with a read-only migration planner. Give the owner one decision for the shared shelf snapshot, show every affected package, and let the proposed `blueprint upgrade` command apply exactly the approved changes.

**Evidence scope.** Source paths below are relative to `packages/blueprint/src/blueprint/` in `bpnext-rel` (0.43.10, `packages/blueprint/pyproject.toml:1–3`). The mission directory was absent here. `M/` denotes `docs/missions/blueprint-next/` in sibling worktree `intelligent-cray-114a61`. The mission remains proposed (`M/proposal.md:1–3`). The supplied HEAD was not independently verified.

## 1. Current behaviour and seams

| Area | Verified behaviour and extension point |
|---|---|
| CLI | `__main__.py:54–59,197–201` locates the repo/project, runs scoped checks, prints text or JSON and returns **0 unconditionally**. Add migration construction here. |
| Plan | `plan.py:27–54,64–83` groups bad rows by fixer, includes notices, pending classifications and checkpoint hash. No concrete edits. Owner decisions are individual (`plan.py:1–5,57–61`). |
| Finding data | `runner.py:24–63` carries profile, project, verdict, evidence, remediation and problems. `plan.py:39–54` omits project and problems from JSON. `runner.py:194–196` hashes checkpoint identities, not repository contents. |
| Project discovery | `projects.py:95–121,124–129` discovers projects and workspace membership. `model.py:256–265,336–344` resolves root or nested Python manifest. `profile.py:341–347` detects its adjacent lock. |
| Pin policy | `shelf_sources.toml:1–22` owns canonical URL, `blueprint-v{version}`, renames and removals. `shelf_sources.py:21–37` reads them and derives the target from installed Blueprint metadata. |
| Pin inspection | `shelf_sources.py:40–82` selects dictionary sources by URL substring, checks spelling, renames, removals, mixed/missing tags and overrides. **A uniform old tag passes.** Removed packages are excluded from snapshot counting but still reported. |
| Checkpoint | `concerns/stacks/shelf_sources.py:14–29` reads `ctx.py("pyproject.toml")`, so backend works. Invalid TOML becomes `{}` (`model.py:362–367`), potentially yielding not applicable. |
| Pin rewriting | `shelf_sources.py:85–111` uses line regexes for URLs, tags, renamed keys/folders and quoted dependency lines. It retains removed pins. Matching is independent of TOML table boundaries. |
| Init planning | `init.py:189–191,221–240` compares normalized **root** `pyproject.toml` and emits human-readable step strings. This is separate from `plan.py`. |
| Init application | `init.py:243–265,344–359` dispatches by string prefix, writes presets, renders, then normalizes the root manifest. It proceeds from printed plan to writes without a separate approval boundary. |
| Existing safeguards | `init.py:268–291`, `render.py:409–435`, `agents_docs.py:131–144,198–210` preflight resources and writable targets. Reuse these, adding content identity and containment checks. |
| Tools | `preset.py:82–100,164–195` compares locked linters to packaged references. `concerns/mise/tool_pins.py:74–95,132–143,182–215` knows required, pinned and locked tools. `init.py:149–178` seeds pins from PATH. |
| Commit guard | `guard.py:54–83,96–116` checks staged/committed local shelf sources. It cannot establish working-tree safety for migration. |
| Release seam | `tools/release_blueprint/release_blueprint.py:63–95` bumps version files, regenerates lock/catalog and tags the version commit. A natural place to derive release package inventory. |

**Why findings alone cannot work.** a2kay had identical verdicts across 130 checkpoints, yet required 49 substitutions, a 62-second lock and +151/−150 lines overall (`M/evidence/a2kay-upgrade.md:10–18,27–36,79–89`). I counted **52 shelf revision updates** in the lock output, including four version changes (`:2275–2326`). The full application gate was never exercised (`:55–59`).

## 2. Proposed design — recommendations, not existing behaviour

### One value, two views

- Construct `MigrationPlan(run, target, projects, entries, blockers, digest)` independently of whether audit rows fail.
- Preserve existing fixer groups, notices and classification. Render text and JSON from the same complete value.
- Entry shape:

```text
Entry {
  id, project, kind: file | dependency | runtime | tool | decision,
  file, selector, before, after, reason,
  requires_approval: bool, decision_id, status: ready | blocked | informational
}
```

- `file` is repo-relative. `selector` identifies a TOML field, generated region or package. Preserve exact original bytes internally.
- Each mutation belongs to an explicit approval decision. Informational runtime rows describe consequences. Blocking decisions prohibit application.
- Example decision: `backend/shelf-snapshot`, `blueprint-v0.43.4 → blueprint-v0.43.7`, 49 linked edits, runtime impact attached.
- Example edit: `backend/pyproject.toml`, `tool.uv.sources.any-agent.tag`, old → new tag, reason `shared shelf snapshot`.
- Show the impending `backend/uv.lock` regeneration separately. Its exact resolved contents remain unknown until staged locking.

### Discover and validate before locking

- Run the selected reviewed target engine through standalone uvx, following the existing target-first guidance (`docs/consuming-the-shelf.md:150–159`). Bind its version, release identity and migration data to the plan.
- Enumerate Python manifests through project discovery, respecting project scope and workspace lock ownership. Refuse ambiguous layouts.
- Strictly parse `[tool.uv.sources]`, `[tool.uv].override-dependencies`, `[project].dependencies`, `[project.optional-dependencies]` and `[dependency-groups]`.
- Normalize distribution names using `names.py:10–12`. Track extras, markers and group membership without rewriting them.
- Match the exact shelf repository and verified `packages/<name>` subdirectory. Recognize spelling variants for diagnosis only.
- Group live sources by lock owner, repository, current tag and target tag. One uniform snapshot becomes one decision with N field edits.
- Diagnose mixed tags, package-specific tags, overrides, direct Git requirements, alternate selectors, conditional source lists and ambiguous names explicitly. Never silently coerce them.
- Consult the **target release’s** `[renamed]` and `[removed]` maps before generating edits, even when the consumer already passed its own checkpoint.
- `argparse-mcp` is recorded removed at 0.32.0 with `use = "verbs"` (`shelf_sources.toml:16–22`). Detect it regardless of the consumer's current Blueprint version or held tag.
- Emit a blocking owner decision naming every occurrence, removal version and suggested successor. Preserve the held pin. Require a separately reviewed migration or explicit hold policy.
- A rename yields a linked dependency/key/subdirectory proposal. Block collisions and unresolved application imports. A replacement suggestion never authorizes an API migration.
- Derive and package a target inventory from release-time package manifests, including name, version, subdirectory and dependency edges. Validate removal-map completeness against the previous inventory.
- Missing target data or an unexplained absent package means unknown and blocked. Never infer removal from a failed lock or the latest checkout.

### Show consequences

- Compare existing `uv.lock` against the target inventory. Trace direct and transitive runtime dependencies from application requirements, keeping optional and dev-only paths distinct.
- Report revision changes even when versions agree. Mark uncertain reachability and resolve it against the staged lock before publication.
- The measured replay must expose any-agent 0.24.0 → 0.31.0, lean-wire 0.5.0 → 0.6.0 and verbs 0.4.0 → 0.5.0 (`M/evidence/a2kay-upgrade.md:59`).
- Compare locked linters and mise pins against reviewed release references. Show missing reviewed targets as unresolved. Full native-tool inventory belongs to `.6` (`M/evidence/astra-audit.md:87–89`).
- Project generated file changes from render inputs and expose creates, replacements and removals individually. Preserve consumer-owned preset tables, recipes and customizations.

### Apply contract

- `blueprint plan --repo . --json` produces the reviewable plan without migration writes. Proposed `blueprint upgrade --approve <digest>` consumes the reviewed decision set.
- Hash target identity, project scope, migration metadata, ordered entries and original file bytes. Recompute before acting. Reject stale approval, dirty state, malformed input, unsupported shapes and unresolved decisions.
- Replace only verified TOML token spans. Reparse and compare the semantic result with the proposed edits. Require byte identity everywhere outside approved spans.
- Preflight every destination before the first write. Reject absolute paths, traversal, symlink escapes and changed file identities.
- Stage approved changes inside the repo. Lock the correct project, compare actual versus forecast dependencies, and require renewed approval for unexpected material changes.
- Publish validated outputs together with rollback on failure. A successful rerun produces zero edits and skips locking. Never accept partial convergence as success.
- `.4` owns planning and deterministic patch generation. `.5` owns the sole mutating command, staged lock, sync, render and verification (`M/tasks.md:3`, `M/evidence/astra-audit.md:79–89`).

## 3. Proposed reviewable beads, smallest first

Each starts with a failing plain pytest scenario. Paths below use `S/` for the source directory above and `T/` for `packages/blueprint/tests/`.

| Order | Single change and acceptance | Files | Risk |
|---|---|---|---|
| 1 | **Structured entries.** A passing audit with supplied changes produces identical ordered text/JSON meaning, project paths and explicit decisions. Existing fixer groups survive. | `S/plan.py`, `S/migration.py`, `T/test_plan_relay.py` | Losing existing report information. |
| 2 | **Source discovery and removal preflight.** Root/backend and held-ogy fixtures identify all relevant references. Removed, malformed and ambiguous sources yield blockers with zero resolver calls. | `S/shelf_sources.py`, `S/concerns/stacks/shelf_sources.py`, `T/test_shelf_sources.py` | False positives on unrelated packages. |
| 3 | **Lossless snapshot patch.** A representative 49-source backend fixture produces one approval and exactly 49 tag edits. Comments, CRLF, foreign URLs, unrelated arrays and custom tables remain byte-identical. Second projection is empty. | `S/snapshot_patch.py`, `S/shelf_sources.py`, `T/test_snapshot_patch.py` | TOML syntax and accidental broad substitution. |
| 4 | **Release impact inventory.** Fixture lock plus target manifests expose direct/transitive runtime changes, unchanged-version revisions and reviewed tool deltas. Incomplete metadata blocks certainty. | `tools/release_blueprint/release_blueprint.py`, `S/release_inventory.py`, `S/impact.py`, `tests/test_release_blueprint.py`, `T/test_impact.py` | Stale packaged data and incorrect runtime classification. |
| 5 | **Integrate the approval boundary.** CLI emits the complete plan and digest even on green checks. Stale, dirty, escaped and blocked inputs produce no writes. Init can no longer independently bump existing shelf pins. Hand the validated patch to `.5`. | `S/__main__.py`, `S/plan.py`, `S/init.py`, `S/migration.py`, `T/test_plan_relay.py`, `T/test_init.py`, `T/test_shelf_sources.py` | Two competing mutation paths and approval bypass. |

Start after `.1`. The `.5` integration test must inject lock failure and prove original-file preservation, then prove zero writes on successful replay (`M/tasks.md:3`, `M/evidence/astra-audit.md:83–85`).

## 4. Risks and prohibitions

- **False green.** Never equate an empty findings group, successful planning, or successful locking with application compatibility. `NOT_CHECKED` is excluded from `is_bad` but normally affects check exit status (`model.py:137–145`, `runner.py:65–75`). The older override defect has already been fixed (`packages/blueprint/CHANGELOG.md:21–24`).
- **Destructive migration.** Never globally substitute tags, reserialize the entire manifest, delete overrides, overwrite edited generated files or translate `argparse-mcp` to `verbs` automatically. Ogy's recorded usage involves application behaviour (`docs/missions/verbs/plan.md:135`, `docs/missions/verbs/probe-ogy.md:19`).
- **Out-of-repo effects.** No hook installation, global trust changes, external scratch writes or writes through linked paths. Existing writability checks establish permissions only (`agents_docs.py:46–76`). Constrain subprocess caches and temporary outputs to approved repository-local staging.
- **ADR boundaries.** Preserve copied consumer-owned presets, enforcement from the pinned release, exact mise pins and imported generated justfile parts (`docs/adr/INDEX.md:20,22,28,53`). Engine isolation and wholesale configuration inheritance require separate decisions.
- **Unverified:** Actual current consumer manifests, exact 0.43.10 consumer resolution, release inventory completeness and proposed patch implementation. The 49-edit replay is measured for 0.43.4 → 0.43.7 only.

Read-only design review completed. No files edited, Git mutations, tracker commands, tests or gate runs.