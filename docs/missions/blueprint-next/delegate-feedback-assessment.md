# Assessment: feedback from the iorlas-delegate build (2026-12-18)

Source: a 26-day build of `iorlas-delegate`, twelve items B1-B12. Checked against `main` of this repo on 2026-12-18 by reading code and grepping; no rows were run against delegate. Beads are the truth; ids below.

## Agreement with decisions already taken here

| delegate says | here |
|---|---|
| one stack at the root, many stacks one folder each | same as the `.74` decision (2026-12-18); the new part is the tooling-manifest test (`.112`) |
| Python tools are dev dependencies in `uv.lock`, mise only for the rest | same as the `.17` decision (2026-12-18); `.100` amends ADR 0024 |

## Finding that changes priority

`profiles/python-uv.toml` lines 49-77 accept only `uv tool run ruff@x` or `uvx ruff@x` as the passing form of the ruff rows. Blueprint itself pushes repos to write uv's global tool dir, which sandboxed workers cannot do. This contradicts the `.17` decision. Fix `.103` first; `.100` and `.103` overlap and should merge into one change.

## Item by item

| item | state in this repo | bead | verdict |
|---|---|---|---|
| B1 summary says what did not run | `report.py` prints the audit-only count in a footer; `--brief` shows only non-passing rows | `.109` | do, small |
| B2 audit-only rows in a throwaway clone | 17 `audit_only` rows; `gate.clean-clone` can touch Git state | `.110` (see `.14`, `.71`) | do |
| B3 missing standards | `stack.py:249` "no standard yet" | `.113` | later; the old beads named need re-triage |
| B4 ratchets and caps | no ratchet code anywhere | `.108` | do; also answers `.84` (adoption baseline) |
| B5 lazy worktree init | `SessionStart` is used only for `bd prime`; `mise trust` only in shebang bases | `.104` (overlaps `.3`) | do; root of `.103` |
| B6 `just fix` | none | `.111` | small |
| B7 `just check` always managed | `gate_script.py` judges scripts; whether a hand-written `check` fails today is not checked | `.106` | after `.105`; the big one |
| B8 config `extends` | none in `layered-config`, `settings-base`, `yaml-merge` | `.105` | do; unblocks `.106`, `.107` |
| B9 no global writes | see finding above | `.103` | do first |
| B10 layout rule | `layout.stacks-in-own-folders` exists; tooling-manifest test is new | `.112` (folds into `.101`) | do with `.101` |
| B11 session context cost | no code; levers untested | `.114` | park (priority 4) |
| B12 global command allowlist | `any-allowlist` and `any-shell-policy` exist; no render | `.107` | after `.105` |

## Order

1. `.103` + `.100` (one change, then `.104` as its root cause)
2. `.101` + `.112` (structure and tooling manifests, numbers decided in `.102`)
3. `.105` then `.106`, `.107`
4. `.109`, `.110`, `.108`, `.111`
5. `.113`, `.114`

## Not taken from the feedback

Its release steps (tag, standing approval) and "do not touch other repos" are instructions to that session; this session works through beads and PRs under the existing rules.
