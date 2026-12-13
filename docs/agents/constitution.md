<!-- rendered by `blueprint gate render` sha256=b9cc31d0249945b2: never edit -->
# Constitution

Rules for this repo. Extends the shelf constitution (https://github.com/yoselabs/shelf/blob/main/docs/constitution.md), never
copies it. On conflict this file wins and says why.

## Articles

1. **Done** = the bead's acceptance scenarios green + `just check` green. `just check`: cross-file checks over the whole repo,
   tests narrowed to what the change reaches (shelf ADR 0021). `just check-all` (every test) → release tag, shared-file
   changes, keystone beads. No "pre-existing", no "unrelated file".
2. **Test first, from a scenario.** Planner writes the acceptance as Gherkin; writer implements the steps, then the code. No
   free-written unit tests → [testing.md](testing.md).
3. **Never skip a hook or the gate**: no `--no-verify`, no `SKIP=`, no commented-out check. Red → fix it, or change the rule
   in a reviewed commit.
4. **See a guard red before trusting it**: plant the violation, watch the gate fail, remove it.
5. **Files are truth, indexes derived.** Never hand-edit a generated index, catalog or report → change the source, regenerate.
6. **One concept per file.** Big file = missing boundary: find it, don't trim lines.
7. **Leave the code smaller**: delete the dead, collapse the duplicate.
8. **No silent suppression**: one scoped config line with a reason. Never an inline `# noqa`, `#pragma`, `@ts-ignore` without one.
9. **Reversible → decide yourself**, record it as a bead comment starting `Assumption:`. Ask the owner only before a step that
   cannot be undone.
10. **Decisions → ADRs** ([domain.md](domain.md)). Chat is not a record.
11. **Compatibility is a declared phase**: `docs/blueprint/blueprint.toml` `phase = "early"` | `"released"`. `early` → nothing
    is precious (code, saves, screenshots): no migrations, shims or compatibility tests.
12. **Slice by feature.** One bead = one checkable behaviour in one feature folder + its Core contract. More behaviours or
    folders → child beads, each landing alone and unwired; the last child wires the entry point. No feature flags. Why: small
    beads land more often, for fewer tokens.
13. **Core changes need a reason**: a plan touching Core says why the change cannot live in a feature.
14. **Split shared files per feature** where possible: translations, config, content, public-API lists.

## What is the owner's

| Ask the owner (cannot be undone) | Decide yourself, record the assumption |
|---|---|
| Spending money; acting outside the repo (publish, deploy, delete data) | Names in code; file placement per [architecture.md](architecture.md) |
| A public consumer contract once `phase = "released"` | Test level, helper, task split |
| Overriding a blueprint checkpoint or an article here | Fixing a red check the right way |
| A standing rule | Two defensible answers with a cost: take one, write why |

Ask as: the decision, why it matters, the options with their cost, your recommendation. Never a bare question, never an
unrequested wall of reasoning.

Before planning → [health.md](health.md). A bad trend = a defect in slicing or the system, not noise.

## Changing this file

- Add an article only after a failure it would have prevented; cite the failure.
- Remove an article no check, hook or review enforces and no one cited in a quarter.
- Rules only, no style guide: stack rules go in the stack file.
