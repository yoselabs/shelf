<!-- rendered by `blueprint gate render` sha256=8b5607104777f728: never edit -->
# Constitution

Extends the shelf constitution (https://github.com/yoselabs/shelf/blob/main/docs/constitution.md). On conflict this file wins
and says why. Done and no-bypass rules: the AGENTS.md block.

## Articles

1. **`just check-all`** (every test) → release tag, shared-file changes, keystone beads. Otherwise `just check` (shelf ADR 0021).
2. **Test first, from a scenario.** Planner writes the acceptance as Gherkin; writer implements the steps, then the code. No
   free-written unit tests → [testing.md](testing.md).
3. **See a guard red before trusting it**: plant the violation, watch the gate fail, remove it.
4. **One concept per file.** Big file = missing boundary: find it, don't trim lines.
5. **Leave the code smaller**: delete the dead, collapse the duplicate.
6. **No silent suppression**: one scoped config line with a reason. Never an inline `# noqa`, `#pragma`, `@ts-ignore` without one.
7. **Reversible → decide yourself**, record it as a bead comment starting `Assumption:`. Ask only before an irreversible step.
8. **Decisions → ADRs** ([domain.md](domain.md)). Chat is not a record.
9. **Compatibility is a declared phase**: `.config/blueprint.toml` `phase = "early"` | `"released"`. `early` → nothing is
   precious (code, saves, screenshots): no migrations, shims or compatibility tests.
10. **Slice by feature.** One bead = one checkable behaviour in one feature folder + its Core contract. More → child beads,
    each landing alone and unwired; the last child wires the entry point. No feature flags. Why: small beads land more often,
    for fewer tokens.
11. **Core changes need a reason**: a plan touching Core says why the change cannot live in a feature.
12. **Split shared files per feature** where possible: translations, config, content, public-API lists.

## What is the owner's

| Ask the owner (cannot be undone) | Decide yourself, record the assumption |
|---|---|
| Spending money; acting outside the repo (publish, deploy, delete data) | Names in code; file placement per [architecture.md](architecture.md) |
| A public consumer contract once `phase = "released"` | Test level, helper, task split |
| Overriding a blueprint checkpoint or an article here | Fixing a red check the right way |
| A standing rule | Two defensible answers with a cost: take one, write why |

Ask as: the decision, why it matters, the options with cost, your recommendation. Never a bare question.

Before planning → [health.md](health.md). A bad trend = a defect in slicing or the system, not noise.
