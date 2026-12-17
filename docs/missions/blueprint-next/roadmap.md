# blueprint-next roadmap

Written 2026-12-17 from the open beads under epic `shelf-nbmm`. The beads are the truth; this orders them. A bead id is a pointer, never a copy of its text (`tl task show ID`).

Direction (ADR 0042): blueprint enforces. A missing tool is installed, a foreign tool replaced, every repo has one shape, and each exception is the owner's confirmed, dated decision.

## Done in this stretch

- Apply fixes (`blueprint apply ROW`), replace tools (`tools.biome-only`), confirmed exceptions (`layout.exceptions-confirmed`), one shape (`layout.no-stray-pyproject`).
- Consumer report fda-docs-agent: items 27 (path base of ruff's exclude), 30 and 31 (not defects: pinned by `test_floor_and_inputs_claims.py`).

## Phase 1: finish "one shape and enforcement" (ADR 0042)

Why first: the owner's stated direction, and each row here stops a consumer repeating a reported pain.

| bead | what | size | blocker |
|---|---|---|---|
| `.82` | module-relative defaults for six Python settings when the module is not at the root; one source for `just` | large, split first | none |
| `.86` | a declared `[[shared]]` fixtures folder two modules read | small | none |
| new | stray tool configs (a `biome.json` with no node code) and fixed file placement per vertical | medium | follows `.88` |
| new | a second `pytest` run outside the rendered `test` step (item 30, second half) | small | none |

## Phase 2: upgrade and run

Why second: the epic's headline ("upgrade blueprint and just run it") needs the install and upgrade path solid before more rows.

| bead | what | blocker |
|---|---|---|
| `.5` | idempotent upgrade verb: stage, lock, render, verify | none |
| `.3` | cold-clone bootstrap through uvx, mise-trust diagnosis, timed stages | `.17` owner call (mise vs uv-only install) |
| `.59`, `.56`, `.57`, `.46`, `.52`, `.42`, `.58` | upgrade and plan defects from replays | fold into `.5`, then re-judge |
| `.14` | `gate.clean-clone` interrupted in scout audits, cause unproven | reproduce first |

## Phase 3: smaller footprint

| bead | what | blocker |
|---|---|---|
| `.8`, `.9` | shared-base pilot (ruff base, seven identical agent docs); thin root justfile on packaged resources | `.16` owner call (ADR 0004 and 0029 rewrite) |
| `.60` | one declared shape for the TOML blueprint reads | none |
| `.62` | mise exactness holes | none |
| `.6` | tool currency owned by blueprint | after `.5` |

## Phase 4: closed feedback loop and proof

| bead | what | blocker |
|---|---|---|
| `.12` | friction to shelf bead to release to consumer retry | after `.5` |
| `.10`, `.11` | qualify the plugin-repo shape; convergence run on the released artifact | after `.5` |
| `.64` | shelf passes every checkpoint on itself | last: it is the proof |

## Owner decisions that gate work

| bead | decision | unblocks |
|---|---|---|
| `.84` | adoption baseline for ruff and pyrefly (1142 + 837 findings) | python standard adoption |
| `.74` | does blueprint judge code structure (src layout, folder size) | any structure row |
| `.17` | ADR 0024 (mise installs tools) vs uv/uvx-only install | `.3` |
| `.16` | ADR 0004 and 0029 rewrite | `.8`, `.9` |
| `.18` | ADR 0018 single-snapshot rollout vs isolated uvx engine | `.5` shape |
| `.50` | husky-style `core.hooksPath` refusal vs skip-with-note | init |

## Parked

`.81` per-file test selection (priority 4); `.54` per-test time budget flakes under load; `.61` move whole-repo scan tests out of pytest into the arch step.
