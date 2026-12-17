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
| `.94` | pin lint-paths, spell-paths, cache-dir, data_file in `backend/` with tests; fix any that fails | small | none |
| `.92` | pyrefly project-includes, deptry extend_exclude, pytest pythonpath for a module in `backend/` | small | none |
| `.93` | one canonical source for `just`, checked against the rendered minimum-version | small | `.17` owner call picks the source |
| new | stray tool configs (a `biome.json` with no node code) and fixed file placement per vertical | medium | follows `.88` |

`.82` is split into `.92`, `.93`, `.94`. `.86` (`[[shared]]`) and the second-pytest row (`gate.one-test-run`) are done.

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
| new | owner decisions 2026-12-17 in [tool-plugins.md](tool-plugins.md): no hand-enabled plugins, opt-out with reason and date, one standard tool per requirement, layers universal / language / framework, adapters only for standard tools | blocks nothing; shapes the footprint phase |
| new | tool adapters (design v2, reviewed by Fable and an Astra stand-in): one Python module per tool, a Binding per scope, swap by adding a module ([tool-plugins.md](tool-plugins.md)); first step is two experiments, then `ruff` and `biome` | the whole footprint phase; ADR 0004 rewrite (`.16`) comes first |
| `.84` | adoption baseline for ruff and pyrefly (1142 + 837 findings) | python standard adoption |
| `.74` | does blueprint judge code structure (src layout, folder size) | any structure row |
| `.17` | ADR 0024 (mise installs tools) vs uv/uvx-only install | `.3` |
| `.16` | ADR 0004 and 0029 rewrite | `.8`, `.9` |
| `.18` | ADR 0018 single-snapshot rollout vs isolated uvx engine | `.5` shape |
| new | render, not proxy: blueprint renders `justfile`, pre-commit config and workflows from one declaration (re-render a no-op), and never becomes the single command a hook or CI calls; `check-extra` stays free-form or becomes a declared `[[recipe]]` (the only structural block on a duplicate run) | ADR 0004 and 0029 rewrite (`.16`) |
| `.50` | husky-style `core.hooksPath` refusal vs skip-with-note | init |

## Parked

`.81` per-file test selection (priority 4); `.54` per-test time budget flakes under load; `.61` move whole-repo scan tests out of pytest into the arch step.
