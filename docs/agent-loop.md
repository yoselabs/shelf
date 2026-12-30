# The shelf loop — the standing instruction every consumer's agent self-applies

This is the **canonical loop**. A consumer's `AGENTS.md`/`CLAUDE.md` carries only a tiny *resolver*
block (see `consuming-the-shelf.md`); that block sends the agent here. **Read this once per session,
lazily, and cache it** — you are not expected to re-read or re-fetch it every action. It matures here,
in one place; every consumer picks up a new version the next time it `git pull`s the shelf.

The whole design is **structure over discipline**: the rules below are enforced by git and a commit
guard, not by an agent remembering to be careful. Many agent sessions run in parallel across many
consumer repos — none of them can corrupt the shelf or a consumer by forgetting a step.

**Leave it smaller.** Every time you build, remove dead code and collapse duplication — do not
accumulate. Append-only discipline applies *only* to parallel-safe coordination surfaces (constitution
III), never to the code itself; a growing file no one prunes is a smoke alarm, not progress.

**One shelf, per-project worktrees.** There is one shelf clone at the conventional path
(`$SHELF_HOME` → `~/Workspaces/shelf`). You **never edit the shelf in that main checkout.** Each
consuming project gets its own shelf **worktree named after the project's GitHub repo**:

```
git -C <shelf> worktree add ../shelf-<project> -b work/<project>   # isolated dir, shared objects
```

All shelf edits (promote, co-dev) for that project happen in `../shelf-<project>`. Two projects working
the shelf at once are on different worktrees + branches → they cannot collide. `git worktree remove`
it when the work has merged. **Reading** the shelf (this file, the catalog, the glossary) never needs a
worktree — the shared clone is enough; a worktree is only for *writing*.

Below: one `WORKFLOW` per situation. Match your situation to a `TRIGGER:`, run its `STEPS:`, expect
its `OUTPUT:`.

---

## WORKFLOW: SESSION-RESOLVE

TRIGGER: session start, or your cached shelf pull may be stale.

STEPS:
1. Find the local clone: `$SHELF_HOME` → `../shelf` → `~/Workspaces/shelf`.
2. Absent (greenfield)? `git clone https://github.com/yoselabs/shelf ~/Workspaces/shelf` — once.
3. Do **not** fetch just to start a session or write code — the clone on disk is enough to read
   this loop and the glossary.
4. First real checkpoint this session (about to enter `SEAM` or `PROMOTE`)? Pull once, lazily:
   `git -C <shelf> pull --ff-only`. Refreshes packages, tags, and this loop in one call.
5. **Staleness bound:** cached pull older than **1 hour**? Re-pull before entering `SEAM` or
   `PROMOTE` again, even mid-session — do not rely on "once per session" alone for long-running
   sessions. (Cheaper freshness peek, no working-tree change: `git -C <shelf> fetch --tags -q`.)

OUTPUT: a current local clone; this file and the catalog are guaranteed fresh for the next checkpoint.

---

## WORKFLOW: SEAM — the four directions

TRIGGER (either one fires this workflow):
- **About to write** a helper, wrapper, adapter, or any substrate glue — LLM / DB / embedding / git
  / file / format / config / datetime / collections / a wrapper over an awkward stdlib or
  third-party API.
- **Just fixed a bug** whose root cause was a *dependency's* behaviour rather than your own logic
  (ADR 0012). This trigger exists because the first one never fires here: at the moment you
  write it, a **sharp edge** looks like a bugfix, not like substrate — the code is trivial and the
  discovery was expensive, and it is the *discovery* the shelf amortizes. See PROMOTE below for the
  one-question test.
- **Just used a dependency correctly and found it verbose** (ADR 0015). Nothing broke,
  nothing was fought — you wrote an expression and thought *"why isn't this a method?"*, or you
  reached for the second library because the first one covers only half the domain. That thought
  is the trigger; it fires no other one, because there is no bug and no glue. "Stop caring about X"
  includes **how much you must type to use X**.

STEPS:
1. Compare against the **CATALOG** (`<shelf>/catalog/README.md` + `<shelf>/python/` +
   `CONTEXT.md`) — never against another consumer; you cannot see what else is being built, so
   the catalog is the frame. **Reason generic-first, weight consumer-second** (ADR 0010):
   define what the capability needs across the *class* of inputs at large, then use your live
   consumer only to *rank* common (→ default path) vs rare (→ opt-in / graceful degradation) — never
   to scope the capability down to one consumer's current diet. A capability the class has but your
   consumer skips becomes an opt-in or a documented gap, not an amputation.
2. Pick one direction. **You are usually the abstraction's *second* consumer here, and that makes
   you its first real challenge** (ADR 0013): a piece that fit its origin app perfectly is
   *over-fit* until something else bends it. So treat a shape that feels *almost* right as a prompt
   to EVOLVE it universal, not to quietly work around it; and treat *your own* not-yet-verifiable or
   unsure-of-the-shape extraction as a reason to PROMOTE **sooner** (it only gets challenged once it
   is on the shelf), never as a reason to hold. Shape-certainty is not a gate — the second adoption
   is *how* the shape is discovered.
   - **ADOPT** — a piece fits as-is: **DEEP** (hides real complexity) · **STABLE** (settled API) ·
     **WINS** (lighter than you'd write — if the win is *contested* on a capability that matters,
     `BENCH` it rather than assert it). Add the git+tag source (`consuming-the-shelf.md` §1),
     `uv lock`, import. **Never** a committed local path.
   - **EVOLVE** — a piece *almost* fits but isn't flexible enough → grow its contract to serve both
     cases (`PROMOTE` workflow, on the existing package), then adopt. One evolving piece beats two
     near-identical ones — *when the generalization stays coherent* (the `convert-md → convert_html`
     move). **When the candidate is a richer superset of a package that already exists, evolve to
     the superset — do not grow a sibling and promise to merge later** (ADR 0007, the
     monotonicity test): decide each axis by whether the new shape **exposes more and removes
     nothing** (rich return over bare value; fail-loud over errors-as-values — raising *surfaces*
     the failure). If it does → converge everyone onto it; the thin caller ignores the extra. Keep
     a narrower contract **only** where a consumer has a *stated, specific requirement* for it —
     otherwise a second contract is just quirk. A breaking evolution of an `active` package ships
     as a new tag with its CHANGELOG line (see `PROMOTE` step 7); the old tag stays (opt-in upgrade).
   - **PROMOTE** — nothing covers it and it's generic → capitalize it now. The cheap moment; once
     it's wired into your app the chance is lost. Default posture: **promote, not defer** — a
     self-assessed "this feels reusable" is enough. Two guards only: **extracted** (real code your
     app needs, never an empty package) and **generic** (substrate, not your app's business logic /
     product moat). Genuinely unsure it's generic? Jot a one-line sighting where your repo tracks
     candidates and move on — the exception, not the main path. Do **not** hand-roll silently and
     move on — that's the extraction moment lost; over-promotion is cheap to fix at `RECONCILE`, a
     lost moment is not. → run `PROMOTE`.

     **Not-yet-verifiable is NOT a reason to hold** (ADR 0013). "I can't prove this is the
     right shape / can't fully test it yet" *feels* like conscientiousness and is the more dangerous
     deferral, because holding forfeits the second-consumer challenge that would have told you the
     shape — and the shelf makes a wrong guess cheap (RECONCILE demote, immutable tags, opt-in
     evolution) while it makes a forfeited challenge un-recoverable. So shape-uncertainty is a reason
     to promote *sooner*. The one thing that must travel *with* the promotion is its **verification
     lane**: if the piece needs real substrate to be trusted (a browser launch, a container boot, a
     live call), port that lane into the shelf's local gate **in the same change** — a skip-forbidden
     real-substrate gate, not a TODO. Promote-and-walk-away (the gate left as a promise) is the one
     move this does not license — that ships a blind spot to every consumer.

     **Arriving from the ergonomics trigger?** (ADR 0015.) Same PROMOTE path, three
     differences in what you extract:
     - **Promote the *thing*, not a drawer of functions over someone else's type.** Where the
       domain has a noun — a document, a connection, an archive — extract a type the consumer holds
       and passes around, owning its own lazy reading and its derived values, so `doc.wikilinks`
       replaces `iter_links(body)` plus four call sites each unpacking a `re.Match`. Stateless and
       single-purpose stays a function; state worth holding (a lazily-read body, a parsed tree, a
       cached derivation) is what earns the type.
     - **Wrap, don't inherit.** Subclassing a third-party type inherits its breaking changes and
       its surprises (`datetime` arithmetic on a subclass returns base `datetime`). Hold it as an
       attribute and expose it (`.raw`) as the escape hatch. Inherit only from a library's declared
       base class.
     - **Name it `any-<domain>`, and go *more* generic than your case.** `any-markdown`,
       `any-datetime` — the domain, never the origin library (`markdown-it-extra`, `datetime-utils`
       are ADR 0008's disease). The `any-` prefix means *the consumer stops caring about
       this domain*; **one** library underneath earns it as well as five, and fusing two libraries
       to get the better half of each is `kind = "composite"` (what `convert-md` does). Check the
       catalog for a piece already holding that domain before minting a sibling.

     **Arriving from the bugfix trigger (a sharp edge)?** One question decides it: **did we learn
     this from a bug, or from the docs?** From the docs → ordinary work, just write it (or fix it
     upstream). From a bug → the dependency was *correct and documented* and a competent user still
     got hurt; reading harder would not have saved the next consumer either, so the lesson promotes.
     A second, greppable tell: **a production symbol whose only caller is a test** (a
     `_reset_registry()`, a module global that exists to be monkeypatched) is a sharp edge worked
     *around* rather than solved. **Sizing rule — a sharp edge is normally a *feature of* a
     capability package, never a package of its own.** Naming one after the library it patches
     (`logging-extra`, `httpx-utils`) is ADR 0008's disease from the other direction; if no
     capability package exists to host it, ask what capability you are actually building. And if the
     sharp edge belongs to something *we own*, fix it there — don't package a patch around your own
     house.
   - **DUPLICATE / SKIP** — evolving would distort the piece (serve two masters badly), or your need
     is too niche → write it locally, don't force reuse. Revisited at `RECONCILE`.

OUTPUT: one of ADOPT (dependency added) / EVOLVE+ADOPT (via `PROMOTE`) / PROMOTE (via `PROMOTE`) /
DUPLICATE (local code, no shelf change).

---

## WORKFLOW: PROMOTE — extract or evolve generic substrate

TRIGGER: `SEAM` selected PROMOTE or EVOLVE.

STEPS:
1. **Worktree freshness first, before touching any file:** in `../shelf-<project>` (create it per
   "One shelf, per-project worktrees" above if absent), run `git fetch && git rebase origin/main`
   (or `pull --ff-only` if the branch has no local commits yet). Worktrees share git objects but
   **not** branch position — a worktree opened days ago can silently be behind `main`.
2. On branch `work/<project>` (create if absent).
3. Extract into the unit dir the candidate's **Kind** owns — `python/<name>/` for code,
   `skills/<name>/` for a general-purpose, auto-triggering skill (ADR 0014; how to write one:
   `docs/skill-authoring.md`) — behind a
   stable **Capability**, with:
   - **`<name>` names the deliverable, not the origin** (ADR 0008): read it as a consumer who
     has never seen this app — does it say what the package does? If it only makes sense with
     origin-app context (a codename, internal jargon, a name that only disambiguated within that
     app's own module tree), rename it now — this is free before the first tag, breaking after.
     Keeping the origin module/folder name verbatim is fine *when it already passes that test*, not
     as the default.
   - the **shape decision** (ADR 0015): does this domain have a *thing* the consumer should
     hold — a type owning its own state and derivations — or is it genuinely a function? Decide
     once, here; a module of free functions each re-taking the raw type as argument 1 is the
     bag-of-functions shape, and it is expensive to convert after the first tag.
   - the **boundary test** — must not import any consumer app (the one invariant);
   - a **Contract** born `candidate` (inert until a live consumer breaks without it);
   - the package `pyproject.toml`, or for a skill, `SKILL.md` + eval cases in `evals/<name>/` (a
     skill with no eval coverage stays `candidate`, never `active`).
   - **Candidate is a `docs/runbooks/*.md` procedure, considered for conversion to a skill?**
     Conversion is *earned*, not swept (ADR 0014, Article V applied to skill triggers): only
     proceed with a concrete instance of a live agent demonstrably missing or not following the
     runbook. "Might get used more" or "would be handy as a skill" is protecting on fear — the
     runbook stays a runbook. A converted skill also carries a real, measured cost every consumer
     session pays whether it fires or not (`claude plugin details <name>`) — earn that cost before
     spending it.
4. `just check` green **in the worktree**. For a skill: also run `claude plugin details <name>` and
   record its always-on token figure in the catalog entry's `notes` field before marking it `active`
   — the measured cost, not a guess, is what the entry asserts (skill-kind capability).
5. Tag namespaced and push: for a package, `git tag <name>-vX.Y.Z && git push origin work/<project>
   --tags`; for a skill, `claude plugin tag` (validates `plugin.json` against the marketplace entry
   before tagging, refusing a mismatch — ADR 0014). **Never delete an old tag** — that is what
   makes every consumer's upgrade opt-in.
   Write step 7's migration fragment before the release commit, then collect its notes:
   `python3 -I python/tools/changelog python/<name> X.Y.Z`.
   Blueprint's release command collects its own and companion notes automatically.
6. **Repoint the origin consumer:** add the git+tag source, delete the in-repo copy, keep tests green.
7. **Breaking change?** Ship its migration in the same change:
   - a terse, arrow-notation entry in a new `python/<name>/changes/<task-id>-<unique-slug>.md` — one file per change,
     one line per contract-shape change (old call/return/failure shape ⇒ new), **no prose, no rationale** (that's the ledger's
     job). AI-facing only: it exists so `RECEIVE` can answer "what do I change" without reading
     source. Example: `LLMAdapter.complete(prompt) -> str  ⇒  LLMProvider.complete(*, user, ...) -> Completion`.
     Only gets an entry on contract-shape changes — most releases add zero lines.
     Write Markdown bullets; no version heading. Pending notes live only in fragments; release collects them into `CHANGELOG.md`.
     Never hand-edit `Unreleased`. Use a fresh slug when another branch could write the same task's note.
8. **Close the loop** (ADR 0009) — the change isn't done when the code is right, it's done
   when the shelf's shared surfaces agree with it and `main` carries it:
   - `just catalog` if `catalog/*.toml` or `use-cases/*.toml` changed — a stale derived README lies.
   - Append a `ledger/00NN-<slug>.toml` **`delivery`** row only for a package's **first release** or a
     **contract-breaking** one (grep `ledger/*.toml` for `^event` for the existing vocabulary — don't
     invent a new one). Any other release adds no row: the tag and the package's `CHANGELOG.md` are its
     record (2026-12-03: 285 of 403 tags had no row, and nothing checks one). When a consumer adopts or
     rejects, append a **separate** `verdict` row (`adopted`/`kept`/`rejected`) — two events, two rows,
     never one row wearing both hats.
   - If this closed a bead, `bd close <id>` in the same change; if only partially closed,
     `bd update <id> --append-notes "<what remains>"` instead of closing it.
   - `just check` green, **then merge `work/<project>` into `main` and push** — a promotion that
     never reaches `main` never happened, from any other session's point of view.
9. `git -C <shelf> worktree remove ../shelf-<project>` once step 8's merge landed; delete the
   remote work branch too if it merged cleanly (a merged branch left behind is dead weight, not a
   safety net — the commit lives on in `main`).

Push rejected (non-fast-forward, another session got there first)? `pull --rebase`, resolve, retry —
one-concept-per-file keeps textual conflicts rare by construction.

OUTPUT: a tagged, catalog-listed package on `main`; the origin consumer repointed at it; a
`CHANGELOG.md` entry if the change was breaking; a ledger row when it is a first or breaking release; no dangling worktree or branch.

---

## WORKFLOW: RECEIVE — opt-in upgrades

TRIGGER: at your `SESSION-RESOLVE` checkpoint pull, a piece you pin has a newer tag.

STEPS:
1. Surface the newer tag; upgrading is never forced (old tags are never deleted — a shelf change
   can never silently break you).
2. Decide to upgrade? **Read `python/<name>/CHANGELOG.md` first** — before source, before the
   README — for the exact contract-shape deltas.
3. Point the pin at the newer tag, `uv lock`.
4. **Migrate to the new idiom, not the smallest diff.** Rename call sites to match the new
   convention fully; delete compat shims. Don't wrap the new shape back into the old one at your
   boundary just to avoid touching call sites — that reintroduces the exact quirk the evolution
   removed.
5. Tests green.
6. **Close the loop** (ADR 0009) — this is a shelf write even though you're in the
   consumer's repo: in `../shelf-<project>` (create it if this session doesn't have one yet),
   append a `verdict` ledger row (`adopted`/`kept`/`rejected`), `just catalog` if warranted, commit,
   push. Small and append-only — doesn't need `PROMOTE`'s full worktree ceremony, but does need the
   worktree, not a stray edit against the shared clone.

OUTPUT: pin upgraded, call sites idiomatic to the new contract, nothing straddling both shapes, a
ledger `verdict` row recording the outcome.

---

## WORKFLOW: RECONCILE — the other half of aggressive promotion

TRIGGER: a deliberate, recurring pass (invoke it, or run during an onboarding catch-up) — not
per-feature work.

STEPS: walk `<shelf>/catalog/README.md`, ask per piece:
1. **Overlap?** Two packages doing almost the same thing → **merge** (lineage `merged-with` /
   `absorbed-into`).
2. **Kitchen-sink?** One package accreted unrelated concerns → **split** into coherent pieces.
   *Many methods on one subject is not this* (ADR 0015) — a capability type that grew a
   method a year, each earned by a consumer, is the shelf working. The test is unrelated concerns
   fused, never surface size.
3. **Bag of functions?** A package exposes free functions that each take the same third-party type
   as their first argument, and consumers pass that raw type around → the domain has a **thing**
   nobody extracted (ADR 0015). Evolve to the type and remove the
   free functions in the same breaking release; consumers move or stay pinned.
4. **Unused?** No active use-case past its TTL → **delete** (decay is a virtue; never a `deprecated` step).
5. **Over-promoted?** Turned out too niche / wrong shape → **demote**: duplicate back into its one
   consumer, remove the package. Expected and cheap to undo here — that's the deal.
6. **Inherited choice unproven?** A package carries an engine/tool/dep chosen on reputation or
   carried over from an earlier decision, never tested → `BENCH` it (below) and record the verdict.

Never delete a *tag* (`PROMOTE` step 5); removing a package deletes its directory, manifest and use-cases in one change; the tags stay,
so a pinned consumer keeps working.

**Close the loop** (ADR 0009), same shape as `PROMOTE` step 8: `just catalog`, a `verdict`
ledger row per action taken (merge/split/delete/demote, against the affected package(s)), `just
check` green, merge + push to `main`.

OUTPUT: catalog garbage-collected with hindsight — "was that the right abstraction?" answered
empirically, not by an upfront gate — and `main` carries the verdict.

---

## WORKFLOW: BENCH — evidence-backed tool comparison

TRIGGER: a keep-vs-replace or build-vs-adopt decision between substrate tools (conversion engines,
parsers, client libraries) where reputation or inheritance isn't enough — you're about to pick or
defend a tool and can't cite evidence. Invoked from `SEAM` (ADOPT's "WINS", when contested) or
`RECONCILE` (re-checking an inherited choice). ADR 0011.

STEPS:
1. **Frame** as keep/replace on a *specific capability*, not "which tool is best" abstractly — name
   the axis that actually decides it (the docx bench: tracked-changes fidelity; the PDF bench:
   LLM-semantic-recoverability).
2. **Corpus by isolation** — one capability per fixture. The transferable asymmetry: **synthesize**
   for semantic formats (docx/pptx/xlsx — authoring a single-feature file loses no realism the bench
   cares about) and **select real documents** for lossy formats (PDF/scans — a synthetic file is
   easier than reality and hides the divergence). Never the user's own data; document each fixture's
   axis.
3. **Transient isolated installs** — run each tool via `uv run --with <tool>`, never a declared
   dependency of the package just to bench it. A crash/timeout is a recorded result, not a run
   failure.
4. **Model-free grade** — human-judge each output on the named axes, quote evidence from the
   outputs; not LLM-judged. Score the incumbent too — "no difference" is a decisive result.
5. **Dated findings doc** under `bench/results/`, committed as an artifact — re-runnable against
   future tool versions.
6. **Decide → ledger row**, then close the loop (ADR 0009). The bench answers "which tool";
   a separate call answers "is it worth it."

OUTPUT: an evidence-backed keep/replace decision, a committed re-runnable bench + dated findings, and
a ledger row — the choice is defensible by evidence, not reputation, and re-verifiable later.

---

## WORKFLOW: ESCAPE-HATCH — live co-development

TRIGGER: you must live-edit a shelf package and exercise it inside a consumer in the same loop.
Rare, structurally guarded.

STEPS:
1. Point the consumer's source at your project's shelf worktree
   (`../shelf-<project>/python/<name>`).
2. **Keep that `pyproject.toml` change unstaged** — `git add` everything *except* `pyproject.toml`.
   uv reads the working-tree file, so co-dev stays live; other commits carry the committed git+tag
   pin and sail through.
3. Flip back to a tag only when you actually want to commit the dependency change itself.

The guard is per-repo, **staged-only**: it inspects *this repo's* staged `pyproject.toml` and
rejects a local `path=`/editable shelf source there. Never touches another repo, never blocks a
push, never forces reverting unrelated work — a wall exactly where you want one, the moment you try
to *commit* the override.

OUTPUT: live co-development without ever risking a committed local-path source.

---

## WORKFLOW: EVOLVE-THE-LOOP — updating this file

TRIGGER: friction with this loop discovered mid-session — a gap, an unclear rule, a judgment call
not covered.

STEPS:
1. Trivial / mechanical (typo, missing cross-link, obvious omission)? → fix this file directly. Done.
2. Otherwise: write or rewrite an ADR (`docs/adr/NNNN-*.md`; format in `docs/adr/README.md`) — the
   fork rejected, the reasoning, an `expires:` date; a changed decision gets a `## History` entry.
3. **In the same change:** distill the operational takeaway into the relevant `WORKFLOW` block
   above. Fill the ADR's `distilled_into:` frontmatter field with the workflow name, OR
   `N/A — self-enforcing via <test/tool>` if the ADR doesn't change agent behavior at all.
4. Never split steps 2–3 across changes. An ADR merged without its distillation is
   incomplete, not "to be done later" — `just check` enforces the field is filled (see
   `python/tests/test_adr_distillation.py`), but only a human/agent discipline enforces that the
   *distillation itself* actually happened, so treat step 3 as non-optional.

OUTPUT: this file and its authoring ADR land in the same commit — the loop never silently
falls behind its own decisions.

---

## What is NOT in this loop

The **whole-codebase adoption sweep** — auditing an entire app for micro-software candidates and
researching which shelf pieces to adopt / promote / modernize so multiple consumers shrink — is a
separate, **deliberately-invoked** operation. Do not start it mid-feature. The procedure is
`docs/runbooks/onboard-a-consumer.md`.
