# Changelog

## 0.58.1

## 0.58.0

- Extract the shelf dependency fix into `add_shelf_dependency(ctx, package)` for any-dev and any-tasks; keep the any-dev registration and behavior.
- Package the extracted task board and task sync as candidate `any-tasks` 0.1.0. Blueprint forwards its existing task entry points to any-tasks and retains its consumer checks.

## 0.57.4

- Judge declared Node parts without an owning package manifest by embedded-script lint coverage through both gate forms. Package-owned parts retain all six obligations. Store detected-part build claims as project-scoped generated outputs while continuing to read existing module build claims.
- Keep Knip workspace configuration at its native level, start architecture graphs from source files, and resolve coverage includes relative to the effective Vitest root so each part's floor measures its sources.

## 0.57.3

- `stack.inline-escapes` now passes and lists generated dependency-cruiser rules in `forbidden`, `allowed` and `required` arrays in its evidence and run notices. Other unread code still reads "not checked"; settings and approval problems still fail with all unread-code notes. Row version: 2.

- Report the planned lint, types, tests, coverage minimum, architecture and unused-code jobs per part with `blueprint parts`, without changing audit verdicts. Name broken project files in ownership errors.

- Share pnpm workspace pattern parsing between project discovery and TypeScript gate checks, recognising block and one-line package lists while preserving quoted items, comments and exclusions.

- Add a stack-neutral ownership engine that finds parts at any depth, records workspace membership, and assigns files to their deepest part. Keep the existing project finder's results and filters while sharing manifest discovery.

## 0.57.2

- Offer to repoint a raw Biome commit hook at `blueprint gate folder-lint`, as a proposal with its own approval (`apply --approve-hook DIGEST`). The ordinary approval never applies it; hooks doing more are reported and left unchanged.

Allow the Node starter to replace an untouched, untracked npm-init manifest only before the repository has history, preserving its name. Keep refusing customized manifests and other dirty targets. Normalize printed tool versions and lock initial mise tools with the same isolated configuration used by the locked install. Recognize Node workspace initialization before mise exists, continue applying repairs when starter generation already satisfies a row, and format the starter's generated configuration before verification. Render codespell in the Node gate and spell only authored files, without descending into installed dependencies. Keep Biome over hidden configuration while leaving generated virtual environments outside its inputs.

- Offer the greeting service only for an untouched `npm init -y` repository; preserve owner files and adopted repositories.
- Set up the working agreement, task tracker, hooks, spelling, tool pins and hidden-file coverage during the first apply.
- Install declared Node dependencies when their lockfile is missing, before rendering the gate; keep install time limits.
- Trial a fresh Node service alongside the Python starter in the release replay.

- Consumer gates inherit immediate cleanup of passed tests' temporary paths in regular, coverage and pytest-cov runs.
- Clean up blueprint fitness observation directories at creator process exit even when pytest session finish does not run; workers leave inherited directories alone.

Affected repos: iorlas.github.io ; the workspace-init hook row now applies to any repository with a Node `package.json`, so a fresh clone installs its dependencies; iorlas.github.io moves from not applicable to not set up until `blueprint apply` adds the SessionStart hook.

## 0.57.1

- Allow cleanup accepts planned entries already removed by floor adoption, while still refusing changed entries and entries that now hide files (shelf-7961).

- Apply formats all tracked Compose files as well as files it wrote, so existing docker-compose variants meet the images gate's format check. Formatting records new receipt ownership and preserves existing row attribution (shelf-0ped).

- Keep node install locks under the worktree's git directory (or a per-folder temporary directory outside git repos), shared by rendered recipes and workspace-init, so concurrent installs cannot make release clean-HEAD proof fail. Preserve stale-holder reclamation and live-holder waiting (shelf-w1ia).
- Explain refused release reuse with a bounded list of dirty paths, the failed git command, or a HEAD change; real dirty trees still refuse reuse (shelf-w1ia).

- Treat `.beads/` as tracker-owned state in hidden-file checks: its exclusions need no owner approval and old allow entries are redundant. Other hidden directories still require approval (shelf-osc1).

## 0.57.0

- Recognise pnpm filter type checks by exact, unique workspace package name (including --filter=name), resolving each program in its package folder. Unsupported selectors and scope flags supply no coverage evidence.
- Apply removes obsolete TypeScript program ledger entries using a strict intersection with the existing record; audit reports stale entries without writing them.

- Suppress TypeScript hiders only with floor-judged config programs whose gate commands preserve the strictness floor and propagate failure. Bare-file commands and unjudged configs cannot excuse exclusions; the unchecked-file ledger is unchanged.
- Keep hiders requiring exceptions when inherited configs are missing or invalid, rather than raising from the hidden-files scan.

- Format Compose files written by apply with the images gate's own yamlfmt configuration before finalizing receipts and verification. A missing or failed formatter rolls back the apply rather than leaving output that fails its format check.
- Refresh formatted files' receipt digests while preserving their owning row attribution.

- Resolve temporary snapshot roots before checking path containment, so ratchet base measurements work on macOS and under symlinked temporary folders. Paths and symlink targets that escape the snapshot remain refused.
- Resolve row-fix and test receipt roots consistently, and keep rewritten Compose Dockerfile references relative to the physical build context when apply runs through a symlinked repository path.

- Preserve Biome exclusions of the task tracker's `.beads` directory when adoption lifts hidden-file exclusions.

- Root TypeScript include/exclude gaps need no hidden-file exception when every affected TypeScript source belongs to a program actually checked by the gate. Unrun configs, excluded files and commands that only inspect configs still leave the gap failing.
- Coverage evidence comes from reached TypeScript programs, without the unchecked-file ledger's loose-file allowance; `--noCheck=value` and inspection flags with values cannot claim a check.
- When the excluding config enables checkJs, including through extends, uncovered JavaScript still requires an exception; programs without checkJs cannot supply that coverage.

- Withhold coverage unit caches and release full-pass evidence when CPU judgments are deferred by machine overload, while returning successful exit status for nonjudgment alone.
- Remove older coverage for a deferred unit's current key so a quiet run cannot reuse it.

## 0.56.2

## 0.56.1

- Affected repos: a2kay, iorlas-task-loop, iorlas.github.io, ogy, yosefactory ; new row `hooks.dockerfiles-only`: a2kay fails it until `blueprint apply` excludes `*.dockerignore` from its hadolint and dockerfmt hooks, the others pass it

- `blueprint apply` repairs existing hadolint and dockerfmt hooks to exclude `*.dockerignore`, preserving comments and other hooks; the audit plan includes the repair and the Dockerfile profile prescribes it. `Dockerfile.<suffix>` images remain checked.
- Ignore-file comments are no longer mistaken for Dockerfile hadolint suppression settings after an image move.
- Release consumer trials stage the upgrade and run the consumer's own pre-commit hooks, including when apply's clean-clone gate passed; a failing commit hook makes the trial red.

## 0.56.0

- Affected repos: a2kay, iorlas-task-loop, iorlas.github.io, ogy, yosefactory ; a2kay fails `layout.root-files-in-config` until `blueprint apply` moves its Dockerfile beside its service, and `stack.dockerfile.ship-updater` becomes absent. The new `gate.input-names` row is not checked in this comparison on a2kay, iorlas-task-loop, ogy and yosefactory (no installed dependencies) and not applicable on iorlas.github.io. `gate.ratchets` now applies to blueprint's own size records: it passes on iorlas-task-loop, ogy and yosefactory, and on iorlas.github.io it failed only because unchanged files were measured as 0, which this release fixes.

Keep unchanged oversized files at their base size without invoking a formatter, including when Node tools are absent from PATH. Growth and hand-raised ratchet records remain refused.

- Reuse repository listings and project discovery within each read-only rule-floor and escape-ledger judgement; refresh them between adoption edits.
- Avoid rereading whole JavaScript and shell files for each ordinary comment when checking Python launcher directives, preserving shebang handling.
- Announce adoption steps before running them and include the captured child diagnostic suffix when the pinned engine times out, preserving all checks and deadlines.
- Keep rendered files out of apply's formatting passes and ship a formatter-stable Biome base.
- Bound first size recordings by formatter-normalized base content so adoption's CSS expansion costs no allowance and handwritten growth remains refused.

- Build dynamic JavaScript expressions from raw tokens instead of recursively expanding dataclass representations.
- Count suppression-capable code as settings debt with code-specific identities and ordinary owner approvals; upgrades adopt only identical historical code, including in previously adopted tools.
- List other code as not read without failing, including generated dependency rules and template-string paths.
- Use positional labels for computed rule names and report computed severities as code instead of dataclass representations.

- Apply discovers committed Vite bundles from literal output configuration or a rebuild-and-directory-diff gate step, reports the evidence, and records the output on its Node module before adoption. Hashed compact JavaScript linked from HTML is required; source overlaps, symlinks, untracked files and mixed handwritten code are refused. Adoption preserves committed bundles rather than rebuilding them.
- Preserve newer stable Biome versions within the supported major, including npm caret and tilde requests with a newer minimum; the rule-floor check accepts the same versions. Existing pins for other adoption tools remain untouched. Older, ambiguous, prerelease and unsupported Biome requests still converge to the floor.
- Tool timeouts and interrupts stop the full descendant tree, including nested tools that start their own sessions, through stream-proc's shared runner. Existing deadlines, captured output, inherited output and Ctrl-C propagation are preserved.
- Preserve JavaScript type-tag JSDoc, compiler and test directives, JSX pragmas, bundler magic comments, source maps and licences read by tools; ordinary prose and unconsumed TypeScript JSDoc remain banned and stripped.
- Adoption writes strong Biome exclusions for proved committed outputs, even without a prior exclusion, and narrows ancestor exclusions to leave handwritten neighbors checked. Bundle exclusions need no hidden-file allow record; obsolete records are removed. Folder checks also exclude proved outputs through their temporary configuration.

- Prefix audit approval digests with `audit-`; stale plain approvals are refused after the bare plan without running the full audit.
- Refuse failed fresh-clone checks before approval matching, naming the failing step and preserving its full log under the real repository's git directory.
- Preserve existing Biome exclusions for explicitly declared generated folders without adding duplicate exclusions during adoption.

- Whole Node test runs require executed tests in Vitest's JSON report and override passWithNoTests when the package has test files, so file and test-name filters cannot silently empty the test step; related runs and packages without test files may still match nothing.
- Coverage units use the Python runner's suite judgment in release runs too: suites without test files remain valid, while emptied suites fail before coverage data or receipts are cached.

- Run Python and Node dependency advisory audits on every gate invocation that includes them, even when the tree or lockfile is unchanged.
- Preserve `outside-files:` reasons for scoped and renamed audit steps so saved gate and step passes cannot skip fresh advisory checks.

- `node-part-contract` judges only imports of a backend part (one that depends on a web framework or exports `./contract`). Importing a library part is an ordinary dependency.

- Keep design-rule seed and lowering plans in stable file order so repeated plans retain the same apply approval digest.

- Keep Dockerfiles, their ignores and smoke scripts beside the service that runs, even with a repository build context.
  Apply migrates existing service images and operational references, checks Compose resolution, preserves shared ignores,
  and reports ambiguous owners, collisions and path-scoped approvals. Gate checks and image approval share context inference;
  image delivery runs the smoke test beside its Dockerfile. Shared deployment files and ownerless images stay in deploy/.
- A deployment Compose file in `deploy/` still finds the healthcheck of an image whose Dockerfile moved beside its service.

- A repo with its own `shell-test` recipe keeps it: blueprint no longer renders a second one over it (`gate.recipe-shadowing`).

- Refuse hand-raised ratchet records against the same base and file moves as the escape ledger, including blueprint's measured sizes.
- Keep existing base allowances; first recordings are bounded by measurements of base content. Without a base, ratchets retain local recording and lowering.

- Node lint also judges design rules, starting with environment reads outside settings modules. Apply freezes existing findings once per rule, including on repos with a rule floor already adopted; subsequent counts only shrink.
- Node gates cover every declared part, with local tool configs, separate input scopes and either independent pnpm locks or one workspace install and audit. Apply declares parts at their manifests and freezes existing lint/type findings in newly covered files; recorded counts only shrink. Existing single-part gate files stay unchanged.

- Node packages with `openapi.json` and an `openapi` script get a dedicated generation check with repo-wide inputs and a locked-install prerequisite; stale output or generator failure fails and the artifact is restored.
- The existing blueprint step detects removal of an enrolled file or script using the Git base. Unenrolled packages render unchanged gates, and dependency auditing is unchanged.
- Deliberate removal accepts an existing dated owner approval for `node.openapi-removal` scoped to the package's `openapi.json`; rejection explains how to request approval.

- Node-only apply creates the Blueprint pin project in `.config/checks/`; audits accept it without overrides, rendered commands select it, and snapshot upgrades discover it. Existing root `checks/` pins stay in place and remain usable without a Python application stack.
- Shell tests under `deploy/tests/`, Bats tests, and adjacent `test_*.sh` / `*_test.sh` scripts are discovered and run by the rendered gate. The scripts lint step already checks these paths. Repositories without discovered shell tests retain their existing gate render.

- Node design detection adds swallowed errors, boolean behavior parameters, fixed test waits and helpers copied across files, using the existing ast-grep scan.
- Copied-helper detection excludes generated headers and direct test-case callbacks, and reports nested copies only when they have partners beyond the enclosing copy.

- Infer Node feature boundaries from web-framework dependencies, file roles and imports; keep services framework-free, enforce layer direction and composition-root isolation, and reject value-import cycles across features.
- Keep database value imports and recognizable query syntax in repositories or database plumbing; allow service transactions and exempt tests.
- Require type-only imports through another Node part's exported contract entry; keep reachable contract files limited to Zod and contract files.
- Resolve relative imports, JavaScript spellings of TypeScript sources and directory indexes without repository configuration. Custom aliases, computed module specifiers, aliased SQL tags, query wrappers and Drizzle's select/insert/update/delete builders escape these syntax-based rules.

- Node coverage design checks freeze one finding per uncounted authored source file. Static Vitest and Vite configs, including root projects, must explicitly include every source; tests, declarations, tool configs and generated outputs are omitted. Dynamic configs report that inclusion cannot be proven instead of silently passing. Tests are never executed to judge coverage inclusion.
- Child process modules may forward the environment through spreads, Object.entries and same-name properties while other environment reads remain findings.
- Node lint shares its file list and scopes discovery reuse to one invocation, so later apply writes remain visible.

- Add a root-service Node starter with Fastify 5, Zod 4 request and reply schemas, a framework-free greetings service, and one HTTP test. Node 24 runs TypeScript directly; pnpm 10, blueprint's Biome and TypeScript bases, Knip, dependency-cruiser and Vitest coverage configure the checks without a build step.
- Recognize dependency-cruiser's three standard JavaScript config filenames as tool configuration rather than application sources requiring test coverage.

- The Node example service has routes, a service and an in-memory repository, and its Biome pin matches the floor. Rendering now removes a justfile import of a blueprint part that no stack renders any more.

- Offer adoption of managed agent docs for hand-written AGENTS.md through the existing plan and digest approval flow, listing missing owner values.
- Preserve existing instructions byte for byte and refuse conflicting agent-doc files; unadopted repos retain their audit and render behaviour.
- Keep optional adoption out of repository state classification and allow unrelated repairs when adoption has file conflicts.

- `blueprint image yes` records owner approval and renders post-merge amd64 image delivery and local `just image-test`.
  Delivery builds once with an SBOM, smoke-tests and scans with checksum-pinned Grype before publishing immutable commit
  tags and Compose, then advances `main`. Published tags skip rebuilding. Homelab deployment needs a separate quoted yes.
  The no-CI checkpoint accepts only the exact managed workflow; authored workflows are preserved. Scan exceptions use
  the existing owner approval commands and require an end date, checked during each scan. Unopted repositories are unchanged.

- Gate input declarations naming no live step now fail with the orphan name and a likely replacement. `blueprint apply` repairs blueprint's known Node step renames, preserving widening globs; adoption records other historical orphans once in the existing shrink-only ratchet, so upgrades stay green and new orphan names fail.

- First setup replaces only untouched uv samples with a tested Starlette service or a hello library, supplies owned agent instructions and import contracts, and plans local tracker initialization and pinned tool installation.
- Release trials exercise a fresh Python package from initialization through apply and its gate; unit tests fake all installation commands.
- First setup activates pinned tools even when absent from PATH, preserves the local runner, and uses the explicit prek GitHub backend on Linux ARM64.

- Docker standard part 3: `blueprint --audit` reports Dockerfile and Compose pins behind the same registry tag over verified
  HTTPS. `blueprint image-update --approve ID --said "<owner words>"` updates only approved references, including safe
  whole-image ARG defaults; stale approvals and unsafe declarations stay unchanged. Private/unreachable registries are
  informational. Own `${IMAGE_TAG}` images are skipped. Newer version tags are not checked or applied; no daily gate or bot.

- ShellCheck now checks ordinary just recipe commands in their declared shell, one logical line at a time, with just prefixes and interpolation handled. Apply freezes historical line-recipe findings once through the existing shrink-only ledger engine; later findings fail, and script-recipe findings remain blocking.
- The generated dependency-cruiser recipe passes its glob as `./*/src` (or `./*.js`), so ShellCheck accepts it.

- `blueprint docker init --project <folder> --command '<executable and arguments>' --health-url <url>` writes a missing
  Dockerfile, Dockerfile.dockerignore and executable `smoke.sh <image-ref>` beside a Python/uv or Node/pnpm service.
  Runtime and package-manager versions come from repository pins; public image digests resolve over HTTPS without Docker.
  `--context <folder>` selects a wider build context; all three files stay beside the service. Existing files are preserved.

- `blueprint apply --approve DIGEST` accepts full-audit plans by rebuilding the audit scope when the bare plan does not match. Only the matching plan's repairs are applied; changed plans still refuse before writing.

- Preserve allowlisted tool, home, locale, cache and credential-free proxy settings in starter release trials without forwarding caller secrets.

## 0.55.0

- `gate.no-audit-leftovers` no longer reports a tracked report that is already missing from the working tree; one still on disk keeps failing.

- Gate rendering classifies files and discovers stack parts once per invocation; its check shares the expected parts between write-protection preflight and drift. Both judgements and their diagnostics remain; subsequent calls rediscover edits made by apply or other writers.

- Biome hidden-file audits inspect nested configs, double negations and CSS/CTS/MTS include gaps. VCS ignore-file filtering needs approval only when Git ignores a tracked Biome-readable file. Apply preserves harmless VCS settings and repairs actual coverage gaps and size limits below Biome's default.

- Hook remedies that wait on the owner's gate-branch decision say so, including backlog hooks, and `apply` runs no row fix for a row held that way. Hook remedies and init plans say that installing or removing hooks changes the git directory every worktree shares.

- `blueprint apply` repairs worktree and task-lock ignore rules, removes tracked audit leftovers without staging, and formats authored justfiles. Row repairs refuse dirty or protected files before writing; deletion content and formatter inputs are covered by the approval digest.

- Knip, dependency-cruiser, typos and Hadolint suppressions use exact rule/file approvals. Dependency-cruiser checks global options and severity downgrades, not authored rule predicates; dependency/build-only paths are exempt. Nonliteral rule predicates do not prevent judging literal settings; unreadable judged settings fail normally with their filename. At each newly judged tool's first adoption, apply may extend an existing record only with identical entries from the comparison base when that base has no record key for the tool. Other tools and subsequent adoption remain shrink-only. Affected current checkouts: a2kay gains its Hadolint ignore; ogy gains eight entries; fda-docs-agent gains four Knip and eleven typos entries, all eligible for initial freezing.
  Plans and apply output list every frozen entry with its rule, file and count, including newly created records.

- Recipe invocation flags live in their own module; rendered recipes are unchanged.

- Gate lowering shares repository discovery and history across its read-only ledger scans, then discards the scan before writing; later invocations see edits.
- Refuse new runtime code under `testdata` or `__snapshots__` and new source symlinks, including linked directories and dangling source links. `blueprint apply` freezes comparison-base paths once in `.config/source-paths.json` and lists each entry; the record only shrinks and redirected links need a new allowance. Real snapshots, data, and conventional fixture/eval samples stay exempt.
- Every authored TS/TSX/CTS/MTS file, including declarations, must belong to a TypeScript program invoked by the gate. Static coverage follows inherited files/include/exclude, relative imports and build references; skipLibCheck stays an owner choice. Apply lists and freezes comparison-base gaps once in `.config/typescript-programs.json`; new gaps need an exact owner approval. Sample data is exempt.

- Affected repos: a2kay, iorlas.github.io ; each name below says what turns red and why. a2kay's Compose and Dockerfile safety rows are not set up and `stack.tool-pins` fails until `blueprint apply` renders the `images` step and pins conftest, and `stack.compose.hooks` becomes not applicable (no separate style-linter hook). The site repo fails `stack.inline-escapes` for TypeScript files that no gate type-checks.

- Preserve the source checkout's origin remote-tracking refs and symbolic origin/HEAD in verification clones and audit snapshots, so stale local branches do not cause false base-comparison failures. Copy refs locally without contacting the remote or changing the source; repositories without origin refs retain ordinary clone behavior.

- Docker standard part 1 (ADR 0044): every Compose repo runs the engine's safety policy from `images`, without a deployed
  trait, and pins conftest. Healthchecks count local Dockerfile inheritance and build targets, including own published
  `${IMAGE_TAG}` images; additions are checked with their main file. The declared-network rule is removed. Dockerfiles
  require numbered non-root final users and keep secrets out of ARG/ENV/COPY; `image-pins` also checks `# syntax=` digests.
  Exceptions use `blueprint exception add override`.
- `blueprint apply` pins an unpinned `# syntax=` line over HTTPS (verified with the system CA bundle), pins and locks conftest
  in an adopted Compose repo, and asks the owner a yes or no, with an end date, for each finding it cannot repair. Published
  `${IMAGE_TAG}` images need no manual pin exemption.
- The `images` step no longer runs dclint; a consumer's own dclint pin and config stay harmless.

- Correct onboarding commands, package paths, strict tracker setup, CLI output claims and test selection guidance; require approval of the full bare plan after approved config edits, and locate the packaged survey and report summary for the blueprint skill.

- Apply names dependency commands as they start and caps each install or lock at 5 minutes, reporting the killed command on timeout. Blueprint test repos fake installers, and a shared test guard refuses real package installs. Setup preserves existing gate installations and inline TOML tool settings.
- First setup of a Python package at the repo root supplies strict test and spelling config, measured coverage at the standard floor, cache paths, module ownership, worktree ignores and pins for the generated gate; already adopted repos keep their plans and verdicts.
- Apply plans and installs the Python and Node gate dev dependencies from release pins, preserving existing declarations and sources.

- Vitest launches reserve the same measured CPU budget and crash-safe worker claims as Python tests and architecture scans, passing the worker ceiling through `--maxWorkers`.

- Shelf release commands collect per-change `changes/*.md` into each releasing package's `CHANGELOG.md` and remove collected fragments.
  Release retries collect new fragments into the same version section. Pending notes in a handwritten `Unreleased` section are refused.

- Refuse unknown `--concern` names with the registered choices before running checks or writing reports; accept valid concerns even when no check applies to the repository profile.

- Supply overridable defaults for the agent docs' decision store, decision index command and render repair command.

## 0.54.0

- Affected repos: a2kay, iorlas-task-loop, ogy, yosefactory ; each fails `hooks.beads-sync` until `blueprint apply`
  installs the new task-sync hooks. The comparison also shows `stack.python-uv.cli-help-tested` as not checked on ogy and
  iorlas-task-loop, and `stack.node.architecture` as not set up on a2kay: it reads each repo without installed
  dependencies and with Python 3.12, which cannot parse ogy's code; a2kay's row passes on its own checkout.
- A task sync is skipped when nothing changed and the last one is under 2 minutes old.
- Audit, plan and apply verification create no commit and run no setup in their scratch copies.
- Narrowing a gate step's inputs needs the owner's approval.
- Test pools are sized on available memory rather than free memory, so a busy file cache no longer shrinks them.
- Import-linter layers contracts show a bounded informational notice for unmapped direct modules, respecting grouped and optional layers and `exhaustive_ignores`. Static file listing only; notices change no verdict, state or exit code. Repositories without layers contracts receive no notice.

- Invalid SDK pins and incomplete direct-script or comment parsing cannot pass their checks. Sample data keeps its authored-code boundary. Unreadable or unparsable test-unit inputs run uncached with their cause; malformed unit manifests report a configuration problem. Failed waiver searches, report reads and engine metadata probes, and conservative report cleanup report their reasons.




- Task sync runs detached: `blueprint task-sync` at pre-push, post-merge, post-checkout, SessionStart and Stop, with
  three bounded attempts and a status SessionStart reports. A tracker failure no longer blocks a code push, and
  `BD_DOLT_PUSH_OPTIONAL` is gone. `hooks.beads-sync` requires the new hooks; `blueprint apply` installs them. The
  gate's `bd lint` is read-only. bd still locks its database while syncing, so a `bd` command can wait for it.
  Unchanged local databases skip sync for 120s after success; local writes and failures still trigger sync.

- Upgrades need less hand repair: the uv tool check reads the Python project's own lockfile; the unused Dockerfile pin checker is no longer copied and apply removes a clean, unused copy; apply repairs the Python pin, uv version floor, bd metrics and session hooks; the shelf-sources remedy names the manifest edits.
- Docstrings with a reader that resolves to them (`__doc__`, `getdoc`, help text, CLI, tool and model descriptions) produce no comment-ban or docstring-style finding, and autofix restores the file rather than change one. Rule names and frozen counts are unchanged.
- A release is compared on ogy too, against each repo's origin/main; every changed verdict needs one line per repo and an "Affected repos" entry here; each release writes a record with smoke, corpus, check-all time and deviations.
- Architecture audits require a real import-linter contract or an error-level dependency-cruiser forbidden rule. Empty configurations and presets whose rules cannot be established report the missing restriction instead of passing on gate wiring alone.
- Status preserves unjudged checks and configuration problems in its state and exit code, and prints every run notice. JSON includes checkpoint verdicts, evidence and remediation. Invalid TOML, unreadable manifests/workspace declarations/coverage floors and failed BDD scenario inspection cannot become empty successful inputs; detection substitutions, text config comparison and missing import-grouping advice explain their cause.
- Node tests run the full Vitest suite, with the configured coverage floor, when a declared non-source gate input changes, including files outside the Node folder. Undeclared documentation still skips; source changes keep related-test selection.

- Module build exclusions share one proof across code inventory, comment policy and hidden-file checks. Unproved,
  source-overlapping or symlinked claims keep their files visible and fail `gate.module-declared`.

- A `detection` approval now affects stack detection only. It no longer turns a folder into sample data, so lint
  floors, frozen settings and inline-silencer rules apply inside it.

- Test unit receipts include static patch targets, path loaders, Python subprocesses and file reads. Unresolved references run every time and report their source location instead of reusing potentially incomplete receipts.

- `blueprint apply` plans and writes missing `[[module]]` declarations for adopted repos with rule-floor records and no modules, without repeating first adoption. Existing declarations remain unchanged; normal approval and uncommitted-file protections apply.
- Clarify fixture moves: inline-silencer and banned-construct checks follow ordinary code into `evals/**/fixtures/**` until the move lands on main. Land the move first. Exact renames cannot establish that code is never imported or executed, so the existing guard remains unchanged.

## 0.53.0

- Release trials retain one locked, registered consumer upgrade outside repositories and reuse it only for the exact candidate, consumer commit, tooling/config and working-tree content. Reruns skip apply after a successful empty plan and retry the consumer check using its existing receipts; stopped steps and surviving processes discard the upgrade. `--fresh` replaces it; preview and evidence-only upgrade runs remain throwaway. Replay version-declaration commits use the candidate's dates.
- Consumer trial and preview scratch copies use `$XDG_CACHE_HOME/sr` (default `~/.cache/sr`), overridden by `SHELF_REPLAY_SCRATCH` outside repositories. Copies are removed on exit; startup sweeps abandoned copies under locks that preserve concurrent runs. Child cache and temporary-directory settings stay unchanged.
- Consumer replay commands, including apply verification, final checks and failure baselines, and release-train guards set `GATE_TEST_PRIORITY=1`. Consumer gates use their pinned gate-runner: priority is guaranteed only after that pin and competing runners adopt the priority-aware release; older pins retain their existing scheduling.
- Apply upgrades and gate lowering remove frozen sample-data counts for every tool using the project's manifest roots, preserving real-code records and pre-push checks.

- Deptry, codespell, inline escapes, shellcheck, size, stdlib-shadow, Biome and TypeScript exclude the same frozen sample-data positions as Ruff and Pyrefly. Empty inputs skip execution; native deptry and Biome exclusions preserve project settings; TypeScript uses the project’s own config and filters fixture diagnostics. Commands stay unchanged when no fixtures are in scope. Real-code silencer counts survive moves into fixtures; secret scanning still reads fixtures.
- Coverage units reuse the Python runner's resource-sized worker pool and serial/quarantine lanes. Coverage from workers is combined under each unit's existing key; subprocess settings, suite reports, fail-fast, random order and isolated CPU-budget reruns retain their behavior. Upgrade blueprint and gate-runner-python together.

## 0.52.0

- Remove the duration test tier: every reached test runs in one pass, including former `long` and `slow` tests. Partial-suite receipt keys expire; there is no slow pass or separate slow receipt. Legacy `test.marks` settings are ignored, reported by `stack.removed-config-keys` and deleted by `blueprint apply`; legacy marker labels stay accepted. Explicit pytest selection remains an override without receipts. Upgrade blueprint, gate-runner and gate-runner-python together; remove custom uses of `--gate-runner-skip-long` and `test-series`.

- Ruff lint and Pyrefly checks exclude frozen sample-data fixtures at repository and project roots, including changed files, staged hooks, workspace members and frozen finding counts. Empty file lists skip the tools; imports from real code remain forbidden.

- Autofix and format preserve sample-data fixtures using repository and project roots, including rule-floor adoption, comment removal, import sorting and Biome writes.
- Gate commands and rendered just recipes remove inherited Git location variables; commit hooks and staged guards retain their alternate index. `GIT_CONFIG_*` remains available for caller configuration and isolation overrides.
- Reuse immutable walk-query results within each audit snapshot while returning independent lists and retaining read tracking.
- Gate-breaking: layout follows manifest roots rather than folder names, rejects code outside roots and unlisted workspace packages, and refuses shapes the gate cannot cover (multiple standalone Node roots, undetected lone nested Python roots, inferred undeclared Python workspaces, workspace members or test paths the adapter omits, and languages without a rendered gate). Python gate steps run per root with separate environments and test receipts; standalone tests include configured pytest paths. Single-root rendered output is unchanged.
- Test repos disable unrelated pytest plugin autoload; slow tests use the repo CPU limit.
- CPU overruns now fail after one isolated rerun in ordinary and release runs; `GATE_TEST_BUDGET` retains only its Hypothesis deadline distinction.
- Release trials compare whole workspace member trees except `tests/` and `CHANGELOG.md`, workspace dependency inputs, whole Node workspaces, trial configuration and the consumer-replay, release-blueprint and workspace helper tool trees. Member manifests and versions count; bump before trialling. Consumer-commit and upgrade checks remain; suite reuse is unchanged.
- Project and stack discovery ignore manifests inside hidden folders, including mise tool lockfiles. Project discovery also ignores manifests in template and vendored folders.
- Package rename proposals accept held sources under both `packages/<old-name>` and the destination parent (`python/<old-name>`), and converge after applying the rename.
- `just check` and `just preflight` first lower repaired escape, construct, setting-ignore and changed-file Ruff counts, before the gate captures its tree. Commit the lowered records with the change. A ledger with new or grown problems stays untouched; pre-push checks write nothing. Other tools' frozen counts and owner approvals keep their existing behavior.
- `agents.worktrees-in-sync` (v4) reports stale work through audit notices without failing the gate; evidence keeps the merge and landing commands.
- Python gate recipes invoked inside a declared uv workspace member select that member, preserving test suite receipts and explicit pytest overrides. Partial checks record no whole-step or whole-gate pass and never judge the workspace coverage floor; other invocation folders and non-workspace projects retain their scope.

## 0.51.0

- The shelf's Python packages live in `python/<name>` and its TypeScript packages in `typescript/<name>`. An upgrade rewrites each shelf source's subdirectory together with its tag; old tags on `packages/<name>` keep working.
- Python projects in a `python/` folder: the agent allowlist runs `just` through `uv run --project python`, the `rust-just` pin is read from that project, and `dep-audit` falls back to the repository's exceptions file.
- The TypeScript `arch` step scans `*/src` in a workspace of members instead of matching no modules.
- A tag-only push finds the tag checker in a stack folder, and stops when there is more than one.
- Frozen findings and exception claims follow recorded renames of rewritten files and moved folders.
- `gate test` no longer lowers the priority of test processes by default (`--nice` still does).
- `gate test-all` allows up to eight test workers when the machine has free CPU and memory.
- The snapshot adds `any-document-store` 0.1.0: a record store with memory and file backends.

## 0.50.0

- Frozen findings follow chained exact renames recorded in commit history after heavy edits, only from a removed base path to a path absent at base; unrelated new files keep zero allowance.
- `agents.gate-allowlist` keeps exact `just check` and `uv run just check` permissions in consumer settings, plus variadic `just test` and `uv run just test` permissions for Python stacks; workspace init includes them in new settings files.
- `blueprint apply <row>` checks only the row it fixes, so it starts faster.

## 0.49.0

- Typecheck receipts cover new Python shebang scripts without re-rendering: source discovery keys every path, while the existing shared package selector still scopes pyrefly (shelf-qoh5.5).
- Hidden module folders render valid just module names while retaining their original filesystem paths (shelf-qoh5.8).
- Docstrings in files the running Python cannot parse are reported as not checked, never as banned docstrings (shelf-qoh5.28).
- Rule floor: listed heavy modules must be imported lazily; their local imports no longer need PLC0415 directives. Other local imports remain forbidden.
- Gate-breaking: `deps` refuses real deptry warnings even with exit zero, preserving both output streams. Host-dependent module-name assumptions remain informational; dependency URL parse failures remain fatal.
- Clone and snapshot trees go to `~/.cache/blueprint-scratch` when the temp directory is `/tmp` (RAM on many Linux boxes); any other temp directory and the gate test temp are unchanged, and abandoned folders are swept in both places.
- Coverage collection keeps readable data when a subprocess leaves an unreadable partial file, reports the rejected file by name, and refuses to judge the floor when any unit has no readable data.

- `just check` runs the `long` tests of a test file you edited; other `long` tests still wait for `test-all` / `check-all`.

- Cancel test steps after lint/type failures while keeping green runs parallel. Normal gates stop at the first test failure; `GATE_TEST_FAIL_FAST=0` restores full runs. Release runs finish all suites. Preserve completed suite receipts and report same-input recoveries as flakes.

## 0.48.0

- **Upgrading needs a folder move in one consumer:** ogy moves `skills/_fixtures` to `evals/skills/fixtures` in the same change as the upgrade. a2kay and fda-docs-agent need no move.
- Release `steps-all`, Python and node `test-all` recipes set `GATE_BACKGROUND=1`; direct Python whole-suite calls do too. With a supporting gate-runner, background/release runs leave the last machine-wide gate and test slot for everyday checks. A one-slot machine has no slot to reserve. Release-train, consumer-replay and clone launches already carry the flag; older runners without background reservation ignore it.
- Ruff checks group files by effective configuration so changed-file lint, whole-repo lint and baseline locks agree (shelf-q8ff). On pin upgrades, apply safely removes unused directives and lowers repaired records automatically using the consumer environment.
- Library repos with several code bases use `python/` and `typescript/`, keeping each workspace and its member packages in that folder. Detection checks every code base, including pnpm workspaces; libraries need no server session.
- Shelf upgrades take package subdirectories from the target engine's release inventory, moving uv sources and direct Git requirements together with their tag when packages move from `packages/<name>` to `python/<name>`.
- Fix: a finishing gate run keeps the lock on its temp folder until the folder is gone, so another run's cleanup cannot remove it first and fail the finished run.
- Everyday tests and hooks inherit gate-runner-python's CPU budget warnings and disabled Hypothesis deadlines. Full-suite and release runs set `GATE_TEST_BUDGET=strict`, retaining both failures; hard process timeouts are unchanged.
- Counted path exclusions matching only project sample data need no approval and their records no longer fail the escapes check; recorded settings follow git renames only when matched files and rule codes stay the same (shelf-qoh5.26).
- Default gate and hook test passes exclude `long`, including the slow pass and coverage units; explicit pytest arguments and release runs retain access to it (`just test -m long`, `test-all`, `check-all`). Default receipt keys include the exclusion policy, and explicit selections ignore receipts. Fully deselected coverage units pass; the coverage runner now forwards its slow-pass selector.
- **Gate-breaking on upgrade:** sample data is recognised only in each manifest project's `tests/fixtures/**` or `evals/**/fixtures/**` (including workspace members). Other `fixtures` and `_fixtures` folders are ordinary code. Comments there are no longer held by a frozen record; comments in sample data are not judged. `layout.sample-data` rejects inbound imports and `conftest.py` or `__init__.py` directly in a fixtures folder; sample-only exclusions need no approval and their allow entries are removed by apply. `evals/` remains optional (shelf-qoh5.25).
- `blueprint exception list/add/yes/no` records overrides, waivers, hidden-files entries and approvals, including import-linter settings, without hand-written records. The owner approves in chat; the agent records their actual words with `yes --said`. New or widened owner claims require that quote; command confirmations bind count and expiry. Existing default-branch approvals remain valid. No environment-variable approval step (shelf-qoh5.23).
- Hidden-files checks recognise generated outputs, declared node builds with a rendered build-check, and `components.json` without an allow entry or the owner's yes. After a successful hidden-file scan, `blueprint apply` deletes redundant and stale allow entries while preserving unrelated bytes; stale entries keep failing until deleted, and mixed entries and builds without a build-check retain their existing requirements (shelf-qoh5.22).
- **Gate-breaking on upgrade:** `BLUEPRINT_OWNER_YES` is gone. A new or widened owner claim needs the owner's words and the claim they approved, recorded by `blueprint exception yes`.
- Rule floor: a Ruff target or pyrefly Python version below requires-python now needs owner approval, including standalone configs and virtual workspaces; generic annotations use Python 3.12 syntax.
- Fix: typecheck receipts include rule-floor records, blueprint settings, `.pyw` files and discovered Python shebang scripts named at render time; scripts receipts include blueprint settings (shelf-qoh5.5).
- Temp folders of a killed gate run or clean clone no longer stay in `/tmp` for good: the next run removes them (a run holds a lock on its own folder; an unmarked one goes after a day).
- Main and slow test passes → one `gate-runner test-series` call holding one test slot, acquired only when a pass has uncached work; receipt keys and test selection unchanged. Fresh-clone gates use `$GATE_BACKGROUND=1`; original hang limits remain active.
- Docstring classification property → serial test lane after a loaded gate exceeded Hypothesis's 200 ms deadline; assertions and deadline retained.

## 0.47.1

- Linked-worktree hooks preserve frozen findings for Python subprojects; root discovery, the shelf-source guard and test children ignore inherited git locations, while staged checks retain the hook's index.

## 0.47.0

- Unused waiver cleanup preserves earlier apply-stage configuration edits, matching unchanged planned tables by checkpoint id and project.
- Plan and apply deletion of unused waiver tables after upgrades, preserving unrelated configuration bytes and retaining waivers whose checkpoints were not judged passing.
- Gate: warnings from `ruff format` and codespell fail even with exit 0; both output streams are kept, including codespell's uppercase decoding warnings (shelf-qoh5.14).
- Shellcheck's rule floor refuses rc settings that narrow or redirect checks. The scripts step rejects `SHELLCHECK_OPTS` and diagnostics on either output stream even when shellcheck exits zero; disable directives remain governed by the escapes check.

- Fix: mise's tool locks under `.config/mise/locks/` are read by no detection or layout row, so a locked npm tool is no longer a node package the repo must spell-check or lay out.
- Fix: `layout.service-structure` no longer counts files under a `[[tool.blueprint.gate.generated]]` output against the folder and line limits; the `generated-<name>` step already holds them equal to what the generator writes.
- Fix: a tasks board stopped right after it printed its url removes its pid and url files.

- **Gate-breaking on upgrade: an owner's yes that the default branch does not hold is refused.** `layout.exceptions-confirmed`, `gate hook` and `gate guard` fail a record carrying `decided_by = "owner"` and `confirmed_on` that is new, or wider (higher count, later or no expiry), than on the default branch. Records already there pass. The finding prints a `yes-id`; the owner, not an agent, accepts it with `BLUEPRINT_OWNER_YES=<yes-id>,...` or lands the record on the default branch. This is a tripwire, not proof of who wrote a line: an agent that sets the variable, commits with `--no-verify` and skips `just check`, or moves `refs/remotes/origin/*` gets past it.
- Fix: `gate comments --fix` keeps the docstring of a `@verb.read` / `@verb.write` function (the `verb` alias of verbs); it was stripped, and the tool lost its description.
- Fix: the plan's throwaway copy of a mise-trusted repo is trusted too, so the pinned blueprint judges the render there instead of falling back to the running engine.
- `just preflight` runs `typecheck` (the packages the change reaches), so a type error shows before the full gate. `apply` renders it into every Python repo.
- `gate test` deletes its temporary test root in a detached process, so a large tree no longer holds the step open; a later run removes what a killed delete left.
- `stack.hidden-files` reads what is hidden once, not three times, so an audit starts fewer `git` processes; `blueprint.testing.Repo` writes its empty git repo itself, with no `git init` and no auto-maintenance.
- **`apply` adopts the rule floor itself when it moves the pin** (also `blueprint gate adopt`): it cuts the settings the floor replaces, pins the missing tools and the floor's Biome, declares modules for code no module holds, strips banned comments, runs the safe fixes and formatters, rebuilds a declared build output and writes the shrink-only records. It also freezes, shrink-only, the oversize files and folders and the schema docstrings it cannot move, and the banned comments in fixture files, which it never edits. The comments row names the call that keeps every docstring before the docstrings it keeps. A Python fixture is linted and never formatted.
- Fix: a key the schema dropped is deleted from `[tool.blueprint]` in the manifest too; the spell step honours codespell's `skip` for a file it names one by one; a node module's declared `build` folder is read by no linter.
- **Gate-breaking on upgrade: an ignore written in a tool's own settings needs a record.** `stack.inline-escapes` now also counts codespell `skip` and ignore words, coverage `omit` and excluded lines, import-linter `ignore_imports`, shellcheckrc `disable`, gitleaks allowlists and `.gitleaksignore`, deptry `ignore`/`exclude`, ruff `per-file-ignores` and pyrefly error switches. Existing ones are frozen once (the rule floor then passes a frozen ruff or pyrefly ignore) with `blueprint gate escapes --lock` (commit `.config/setting-ignores.json`; it only shrinks); a new one needs an owner `[[approval]]` (`rule = "setting:<tool>.<key>=<value>"`, `count`).
- **Gate-breaking on upgrade: TypeScript outside a node module is type-checked** by `js-lint` under the floor's tsconfig, so such a repo pins `"npm:typescript"` in mise. Findings freeze like other `tsc` findings.
- `init` and `apply` write the floor's `extend`/`extends` lines into the repo's own ruff, pyrefly, Biome and tsconfig files and keep what those files add. A setting that weakens the floor is left and reported.
- Fix: the `stack.node.linter` and `stack.node.types` rows accept the same `extends` chains as the floor check.
- Fix: `js-lint` no longer stops on a node module's own `biome.json` ("nested root configuration").

- **Gate-breaking on upgrade: no import cycles between modules.** `just arch` now also runs `blueprint gate cycles`: no two modules of the root packages may import each other, directly or through others, a package and its own submodule and type-only imports included (`acyclic_siblings` does not see the first). It has no setting and no exception. `stack.python-uv.acyclic-siblings` now judges a uv workspace root that holds the import-linter config: its contract covers every member's package.
- **Gate-breaking on upgrade: comment markers are declared by the repo.** `# lossy-ok:`, `# a2effect:` and `# verbs: raw` are no longer built in: declare `[[marker]]` (`name`, then `values` or `names = true`) in `.config/blueprint.toml`, or `gate comments --fix` removes them. `# strict: no -e` is no longer honoured: write the `[[override]]`.
- **Gate-breaking on upgrade: `gate comments --fix` no longer drops text a program reads.** A call that reads a docstring is refused and, while one is, `--fix` removes no docstring: `include(..., group=)` needs `description=`, `Cli`/`cli`/`build_cli(commands=)` needs `command_docs=` (verbs >= 0.8), `check(applies=)` needs `applies_when=`. An Enum, dataclass or TypedDict docstring is `py-schema-docstring`: never removed by `--fix`. A subclass of a pydantic model keeps its docstring. New rule `py-no-doc-assign` bans `__doc__ =`. Plugin checks: blueprint reads `applies_when=`, no longer the predicate's docstring.

- **Fix: asking a tool its version installs nothing.** An audit or `apply` probe through a mise shim over an uninstalled pin downloaded it and rewrote every shim. Probes now run with mise's auto-install off, `apply` asks in the repo being pinned, and pins biome as `github:biomejs/biome`.

- **Code is:** `.py .pyi .pyw .sh .bash .bats .ksh .js .mjs .cjs .jsx .ts .tsx .mts .cts .zsh`, or a shebang with no ending or the executable bit. zsh and unknown interpreters fail `gate.code-owned`: no linter reads them.
- **Every python repo gets the `scripts` (shellcheck) step:** the rendered `workspace-init` is shell.
- **`<folder>/mod.just` is demanded** only of a node project or a module that renders recipes.

- **Gate-breaking on upgrade.** New row `gate.code-owned`: every code file (the list above; hidden folders included) sits in a `[[module]]` of its language. Modules may now be `stack = "shell"`, need no project file, and one folder may hold one per language. The only way out is an owner's `[[override]] id = "gate.code-owned"` with a scope and an expiry.
- **Gate-breaking on upgrade.** ruff, codespell, pyrefly, shellcheck and the commit hook are given every code file by name (`blueprint gate lint|typecheck|shellcheck`), so no `project-includes`, `exclude` or hidden folder hides one. `[gate] lint-paths` is gone and `gate.lint-paths-cover-python` with it. The `scripts` step is rendered wherever a shell file is tracked.
- **Gate-breaking on upgrade.** New step `js-lint`: Biome over the JavaScript and TypeScript the node module's own recipes do not read. It needs `biome` pinned in `.config/mise.toml`.

- Documents are not code: the lint and format steps pass `--extend-exclude *.md` to ruff format, and `stack.hidden-files` lists a python tool's exclusion only when it reaches a Python file. A repo's `format.exclude = ["*.md"]` and its allow entry can go; an entry that hides no Python now fails as stale.
- New row `stack.python.package-folders`: every folder of a root package that holds Python needs an `__init__.py`, because import-linter and coverage skip a folder without one. A root package is one import-linter names, or one a project ships (`src/<name>/`, or a package beside its pyproject.toml; uv workspace members included). No folder name skips a project: a sample project under `tests/`, `fixtures/` or `evals/` is judged too. A repo with a bare folder turns red on upgrade: add the file, or record one `[[override]]` per folder (`scope = "<folder>"`) with the owner's yes. Adding it puts the folder under the import contracts and the coverage floor, which may then report breaks that were there all along.
- Fix: a `lint-paths` / `spell-paths` entry that leaves the stack folder (`../tools`, `..`) matched no changed file, so `just check` printed `skipped` and passed, and a change only there did not start the lint step. Upgrading re-renders `step-inputs.toml`; code outside the folder is now linted, and may be red.
- Fix: a `[[protected]]` pattern spelled with `./`, `//` or `..` matched no changed path, so the file was unprotected.
- **Gate-breaking on upgrade.** `layout.exceptions-confirmed` now runs per commit, not only in the audit, and no override, waiver or `[plugins]` switch reaches it. Besides waivers and overrides it asks the owner's dated yes for: a `[plugins]` switch turning a default-on or detected plugin off, every `[tool.shelf-preset]` excuse, and every `.config/hidden-files/allow.toml` entry (`{ reason = "...", decided_by = "owner", confirmed_on = 2026-12-25 }`). New record `[[approval]]` (`rule`, `file`, `reason`, `decided_by`, `confirmed_on`, and `count` for silencers) in `.config/blueprint.toml`: one rule in one file, never a pattern. An agent never writes `decided_by = "owner"` or `confirmed_on`.

- **Gate-breaking on upgrade.** New sealed row `stack.inline-escapes`: comments that silence a linter (`noqa` and its file-wide forms, `ruff: ignore/disable`, `type: ignore`, `pyrefly`/`pyright`/`ty` ignores, `no_type_check`, `fmt: off/skip`, `isort: skip`, `pragma: no cover`, `biome-ignore`, `@ts-ignore`, `eslint-disable`, `prettier-ignore`, `shellcheck disable`, hadolint `ignore=`, BuildKit `check=skip`, `dclint disable`, the yamlfmt ignore, `gdlint:`, C# `#pragma warning disable` and `SuppressMessage`, `deptry: ignore`, and the gitleaks and codespell allow markers, which count on any line, strings and documents included, as those tools read them) are allowed per (rule, file) only up to the count in `.config/escapes.json` or an owner `[[approval]]`. Adopt: `blueprint gate render`, then `blueprint gate escapes --lock`, commit both. The record only shrinks against the merge-base with the default branch, and records nothing the base did not already hold. A removed silencer or a renamed file needs the lock too. It compares with the merge-base, so a CI checkout needs history (`fetch-depth: 0`).

- Blueprint's own recipes carry no `shellcheck disable` any more: `typecheck` and `deps` pass their package list through pipes, and an image-pin exemption with a `$` is double-quoted. Re-render.

- `stack.python-uv.acyclic-siblings` refuses every way import-linter has to check less: `ignore_imports`, `skip_descendants` or a `depth` below 10 on an `acyclic_siblings` contract, `exclude_type_checking_imports`, a `contract_types` entry replacing the type, a package missing from `root_packages`, and a gate command that passes `lint-imports` a contract or config file. It reads the config the tool reads (setup.cfg, then .importlinter, then pyproject.toml). An exception is an `[[override]]` of the row with the owner's yes.

- New row `stack.python-uv.acyclic-siblings`: each python service package must be named by an import-linter `acyclic_siblings` contract. A repo with import-linter config and no such contract turns red on upgrade; the finding prints the contract to add. A uv workspace root has no service package and is not judged.

- `layout.service-structure`: a failing oversize Python folder's fix now ends with a proposed grouping of its modules, from the imports among them: the widely imported ones as a shared group, the rest by greedy modularity, and the imports that cross groups both ways. Advice only: verdict, ratchet, digest and exit code are unchanged.

## 0.46.0

- Fixes for a fresh clone (found on a2kay): the node `install` recipe no longer returns as soon as `node_modules/` exists. It waits for an install that finished, marked by a stamp keyed on the lockfile and `package.json`, and redoes a failed, killed or outdated one; the workspace init runs the same function. `backlog.no-duplicate-remote` judges the committed (indexed) `.beads/config.yaml`, so the `sync.remote` line `bd bootstrap` appends no longer fails the gate, and the workspace init puts the file back.
- Verdict change (shelf-caap.9): a quoted, past `until` date in an allow file now lapses; it used to stay in force. A repo with such a line turns red on upgrade: renew or remove the line.
- Exceptions of six shapes (override, waiver, ignore, allow, shared, baseline) are read and written through one `ExceptionRecord` (shelf-caap.9).
- The clean-clone check keeps a symlink to a folder in its snapshot and names the failing tests of a red step (shelf-nbmm.221.32).
- The `uv` subprocesses the engine starts keep the caller's GitHub fast-path and mise-trust switches, so a redirected shelf URL is honoured.
- The engine installs from the one `blueprint-engine` package: one git source pins its whole closure (shelf-nbmm.221.33).
- Corpus finding (42 repos, against 0.45.3): no passing row turns failing. `layout.service-structure` passes or is not applicable on four repos, `framework.vite.tests` is not applicable, `stack.shelf-sources` reads failing on a2kay, a2web and homelab (mixed tags), and iorlas-task-loop loses its shell rows (the shell detection change below).

- `typecheck` and `deps` take only `packages/*` folders that hold a `pyproject.toml`: the ignored files a deleted package leaves behind no longer crash `deps-all` with deptry's "no [project] section".
- Deletions (shelf-nbmm.221.6): `framework.vite.tests` is now not applicable (`stack.node.tests` judges the same fact) and its owner card is removed; a Vite folder tested by another runner than vitest no longer fails a second row. The `PYTHONPATH` no-install route is gone from the help, README and skill: run from a shelf clone with `uv run --project <shelf>/packages/blueprint blueprint`.
- A workspace's suite receipts include the test settings (`pytest-args`, `env`, `marks`), from either home: a change reruns the suites instead of skipping them (shelf-caap.12).
- Engine settings have a stack-neutral home (shelf-caap.12): `[gate]`, `[test]` and `[verify]` in `.config/blueprint.toml`, so a repo without Python can set them. `[tool.blueprint.gate/test/verify]` in pyproject.toml is still read; a key set in both fails, naming both. Preflight order and the stack-folder scoping of step inputs are now data on the `Step` record (`quick`, `scope`); rendered output is unchanged.
- One `Step` record (shelf-caap.5, R5; `blueprint.gate_step`, stack-neutral): name, run, doc, reads, needs, `limits` (`max_rss_mb`), `env` (engine or stack), owner, whole form. `render` composes a list of them; images, workflows, guards, `[[generated]]` and the consumer's declared step are built as Steps and written by one recipe renderer, byte-identical for existing repos. Template-backed steps (stack, node, `steps = [...]`) are name-only Steps. Declared step (shelf-nbmm.221.8, T8): `[[tool.blueprint.gate.step]]` (`name`, `command`, optional `reads`, `needs`, `max-rss-mb`, `env = "stack"`) renders `step-<name>` into `steps.just` (`steps-stack.just` for a stack step) and into `check`'s parallel steps, keyed on `reads` in `step-inputs.toml`; `max-rss-mb` wraps the one-line command in `gate_runner capped` (needs a gate-runner with `capped`). Adopting (fda): move the `check-extra` calls into steps, delete `check-extra`, re-render.
- Exceptions (shelf-nbmm.221.4, ADR 0042): bare `blueprint` prints an `Exceptions:` table (also in `--json`): each override, waiver, declared fact and ratchet baseline with who decided, until when, and live or dead (its row passes without it, names no row the repo runs, or it expired). `exceptions in effect: N` counts live overrides and waivers only.
- A declared fact (an `id = "detection"` override) and a `baseline = true` ratchet are not exceptions: `layout.exceptions-confirmed` skips the first, and `gate.ratchets` and `blueprint gate ratchet` no longer demand `until`, `decided_by = "owner"` or `confirmed_on` of the second (still read, ignored). Only a disagreement with a row stays owner-only. `blueprint.ratchet_baseline` is removed.
- Shell detection (shelf-nbmm.218.2): a `.sh` script under a `tests`, `test`, `evals`, `bench`, `fixtures` or `testdata` folder is that suite's data, not repo tooling, so it no longer switches the shell standard on. fda, a2kay and shelf each overrode `detection` for it. Bats tests still count.

## 0.45.3

- Fixes found by applying 0.45.2 to a2kay:
  - The `dev.session-declared` fix (shelf-nbmm.212) failed on a2kay's pinned uv 0.13.0 ("unexpected argument '--git'"). It now runs `uv add --group dev "any-dev @ git+<shelf url>@<snapshot tag>#subdirectory=packages/any-dev"`, a PEP 508 direct reference every uv takes; uv records the tag as `rev`, so the entry is rewritten to the shelf spelling `tag = "..."` and `uv lock` runs after (a new `after` step of a fix). The test runs the fix with uv 0.13.0 against a local git fixture and checks the source with `stack.shelf-sources` and `uv lock --locked`.
  - `framework.vite.surface-integrity` (shelf-nbmm.213) no longer demands `outDir` in the vite config: a config with none builds into Vite's default `dist`, and the row judges only the gate's `--emptyOutDir` rebuild.
- Corpus finding: no row moved from passing to failing. `framework.vite.surface-integrity` moves from not set up to failing on eight repos with a vite config that has no `outDir` (their gate has no `--emptyOutDir` rebuild); a real gap now reported.

## 0.45.2

- `dev.session-declared` (and its `any-dev` fix, shelf-nbmm.209) never fired on a2kay (shelf-nbmm.211): a declared `[profile.frameworks]` (a2kay's `mcp = "backend"`) replaced framework detection wholesale, so the Vite module in `frontend` was never seen and the row was "not applicable". A declared framework now wins over detection of that framework only; every other framework is still detected. The 0.45.1 test passed because its fixture declared nothing.
- Corpus finding: `stack.shelf-sources` moves from not checked to failing on a2kay, a2web and homelab (no passing row turned failing); a real gap those repos now report.

## 0.45.1

- Fixes found by the a2kay upgrade to 0.45.0:
  - `dev.session-declared` has a fix `apply` runs for the dependency half (shelf-nbmm.209): `uv add --group dev --git <shelf> --tag <snapshot tag> --subdirectory packages/any-dev any-dev` in the Python folder, so the source is spelled like every shelf source and `uv` writes the lock. A repo that holds the dependency gets no fix, so a second apply writes nothing. The spec itself stays the owner's.
  - A node module's fresh clone gets its packages (shelf-nbmm.210): the rendered `workspace-init` runs `pnpm install --frozen-lockfile` in each declared node folder that has a `pnpm-lock.yaml` (stage `pnpm install <folder>`, lockfile and manifest in the marker), and the apply's clean-clone verification runs the same command before the gate. Both use the gate's own install command (`node_gate.INSTALL`), so a clone no longer depends on a step's recipe having installed first. Re-render (`blueprint gate render`) to pick up the script.
- `stack.shelf-sources` now reports a real gap in a2kay, a2web and homelab (their shelf sources are on mixed tags); corpus_diff showed it moving from not checked to failing. The remedy is the bare `blueprint` upgrade plan.

## 0.45.0

- The dev session (`any-dev`, `.config/dev.toml`) gets blueprint's half (shelf-81y4.14): a repo that declares the spec renders the `dev` recipe into `.config/blueprint/dev.just` (`just dev` starts the session and prints the urls, `just dev stop|status|restart|logs|open` follow; the recipe runs `any_dev` in the Python module's environment) and one line into the AGENTS block ("Run the app: `just dev up` ..."; the any-knowledge template has a `{{dev_line}}` slot that renders to nothing without a spec). Blueprint never runs the servers.
- Five new rows, all provisional (extracted from one consumer's dev mode, not yet evidenced; a red one is the owner's, its text starts `unproven-standard:`): `dev.session-declared` (a Python module with a Vite module has the spec, a service in each, and `any-dev` in the Python dev group; the fix is a drafted `dev.toml`, not an apply), `dev.no-fixed-port` (a literal port or `localhost` in a dev surface, named by file and line; a Python `DEFAULT_PORT` is product behaviour and not judged), `dev.proxy-from-env` (a Vite proxy target is `process.env.DEV_<NAME>_URL`), `dev.loopback-only` (no `0.0.0.0`, bare `--host`, `host: true`), `dev.state-ignored` (`.cache/dev/` ignored by git). The four judging rows are not applicable to a repo with no spec and no Vite config. New plugin `dev` (default `detected`).

## 0.44.5

- Fixes found by the real ogy and a2kay upgrades on 0.44.4:
  - The shelf-pin move unifies per-package tags (`a2effect-v0.6.0`, `verb-cli-v0.10.0`, `verbs-v0.7.0`, in `[tool.uv.sources]`, `override-dependencies` and `constraint-dependencies`) onto the snapshot tag when the snapshot carries every package at a version at or above the pinned one; the second plan is empty. A package behind the snapshot (or absent) is the one blocked decision: it names the package, its pinned and snapshot version and the step (release it, or keep the pin with a waiver), no longer "mixed tags" (shelf-nbmm.204).
  - `stack.tool-pins`: `unsupported_platforms` in `mise.lock` is a settled state for a platform, and registry backends (`npm:`, `pipx:`, `uv:`, `cargo:`, `go:`, `gem:`, `dotnet:`, `spm:`) carry no per-platform data, so `mise lock` leaves the row green. When the repo tracks files under `.config/mise/locks/`, the printed fix restores what `mise lock` deletes there (shelf-nbmm.205).
  - New row `stack.removed-config-keys` (fixed by apply): a `blueprint.toml` key the schema dropped (`agents.hot_files`, `agents.core`) is named with what replaced it and `apply` deletes it, instead of a plain unknown-key error. A key that was never valid still errors, now naming the nearest valid key (shelf-nbmm.206).

## 0.44.4

- Fix: the import sort after a rename and the lint over newly covered Python paths ran `uv run --project <folder>` inside that folder, so a Python stack below the root failed with `Project directory backend does not exist` and apply put everything back (a2kay on 0.44.3, run from another checkout with `--repo`; shelf-nbmm.202). They now pass the project's absolute path, and the commands a card prints start with `cd <folder> &&` so they work from the repo root.

## 0.44.3

## 0.44.3

- `apply` sorts the imports of the files the rename rewrite touched, with the repo's own ruff (`uv run --offline --project <folder> ruff check --no-cache --select I --fix-only <files>`), in the same transaction: a moved `from layered_config.env import ...` no longer leaves `unsorted-imports` for the lint step (shelf-nbmm.201). Ruff not runnable: every file is put back and a card names the command.
- `gate.checkers-wired` follows a checker run as a package module (`python -m blueprint.recipes.check_dockerfile_pins`, what the rendered `images` step runs) as well as by file name, so a `tools/check_*.py` copy the gate reaches through a step is no longer reported as never run (shelf-nbmm.192).

## 0.44.2

- A renamed shelf package moves in one apply (shelf-nbmm.196): the source key, the dependency string and the `packages/` folder are approvable edits the rename map derives, and every import of the old module (`settings_base` -> `layered_config.env`) moves by its module name alone (rows `stack.shelf-renamed-imports`, fixed by apply; `stack.shelf-renamed-imports-by-hand` for a submodule or string site, which blocks the pin move with `file:line` steps).
- New row `gate.test-reads-match` (shelf-nbmm.197): names each test-unit `reads` glob that matches no tracked file below its module folder, with the glob that would match.
- `workspace-init` excludes bd's dolt remote branch from every fetch; the agent-briefs template carries the coordinator merge checklist.

## 0.44.1

- Fixes found by the real fda-docs-agent and ogy upgrades (corpus diff against 0.44.0: no row moves from passing to failing; `stack.shelf-sources` reads "not checked" at the base tag and fails a2kay, a2web and homelab, already listed under 0.44.0):
  - A pre-push of only tags runs the tag check (`tools/tag_check/tag_check.py --tags`), not the whole gate; the gate-runner verb moved into its own module. Every consumer inherits it with the gate-runner pin (#561).
  - The shelf-pin move retags a direct shelf Git requirement wherever it sits: dependency lists, `override-dependencies`, `constraint-dependencies` and dependency groups, through one rewriter (#562).
  - `stack.hidden-files` fix: the repo's own Biome formats the config the fix wrote, and the lint autofix names the config file (#563, shelf-nbmm.195).

## 0.44.0

- Merged PRs 537 to 556, by what a consumer sees (2026-12-20; corpus diff against 0.43.13: no row moves from passing to failing; the rows that now fail are listed under Verdict changes):
  - Breaking: shelf package `settings-base` is renamed `layered-config` (`settings_base` imports become `layered_config.env`). A consumer pin of `settings-base` is a blocked decision in the Plan and the whole `apply` refuses until the owner migrates, drops or waives it (#523, #556, shelf-nbmm.187). `just tasks` takes no `port` parameter and no `--port` (see below). Recipes of the rendered gate: `typecheck` is scoped to the packages the change reaches, `typecheck-all` is the release gate (#537).
  - Verdict changes (new or widened rows; fail a repo from its next pin bump, ADR 0018): `layout.stacks-in-own-folders` treats several code bases of one stack beside a root service as one stack, fixing false positives in 5 corpus repos (#552); `stack.node.tests` now fails where a runner is missing (a2sdlc-security-eval, full-stack-fastapi-template, iorlas-perform, novnc); `gate.module-declared` now fails digital-battery-passport and iorlas-canvas; `stack.shelf-sources` is now checked and fails a2kay, a2web and homelab; `gate.recipe-calls` no longer reads a steps label as a blueprint call, `hooks.entry-is-the-recipe` has a fix and reads uv flags in any order (#544); the recipe gate entry keeps `--frozen` in both uv run calls (#545).
  - Apply and verify: `apply` is one transaction, a failed apply restores the whole tree and prints no "reconciled" lines (#541, #542); it ends with the pinned blueprint's own render, and plan, init plan and migration convergence judge the render with the repo's pinned engine (#541, #542); it verifies once after its last write and reports the seconds of each stage (fda-docs-agent 1732 s to 739 s), names both clean-clone passes and why the second ran, keeps the verify log and prints the reason as an `apply: verify:` line (#542, #544, #545, #556); row excuses can no longer mask the verification, and a missing template package is a named error (#556); a blocked shelf-pin move refuses `apply` as a whole and the Plan names the blocked decision, and the receipt must match the disk (#556); the failing-row list leaves out audit-only rows (#545).
  - New: `apply` writes `.config/blueprint.receipt.toml` (path, hash, row, version) inside its transaction, and `blueprint classify` reports generated, merged and hand-set lines and edited or stale files without markers; a second apply writes zero files (#548, shelf-nbmm.172). Text output always prints the Digest and what unblocks blocked rows; bare `blueprint` and `relay` diagnose an untrusted mise config before any shim call, and `skills/blueprint/trust-first` is an opt-in launcher that does the same (#540, #541). Owner cards of the audit name their rows, lint covers newly covered code after apply, and the Biome includes fix is formatted (#556).
  - Tasks and gate recipes: `just tasks` binds its own port (stable per worktree), prints it and writes `.cache/tasks-board.url`; `just preflight` is a new recipe; whole-repo arch rules moved from pytest into `arch-scans` (#555, shelf-81y4.1, .9). Gate cuts: render reads under one tree listing and doc names skip the fact scan (#552).
  - Shelf packages: `any-dev` 0.1.0 (held loopback ports, `preferred_port`, descriptor handoff) and `stream-proc` 0.21.0 `spawn_leader` (#555); `any-agent` 0.41.0 opt-in fresh Codex rate-limit read, `Harness.quota(..., refresh=True)` (#546).
  - Tooling: `consumer_smoke` follows the rename map, audits the consumer's own git sources and names the consumer's own findings; the reads audit judges per test file and a leaked monkeypatch is fixed (#554). Clean-clone trust scope pinned with cold-clone timing evidence (#507, shelf-nbmm.3); proof runs on fda-docs-agent, ogy and a2kay (#511, #512, #514).

- `just tasks` no longer takes a fixed port 3100: the board binds its own on 127.0.0.1, a number stable per worktree path (21000-28999) or the next free one, and prints it and writes `.cache/tasks-board.url`; the `port` parameter and `--port` are gone, `--prefer` names the first port to try (shelf-81y4.9).
- Owner decisions D1, D2b, D2c, D3, D5 (2026-12-20, shelf-nbmm.180), from the first real node consumer's audit:
  - `layout.service-structure`: a tool's dotfile config (`.dependency-cruiser.cjs`) is not source outside `src/`.
  - `stack.hidden-files`: never lists a lock file, a tool's own config or an exclusion matching no tracked file; `apply` now fixes the real holes (Biome `includes` gains the code folders it missed, a ruff exclude of a node folder or `node_modules` goes).
  - `framework.vite.tests`: with no test runner at all it is not applicable and `stack.node.tests` names the gap, so one missing runner fails one row.
  - Profiles earn `evidenced` by one rule, worded once: a second repo runs the set red and green through its own gate; a scratch-repo planted-red test covers the node profile. Shell stays provisional.

- Merged PRs 500 to 536, by effect on a consumer (2026-12-19; each line cites its PR):
  - New rows: `tools.prek-only` fails husky, lefthook, simple-git-hooks, pre-commit and `.githooks`, fix removes them and runs `prek install` (#502, shelf-nbmm.133, .135); `stack.python-uv.locked-parity` fails only a tool locked below the advertised version, versions generated from the shelf lock (#501, #503, #506); `gate.check-managed` fails a hand-written `check` recipe, the Plan lists the migration, no override excuses it (#525); `agents.read-only-allowlist` needs the read-only rules in `.claude/settings.json` `permissions.allow` (#509, #528, #532); the six `framework.vite.*` rows get standards (#522); `stack.tool-pins` fails a tool locked for fewer platforms than the lock's others (#517); a `[[ratchet]]` baseline needs `until`, `decided_by = owner` and `confirmed_on` (#504, #506).
  - Plan and apply: the Plan judges the repo as apply would leave it, in a throwaway copy, so plan 1 equals plan 2 (#524); it audits once and re-judges only checks that read a written file (#530); apply reconciles legacy headerless parts, drops dangling justfile imports, says "nothing to write" when only blocked items remain, and writes the SessionStart `workspace-init` hook (#515, #520); progress lines per stage, one line naming `mise trust` for an untrusted config, every next step prints its digest (#518); `--audit` runs audit-only rows in a throwaway clone, the rows that stay live are named, checkout proven byte-identical (#513, #527); the not-run summary is split by cause (#501); upgrade-path and render leftovers fixed (#505, #533); plan and migration defects, one TOML shape reader (#536); one whole-string version grammar, a one-scalar `[tools]` table no longer skips the rest (#510).
  - Allow rules: `permissions.allow` is the read class of a packaged tool manifest for the detected stacks; the deny rules added in #532 were removed again by owner decision (#536).
  - Gate speed: green gate prints one line, red prints only failing steps, `GATE_VERBOSE=1` restores the long output (#497); four CPU cuts, blueprint step 16.4 to 8.0 CPU s, deps-all 51 to 38 (#529); one `git ls-files` per audit, `just fix`, three whole-repo scans move to the arch-scans step (#536); `just check` starts nothing on a receipted clean tree and the post-merge gate hook is gone, pre-push is the one hook gate (#535); hermetic apply-plan tests, 240 to 107 CPU s (#531).
  - Docs and commands: agent docs reworded so a small model reads them, `rg` not `grep` in the AGENTS block (#534); gate docs pin `MISE_IGNORED_CONFIG_PATHS` on the clone install (#517, #526); `just tasks` and `tasks-stop` rendered for repos with `.beads` (#519); `blueprint relay --row ID` prints a failed row as ready-to-file shelf bead text (shelf-nbmm.12).
  - Shelf packages: `layered-config` gains `extends` (relative paths, ordered merge, cycle and depth refusal naming the chain) and `Loaded.origin_of` (#500); `layered-config` absorbs `settings-base` as `layered_config.env`, and `settings-base` is now a re-export shim that depends on `layered-config` (#523); `stale-pins` report for tool floors more than one minor behind PyPI, `just stale-pins` (#516); `any-agent` 0.40.2 classifies xAI dead-login words as `logged_out` (#521); `tools/roadmap` moved into blueprint as `blueprint.tasks_board` (#508, #519).

- New rows and fixes from parallel tracks (2026-12-18): `layout.service-structure` (per service: a folder over 25 files fails, a file over 500 lines warns and over 800 fails; Python `src/<pkg>/` with tests beside it) and a tooling-only manifest is no stack (shelf-nbmm.101, .112, ADR 0043 proposed); `gate.ratchets` with `[[ratchet]]` and `blueprint gate ratchet [--lock]` (.108); `agents.workspace-init-hook` and a rendered `workspace-init` run at session start so a fresh worktree is ready for `just check` (.104); `hooks.entry-is-the-recipe`, hook entries carry `--project <folder>`, `blueprint gate test` is allowed at commit (.123, .125, .128); `gate.no-audit-leftovers` matches only the audit's own header, unit `reads` globs skip caches, clean-clone reports queued seconds (.124, .126, .127 in part); the gate prints one line when green and only failures when red, `GATE_VERBOSE=1` restores the old output (.130).

- `apply ROW` retires: a failing row's install fix (`stack.node.coverage`, `tools.biome-only`) shows as a diff in the Plan of bare `blueprint`, is part of its digest, and `blueprint apply --approve DIGEST` runs it. The verbs are now bare, `apply --approve`, `relay`, `gate` (shelf-nbmm.122).
- `upgrade` retires: a stale shelf pin shows in the Plan of bare `blueprint` and `blueprint apply --approve DIGEST` moves it with the files (pins first, then the render). `apply ROW` stays (shelf-nbmm.122).
- Removed the verbs `init`, `check` and `plan`. Bare `blueprint` reports (State, Detected, Plan, Not run, Next) and `blueprint apply --approve DIGEST` writes. `check --brief` is gone; `upgrade` and `apply ROW` stay until the shelf-pin migration moves into `apply` (shelf-nbmm.121).
- Beads and git hooks are settings, not flags: `[settings] beads = true` and `no-hooks = true` in `.config/blueprint.toml`, read by bare `blueprint` (Plan) and by `blueprint apply`. Bare `blueprint` takes `check`'s `--concern`, `--list [PREFIX]` and `--write`, ahead of retiring `init`, `check` and `plan`.
- Bare `blueprint` prints the state (new, current, stale), what it detected, the plan, what did not run and the next command, with a plan digest; it writes nothing. `blueprint apply --approve DIGEST` writes exactly that plan (init writes, render, hook config), overwrites an agent doc the plan showed as hand-edited, keeps the repo's config, and refuses a changed plan or uncommitted work in `.config/blueprint/` and `docs/agents/`. The `init`, `check`, `plan` and `upgrade` verbs stay until the follow-up retires them (docs/missions/blueprint-next/cli-design.md).
- `tools.locked-tools` fails a gate recipe of a Python stack that fetches a tool at run time (`uv tool run`, `uvx`, `uv tool install`, `pipx`, `npx`, `pnpm dlx`); the python-uv profile no longer accepts `uv tool run ruff@x` as the gate running ruff: ruff is a locked dev dependency run as `uv run --locked ruff` (ADR 0024, amended 2026-12-18).
- `stack.hidden-files` leaves audit-only and runs in `just check` (~0.6 s on the shelf): a new ignore that hides a file from the lint or type gate with no written reason now fails at commit, not at the next `/blueprint` audit.

## 0.43.13

- `.claude` (Claude Code session worktrees) joins the skipped folders of detection (`SKIP_DIRS`) and gate-unit discovery.

## 0.43.12

- Detection: the shell stack is found from `*.sh` and `*.bats` files at any depth (it was `*.sh` down to depth 3 only); a lone short
  wrapper with no bats is still no stack. A repo with scripts deeper than depth 3 and no shallower one now gets the shell stack and its
  `stack.shell.*` rows; except a path with `[[override]] id = "detection"`. Corpus: no row moved in the four repos on this machine.
- `blueprint gate render` now honours detection overrides, as the check always did: an excepted path no longer renders its stack part.

## 0.43.11

- Verdict change: `layout.blueprint-toml-in-config` now fails a repo that keeps its state in `docs/blueprint/blueprint.toml`
  (`.config/blueprint.toml` is the one location, shelf-nbmm.2). Corpus repos a2kay and iorlas-task-loop move theirs with
  `git mv docs/blueprint/blueprint.toml .config/blueprint.toml` when they adopt this release.
- gate-runner: a gate queued behind the one-gate slot records the tree it judged, so an edit during the wait no longer voids the
  green record and makes the pre-push hook run the whole gate again (ogy-3o42m); a failed step's block prints whole, never split
  by another step's line (shelf-1sgi).

- Include deletion, rerender and git-diff advice in part refusals; protect `step-inputs.toml`, name module destination collisions,
  and cache historic bases once. The six historic bases are shelf renders: no consumer base matches; consumers pinned before
  `14581e0c` must reconcile `base.just` once; a headerless `step-inputs.toml` that differs from the new render is refused once
  and must be reconciled the same way (move any custom input to `.config/gate-inputs.toml`, delete the file, rerun render) (shelf-nbmm.51).
- Refuse unreadable AGENTS.md without a traceback; align render/check refusal exits and legacy hints, inspect only linked
  templates for audit notices, derive doc subjects from the manifest, and share agent-doc test setup (shelf-nbmm.48).
- Keep impact certain when target dependencies repeat lock-recorded edges to omitted empty or nonexistent extras (shelf-nbmm.53).
- Refuse upgrade previews and approvals with hidden index flags; strip injected Git configuration, fall back from unsupported
  fullfsync, retain exit 0 on closed output pipes, report interrupted failed recovery as exit 3, and validate informational entries
  through the shared preflight (shelf-nbmm.49).

- Detect dotted shelf source keys and table headers in malformed UTF-8 and UTF-16 manifests.
- Block every manifest over 2 MiB when shelf use cannot be ruled out, naming the file and byte limit.

- Reject invalid migration scope and approval types, require blocked-entry decisions, and validate unique matching snapshot/identity
  keys at construction (shelf-nbmm.40, shelf-nbmm.46).
- Hide approval digests and migration asks while blocked, close snapshot descriptors on every failure, and keep normalized root-only
  pin advice among init suggestions; digests bind device/inode and apply only to their producing checkout (shelf-nbmm.46).
- Block absent extras introduced by root and target requirements; preserve informational lock-recorded registry omissions.
  Cache impact closures on demand and bound invalid-requirement IDs with stable digests (shelf-nbmm.45).
- Scope absent-extra uncertainty to shelf-reaching lock closures, retain known edges after malformed metadata, and stabilize
  invalid-requirement identities; reject direct policy aliases and document requirement tracing leniency (shelf-nbmm.45).
- Preserve stage failures with broken stderr and bound clone heartbeat shutdown; verify real event shutdown and cadence (shelf-nbmm.47).
- Keep raw shelf detection aligned with parsed source and direct URL signals, including initial `shelf` path segments and `yoselabs` URLs.
- Ignore nonmembers without shelf use, treat workspace exclusions as standalone owners, and isolate nested membership blockers.
- Cap manifest reads at 2 MiB, refuse external manifest symlinks without reading them, ignore dangling links with no shelf bytes,
  and report one depth-limit blocker per subtree that could contain manifests (shelf-nbmm.41, .44, .46 C4).
- Block unusable manifests with variant shelf references using parsed classification and conservative token scans; report invalid
  workspace globs and truncated walks, and refuse ambiguous membership at the nearest enclosing workspace (shelf-nbmm.41, .44, .46 C4).
- Scope shelf discovery to declared uv workspace members (including glob exclusions and stale member locks), preserve source spelling
  by key, isolate decision IDs, omit no-op rename edits, and expose invalid tags. Bound manifest walks to 32 levels; unreadable or
  invalid manifests block only when raw bytes signal shelf usage, with the actual cause reported (shelf-nbmm.41, .44, .46 C4).
- Package deterministic release inventories, validate JSON round trips and removals, and refuse stale inventory when tagging (shelf-nbmm.43).
- Hash rendered just parts using the agent-doc body digest; keep edited or ambiguous legacy parts and refuse render/init before
  any writes. Adopt exact legacy bodies (including six tracked historic shebang bases, with producing commits in
  `src/blueprint/shebang_bases.toml`), roll unedited parts forward, and remove only unedited stale parts. An old-folder
  headerless part may be removed when byte-equal to its new-folder render. Refuse case-variant name conflicts before writes;
  init validates the full planned render, including removals, before moving state or writing the manifest (shelf-nbmm.29).
- First upgrade: apart from the exact historic bases above, every consumer part without a hash header whose render changed
  exits 2 and must be reconciled once. Inspect `git diff` first if unsure, keep custom recipes in the repo's own justfile,
  delete the reconciled part and rerun `blueprint gate render`. CRLF/autocrlf checkouts count as edited; comparisons use exact bytes.

- Pin typed render failures for library callers and exit-2 translation with the same diagnostic at the CLI (shelf-nbmm.20).
- Refuse unsafe hook installs, preserve setup without Git, and validate nested render plans and symlinks (shelf-nbmm.34).
- Respect uv workspace boundaries, user discovery settings and fixable render drift during recoverable upgrades (shelf-nbmm.5).
- Fix upgrade lock ownership, child environment, interrupted reruns, diagnostics and complete file rollback (shelf-nbmm.5).
- Complete approved upgrades with per-owner lock/sync, render, verification, timings and file rollback (shelf-nbmm.5).
- Print fresh-clone stage results and elapsed seconds as each ends, with still-running notices every 30 seconds (shelf-nbmm.30).
- Keep invalid UTF-8 agent-doc manifests on the exit-2 refusal path before render or init writes, with a concise manifest diagnostic (shelf-nbmm.27).
- Refuse render and init before any write for ambiguous linked or stale legacy docs; adopt only exact matching legacy bodies (shelf-nbmm.28).
- Name unreadable templates and directory AGENTS.md failures without tracebacks; keep unavailable-template notices out of check's exit-code problems (shelf-nbmm.32).
- Read and validate every linked template before writes, including bad UTF-8, denied reads and missing stack templates absent from the manifest (shelf-nbmm.23).
- Preserve scoped overrides when their checkpoint is unchecked instead of recommending deletion without a judgment (shelf-nbmm.22).
- Verify clean git HEAD recovery before upgrades; write before shortening, fully flush on macOS, report failed restores as exit 3, and make approval replay and previews precise (shelf-nbmm.5).

- Add digest-approved `blueprint upgrade` with descriptor-validated in-place writes, in-process rollback and idempotent replay; lock/sync/render follow in slice 5b (shelf-nbmm.5).

- Rebuild migrations before approval, bind parsed bytes and file identities, reject linked paths and split workspace decisions, and remove init's obsolete pin writer (shelf-nbmm.39).

- Include discovered migrations and byte-bound approval digests in plans; add read-only patch preflight and preserve held pins in init (shelf-nbmm.39).

- Block missing selected-extra metadata and invalid rename policies; preserve live package changes, reject comparison-key collisions and name incomplete lock entries (shelf-nbmm.38).

- Fix extra selection certainty, missing conditional closures, shelf-specific fork detection, exact repository matching and release policy/manifest validation (shelf-nbmm.38).

- Fix release impact traversal for conditional shelf paths, selected extras, dependency dev groups, source identity, renames and resolution forks; validate removal policy and unknown digests (shelf-nbmm.38).

- Add pure release inventory and scoped runtime/tool impact projections, with content digests and explicit uncertainty blockers (shelf-nbmm.38).

- Refuse no-op and invalid UTF-8 snapshot edits, verify original byte ranges, and share a Blueprint exception base (shelf-nbmm.37).

- Add pure snapshot patches that verify selected TOML string tokens and preserve every byte outside approved spans (shelf-nbmm.37).

- Breaking change: `.config/blueprint.toml` is the canonical state location. `blueprint init` moves a single valid legacy file losslessly as its first write, after every preflight passes, so protected-file tables name the canonical path on the first run. It refuses symlinks, non-regular state paths, conflicting locations, malformed TOML, unwritable move targets and a `.config` symlink resolving outside the repo, with exit 2; move I/O failures also exit 2 before later setup writes. Waiver, override, plugin and edge audit problems do not block init. When moving state with `[[protected]]`, init prints `BLUEPRINT_PROTECTED_APPROVED=<old path>,.config/blueprint.toml` for the owner to supply when running the gate; protection is unchanged. `layout.blueprint-toml-in-config` now also fails `docs/blueprint/blueprint.toml` and non-regular or symlinked state paths (enforced from the pin, ADR 0018); consumers must move state or waive the checkpoint when bumping. Skill and agent templates name the canonical path; waiver instructions include `since`, and the skill catalog names `.config/blueprint/reports/`.

- Add read-only shelf source discovery and migration blockers across Python projects, using target rename/removal policy without resolver calls (shelf-nbmm.36).

- Add typed migration plan entries, blockers and a deterministic digest for supplied proposals; validate kinds, statuses and approval
  decisions, freeze supplied lists and preserve legacy empty output without migration work (shelf-nbmm.35).

## 0.43.10

- Fix: init preflights preset-dependent gate parts and every later setup target before its first write, refusing read-only targets with a relative-path diagnostic and no tree changes (shelf-nbmm.33).
- Fix: keep stale-doc drift visible regardless of write permissions. Preflight planned agent-doc, gate-part, justfile and AGENTS.md writes before render or init mutates the tree; I/O diagnostics no longer recommend rendering, and init preserves unrelated import failures (shelf-nbmm.31).
- Fix: template notices cannot crash `check` or `plan` on unreadable AGENTS.md; manifest read errors use the unavailable-template diagnostic. Markdown reports each notice once, as plan output already does (shelf-nbmm.21).
- Fix: preflight linked agent docs and stale-doc removal permissions before render or init writes. Report concise relative-path I/O errors without tracebacks, and recheck stale docs before deleting them to preserve intervening edits (shelf-nbmm.31).
- Fix: unreadable stale agent docs (invalid UTF-8 or read errors) are reported with the filename before render or init writes anything. Drift reports the same error without a traceback; readable stale docs retain their existing removal and edit-preservation behaviour (shelf-nbmm.26).
- Fix: `blueprint check` and `blueprint plan` report the exact unavailable agent-doc template diagnostic when the agents block is on, including missing packages, missing files and invalid manifests. These notices leave checkpoint verdicts, exit codes and the checkpoint set unchanged (shelf-nbmm.21).

## 0.43.9

- Fix: fresh-clone findings include ordered wall timings for cloning, LFS, each bootstrap command, and the gate, including failed or timed-out stages. The budget still covers only the after-clone steps and gate; clone and LFS timings are additional evidence. Bootstrap retries count toward their stage (shelf-nbmm.30).

- Fix: invalid UTF-8 in the agent-doc manifest raises `ModuleNotFoundError` with the invalid-manifest diagnostic; `gate render` and `init` exit 2 before any write (shelf-nbmm.27).
- Fix: drift for legacy agent-doc headers warns that hand edits cannot be distinguished from template updates and asks for reconciliation before rendering. One-time adoption is unchanged. Regression coverage verifies damaged hash headers are reported and preserved, whether linked or unlinked (shelf-nbmm.28).

- Fix: agent docs carry the first 16 hex characters of their rendered body's SHA-256 in the header. `gate render` preserves files edited since rendering, including unlinked files; `gate render --check` reports reconciliation instructions and fails. Unedited template updates are reported as outdated and rewritten; unedited unlinked docs are removed. One-time adoption: legacy headers without a hash retain the old overwrite/removal behaviour on the first render, which adds hashes to linked docs. Reconcile any existing hand edits before that first render. Headerless hand-written files remain untouched (shelf-nbmm.19).

## 0.43.8

- Fix: an override cannot turn a not-checked checkpoint into a pass. Unscoped overrides now excuse only failing or not-set-up rows; unchecked rows keep their verdict and, unless they are a blueprint gap (which never counts), make the exit code 2 when no other failures are present. Scoped overrides, expiry and ADR justification rules are unchanged.
- Fix: `gate render` and `init` validate agent-doc templates before any write: missing any-knowledge, `agents-md-block.md`, `agent-docs.toml`, or a required or unknown doc template linked by the current or rendered managed block fails with the missing file names and pinned-environment repair command. Malformed manifests fail with the manifest filename and problem before any write: required and retired must both be arrays of unique strings with no overlap. The manifest shipped with any-knowledge declares required and retired docs: a retired link in the old block no longer blocks rendering; its header-marked generated doc is removed, while hand-written files are preserved (shelf-nbmm.25). Check mode reports unavailable templates instead of stale docs; complete template sets still remove unlinked generated docs. Library rendering raises `ModuleNotFoundError`; the render CLI reports it with exit code 2, as init already does.

## 0.43.7

- Fix: `agents.instructions` accepts an optional regular `CLAUDE.md` containing only `@AGENTS.md` and trailing blank lines, with `AGENTS.md` remaining the single source of instructions. Extra text, copies, symlinks and a missing `AGENTS.md` still fail. Remediation now prescribes the import-only pattern; no `CLAUDE.md` remains valid.

## 0.43.6

- Fix: `stack.tool-pins` and `stack.mise-no-ranges` share one version-exactness helper and accept `pipx:`/`uv:` Python pins with any number of release components, including the published `pipx:import-linter = "2.15"`. Exact PEP 440 pre/post/dev/local versions are accepted; ranges, wildcards, `latest` and empty versions fail. Other ecosystems keep their existing three-component rule. No dependency added; checks stay offline.

## 0.43.5

- No change to blueprint. Cut so a consumer can pin every shelf source at one tag that carries `verbs` 0.5.0 (`verbs.contract`) and `lean-wire` 0.6.0 (`lean_openapi`).

## 0.43.4

- No change to blueprint. Cut so a consumer can pin every shelf source at one tag that carries `asgi-gate` 0.5.0 (`BrowserGuard` `link_match`).

## 0.43.3

- No change to blueprint. Cut so a consumer can pin every shelf source at one tag that carries `asgi-gate` 0.4.0 (`ResponseOnceMiddleware`).

## 0.43.2

- No change to blueprint. Cut so a consumer can pin every shelf source at one tag that carries `asgi-gate` 0.3.0 (`BrowserGuard`).

## 0.43.1

- Fix: a node module's recipes name the Python project by its path from the node folder. With `backend/` and `frontend/` as siblings, the rendered `test`, `test-all` and `dep-audit` ran `uv run --project backend` inside `frontend/` and failed with `Project directory backend does not exist` (found by a2kay on 0.43.0). They now render `--project ../backend`; Python at the repo root still names no project. New helper `profile.python_stack_folder`, shared with `render`. A consumer with a Python folder below the root runs `blueprint gate render` once.

## 0.43.0

- Node stack: new step `dep-audit` (`ui::dep-audit`, flat `ui-dep-audit`), the twin of python's. It runs `uv run python -I -m blueprint.node_audit --repo <repo root>` in the node folder, which runs `pnpm audit --json` over `pnpm-lock.yaml` (pnpm only, no install: the step does not wait for `ui::install`) and judges the report like `dep_audit` does: an advisory fails unless an `[[exception]]` names its `package`, `version` and `ids` (GHSA ids) with a `reason` and an `until` date; past `until` the entry covers nothing and is named; an entry whose advisory is no longer reported at the floor fails too. Rendered for every node folder with a lockfile, whatever tools it configures. Same format and rules as python's, in its own file: `.config/dep-audit/node.toml` (python's `exceptions.toml` would flag every npm entry as stale).
- Severity floor: top-level `level` in that file, `info|low|moderate|high|critical`, default `moderate` (a front-end tool chain reports low and info noise nobody acts on; python's step has no floor, pip-audit has no severity). The failing output names the floor. An unknown severity in the report is never skipped.
- Offline, as python's: when `pnpm audit` prints no report (registry unreachable, HTTP error, 120 s timeout) the step says so, passes, and writes `gate-unjudged` so the tree is not recorded green; a `pnpm` that is not installed is exit 2.
- Reruns (step-input key `ui-dep-audit`): `pnpm-lock.yaml`, `package.json`, `pnpm-workspace.yaml`, `.npmrc` of the folder, `.config/dep-audit/*`, `mise.*`; every `check-all`. Why that set: the advisory list moves daily but a rerun on every push would make the gate depend on the network and the clock; python's step has the same cheap rule (lock, manifests, exceptions). A new advisory against an unchanged lock shows at the next lock change or `check-all`.
- Audit row `stack.node.dep-audit` (profile `node`, still provisional): the lockfile exists and the render's `blueprint.node_audit` step is in the gate.
- `step_inputs.toml`: a `@NODE@/<file>` glob now expands to `<folder>/<file>` (or the bare file name for a folder at the root), not only `@NODE@/*`. `dep_audit._mark_unjudged` is public (`mark_unjudged`), shared by both steps.
- Measured on ogy's `ui/` (377 packages, no advisory): 0.8 s wall through `uv run`, of which `pnpm audit` is 0.5 s.
- Adopting (ogy): run `blueprint gate render`; a first red lists what to allow or upgrade, an exception goes in `.config/dep-audit/node.toml`. Nothing else: pnpm is already pinned.

## 0.42.0

- Vite recipes are rendered now (they only audited): a node folder with a `vite.config.*` gets the `build` recipe (`pnpm exec vite build`). With `build = "<folder>"` on its `[[module]]` in `.config/blueprint.toml` (the committed build folder, relative to the repo root; a node module only, inside the repo), it also gets `build-check` (`ui::build-check`, flat `ui-build-check`), a `[script]` step: rebuild with `vite build --outDir <temp> --emptyOutDir --logLevel error`, `diff -r` against the declared folder, a stale build fails naming `just ui::build`. Same as ogy's hand-written `ui-build-check`, which it can delete together with `ui-build`. The folder is declared, never parsed from `vite.config.ts`.
- With a declared build folder `build-check` is the gate step and `build` the developer's recipe; without one, `build` is the step (the gate runs `vite build`). New step-input keys `ui-build` and `ui-build-check`: the latter also reads the declared folder, so a hand edit of the committed build starts it.
- `blueprint init` writes the Vite folder's `.npmrc` (`engine-strict=true`): created, or the line appended to what is there (a stale `engine-strict=false` is replaced, nothing else touched). The audit row `framework.vite.project-hygiene` reads the file; it is no recipe. A repo with no Vite config gets none.
- Test: the `framework.vite.build` and `surface-integrity` rows pass on the rendered module and flat output.
- Adopting (ogy): add `build = "src/ogy/web/static"` to its `ui` `[[module]]`, run `blueprint gate render` and `blueprint init`, then delete `ui-build`, `ui-build-check`, `ui-ready` uses of them and `ui-build-check` from `check-extra`.
- The `vite` framework profile stays provisional (ogy is the only consumer).

## 0.41.0

- Node stack: `ui::test` runs only the vitest files the change reaches. The rendered recipe is `uv run python -I -m blueprint.node_test [--coverage]` (module `test`, flat `ui-test`): it takes the changed files against the upstream merge-base (the base the Python planner, the guards and the secret scan use) and runs `vitest related --run --passWithNoTests <changed source files>`. It runs every test (`vitest run`, with `--coverage` when the folder has a coverage setup, as before) when: the base is unknown (`base unknown: every test`, the Python planner's rule); a `package.json`, lockfile, `pnpm-workspace.yaml`, `.npmrc`, vitest/vite/tsconfig config, `.nvmrc`/`.node-version` changed in the folder or above it, or a `mise.*` anywhere; a setup file changed; a source file was deleted or moved; or a file in the folder is neither source nor a note (`.md`, `.txt`): the import graph cannot see a fixture. A change of notes only runs nothing.
- Measured on ogy's `ui/` (31 vitest files): all tests with coverage 20.6 s, all without coverage 3.5 s, related to one source file 1.7 s warm (5 of 31 files). Selection saves ~2 s; dropping coverage on a partial run saves ~17 s, so the saving is mostly the floor not being measured.
- Coverage floor: a partial run never passes `--coverage`: vitest scopes coverage to the changed files on a partial run, so the folder's whole-run `thresholds` fail it (ogy: `tone.ts` alone, branches 50% against 84%). The floor is judged on every full run: the fallbacks above and the release gate. New recipe `test-all` (flat `ui-test-all`), rendered only with `[tool.blueprint.gate] release-gate = true` like python's, is the step `check-all` runs in place of `ui::test`. A repo without the release gate gets the floor only on a fallback run: a floor can slip on a partial-run branch and shows at the next full run.
- Rows `stack.node.tests` and `stack.node.coverage` read the rendered `blueprint.node_test` call as the gate running vitest.
- Re-run `blueprint gate render` once: the `test` recipe changes. ogy needs `uv` on the PATH of the node recipe (every consumer already has it: the gate runs `uv run`).

## 0.40.0

- Breaking (a consumer's gate changes, once): the `blind-spots` gate step is gone (`uv run python -I -m blueprint.blind_spots`, the recipe, its step-input entry, the `check` and `check-all` step, the `stack.python-uv.blind-spots` row). It planted a defect in a temp copy of every tracked `*.py` and ran pyrefly and ruff over the copies: ~26 s a run on the shelf (21 s inside the gate), rerun on any `*.py` change, for a list that moves a few times a year. Re-run `blueprint gate render` once.
- New audit row `stack.hidden-files` (audit-only: `/blueprint` audit runs it, `just check` never does; ~0.6 s on the shelf): lists every ignore that keeps a file out of the lint and type gates and fails each one with no written reason. It reads ruff `exclude`/`extend-exclude`/`lint.exclude`/`format.exclude` and `per-file-ignores` of `ALL`, pyrefly `project-excludes` and the tracked `*.py` files no `project-includes` entry reaches (the class the canary caught: `tests/*`, `conftest.py`), Biome `files.includes` negations and the files its positive `includes` miss, tsconfig `exclude` and the `*.ts`/`*.tsx` its `include` misses, and, with one `git grep`, bare `# ruff: noqa`, `# pyrefly: ignore-errors`, `// @ts-nocheck` and `biome-ignore-all` headers. No canary and no node twin of one: only config and headers. The lesson of shelf beads j4qq and 66d2 (the type gate skipped 312 production files, unseen) is the row's reason to exist.
- The justification record moves: `.config/blind-spots/allow.toml` becomes `.config/hidden-files/allow.toml`. A key is what the audit lists (a glob, a folder as `tests/*`, a file) or an fnmatch pattern over it, each with a reason and optionally `until`; an entry with no reason, past its `until`, or hiding nothing any more fails. Migration for a repo that has the old file: move it, and rewrite each key to the glob or `<folder>/*` the audit names (run the audit once; it prints them).

## 0.39.1

- Node stack `spell` slot: a typos config in the repo's `.config/` (where `layout.root-files-in-config` puts it) is found and passed as `typos --config <relative path>`; 0.39.0 looked only in the folder and above, so ogy's `.config/typos.toml` rendered no spell step.

## 0.39.0

- Node stack: a `spell` slot (`ui::spell`, flat `ui-spell`): `typos` run from the node folder, rendered when a `typos.toml`, `_typos.toml` or `.typos.toml` sits in the folder or any folder above it (typos reads it from there). Its default inputs are the folder, the typos config and mise. It replaces a hand-written `ui-typos` recipe; a repo with its own `spell` recipe in `<folder>/mod.just` declares the override as before.
- Checked, no change: `stack.node.coverage` already judges the node folder's own `vitest.config.*` (ec2d7fe7); ogy's root pointer `vitest.config.ts` is no longer needed, and the audit of ogy at origin/main passes without it.
- New framework profile `vite` (`profiles/frameworks/vite.toml`, found by a `vite.config.*` file), on top of the node stack, extracted from ogy's `ui/` (a2kay's frontend has no Vite). Rows: `build` (the gate runs `vite build`), `surface-integrity` (a committed build cannot go stale: the gate rebuilds with `--emptyOutDir` into a temp dir and diffs it; a repo with an ignored build folder waives it by `[[override]]`), `project-hygiene` (`.npmrc` with `engine-strict=true`). Provisional: ogy is the only consumer. Left out as one repo's own choice: the plugin list, the happy-dom docblock environment, `mergeConfig(viteConfig, ...)` in vitest.config, `allowBuilds` (only a dependency with a build script needs it); vitest coverage thresholds and the lockfile are already node-stack rows.
- `profiles/node.toml` stays `provisional`: its source now records the ogy audit (green and red); ogy's own gate over the rendered steps is not yet run.

## 0.38.0

- `stack.shelf-sources` knows renamed and removed shelf packages (`shelf_sources.toml` `[renamed]`, `[removed]`): a consumer 20 releases behind is told `any-gate was renamed gate-runner` or `argparse-mcp was removed at 0.32.0 (use verbs)` instead of meeting a raw `uv lock` error. A removed package held at its own last tag no longer counts as a second snapshot tag (it still fails the row, naming what to move to, until the consumer moves or waives it). `blueprint init` renames the dependency, its source key, its `packages/<name>` folder and list items. Breaking only for a repo that holds a removed package: its row now names the package.
- New `[tool.blueprint.test] workers = N` (a workspace repo): `gate test` runs the staged runner with `--workers N` instead of letting it size the pool to the box. A repo whose budgeted tests trip when the pool shares a busy host caps it; absent, nothing changes. A value that is not a positive whole number caps nothing.
- `docs/consuming-the-shelf.md` § 7: moving a repo many releases at once (judge the pins with the target tag's engine before `uv lock`).

## 0.37.1

- Fix: `gate.clean-clone`, `just tools` and `just doctor` point `MISE_SYSTEM_CONFIG_FILE` at a missing path (`/nonexistent/mise/config.toml`), not the null device: mise 2026.12 refuses `/dev/null` ("unknown config file type"), so `mise install --locked` failed on every clean clone and every `just tools`. A consumer re-runs `blueprint gate render` once.

## 0.37.0

- Fix: `secrets.scanner` reads the gate as just does, imports included: a repo with the rendered gate and no scanner hook failed although `check` steps `secrets` (`secret_scan range`) from the imported `base.just`. It no longer counts `gitleaks` named in a comment, or in a hook staged only `manual`, as the scanner being run.
- Fix: `secrets.encrypted` reads every value of a sops yaml or json file, not just one `ENC[` beside a `sops:` key: a plaintext `password: hunter2` next to sealed values failed nothing. The file's own `unencrypted_suffix`/`unencrypted_regex`/`encrypted_suffix`/`encrypted_regex` decide which keys must be sealed, as sops does; an empty string, a null and an empty collection are left plain by sops and pass. A dotenv `KEY=` with no value (sops leaves it plain) no longer fails. A dotenv key starting `sops_` is skipped only when it is one of sops's own trailer keys (`sops_mac`, `sops_age__list_0__map_recipient`, ...).
- Breaking (a gate row, so a consumer's pre-push turns red at the bump): a hook config with `default_install_hook_types: [pre-commit]` (or none) passed `gate.hooks-recipe` and `backlog.hooks-recipe`, yet `prek install` never installed the pre-push hook, so a push ran neither the gate nor `bd sync`. Both rows now read the listed types (flow or block list) and fail naming each event left out; `gate.hooks-installed` fails when the config stages the gate on pre-push and `.git/hooks/pre-push` is missing or not prek's. Row versions: `gate.hooks-recipe@5`, `gate.hooks-installed@4`, `backlog.hooks-recipe@2`. Migration: put `pre-push` (and bd's events) in `default_install_hook_types`, then the install command in every clone (`prek install -c .config/pre-commit-config.yaml`); or waive the row with a reason and an `until`.
- Fix: `gate.clean-clone` no longer takes the machine's git or bd state into the clone. The clone and the working-tree snapshot run with `core.hooksPath` at the null device and the snapshot commit with `commit.gpgsign=false`: a global post-checkout hook made the row `not checked` (could not clone), and commit signing lost the "commit to verify" verdict silently. `BD_*`/`BEADS_*` from the shell (`BEADS_DIR` sends bd to another checkout's database) are dropped from the clone's `bd bootstrap` and gate; `BD_DISABLE_METRICS=1` stays.
- Fix: a repo whose own recipe needs `check-all` (`tag: check-all`) without `release-gate = true` lost `check-all` in the render, and just refused the whole justfile ("unknown dependency"). Such a repo now gets the release gate rendered, as if it had opted in. Breaking for such a repo only: `just render` reports drift until it re-runs `blueprint gate render` once.
- Fix: a release-only recipe (`test-all`, ...) called only from a just module (`mod ops`, `ops/mod.just`) was dropped from the render; the render now reads the repo's `mod` files for recipe references (never for settings).
- `backlog.sync-remote@2` also asks each `git+` Dolt remote `git ls-remote <url> refs/dolt/data` (read only, no prompt, ssh in batch mode, 45 s): a remote that does not exist or refuses this machine's credentials fails, naming git's cause; a network failure or timeout is `not checked`. A remote of another scheme (DoltHub, a bucket) is not probed, and the evidence says so. `blueprint.testing.Repo.fake_bd` gains `remote_url`; its default remote is an empty bare repo beside the test repo.
- Fix: `gate.hooks-installed` counts git's config-based hooks (`hook.<name>.event`/`.command` in `.git/config`) as installed: prek 0.6 on git 2.54 registers its hooks there, not in `.git/hooks`, and the row failed every such repo although a push ran the gate. Found by a new contract test that installs hooks with the real prek, pushes to a bare remote and asserts the row's verdict equals whether the gate ran.
- Tests (shelf-side): every combination of the render's optional parts and the repo's own justfile shapes (plain, `check-all`, `mod`) is judged by just itself; `gate.clean-clone` runs on a hostile host (global hooks, signing, `BEADS_DIR`, a HOME mise config pinning `latest`). The method behind them: `docs/runbooks/review-a-blueprint-row.md`.

## 0.36.0

- Fix: a rendered part whose last recipe is release-only (`guards.just` ending in `size-all`, a repo with no release gate) lost its final newline with it and failed `gate.just-fmt`.
- New audit row `backlog.sync-remote`: bd's database must have a Dolt remote (`bd dolt remote list --json`). Without one `dolt.auto-push` writes nowhere and the pre-push `bd sync` refuses every git push; no row named it (yosefactory, 2026-12-07).

- `gate.clean-clone`, `just tools` and `just doctor` also leave out the machine's mise config (`MISE_SYSTEM_CONFIG_FILE` at the null device): a system `/etc/mise/config.toml` with `latest` tools (NixOS) made `mise install --locked` fail on every clean clone. A consumer re-runs `blueprint gate render` once.

## 0.35.0

- The python-uv profile now tells consumers to pin `import-linter>=2.17,<3` and names two new things it brings: the `private_modules` contract (a `_module` is imported only inside its own package) and `broken_contract_guidance` (a fix hint printed on every broken contract). No consumer breaks; a repo on an older import-linter is judged as before on the contracts it has.
- `preset.toml` (the linter snapshot) is regenerated from the shelf's own pins: ruff 0.17.6, pyrefly 1.5.2 and the rules adopted with them (`ASYNC401`, `PLE0211`, `RUF202`; pyrefly `redundant-cast`, `unreachable-except-clause`, `unexpected-never`, `untyped-function-decorator`, `invalid-format-spec`). A consumer re-running the preset check sees these as drift to adopt.
- Hook config: prek 0.6.0 was probed (2026-12-05): it still finds no config in `.config/` by itself, so `prek install -c .config/pre-commit-config.yaml` stays the install command.
- Constitution Article XI (shelf-side, not shipped): every pin bump is read, not just taken; `just version-watch` lists newer releases of the shelf's pins.

## 0.34.0

- New `[[values]]` and `[[protected]]` in `.config/blueprint.toml` (task-loop's AGENTS.md "Values" and "Protected files"): `blueprint gate render` writes a ranked-values block ("if two clash, the lower number loses", a mark per value) and a protected-files table (file, what an agent may do, when it must stop for the owner) into AGENTS.md between `<!-- blueprint:values:begin -->` and `<!-- blueprint:values:end -->`; `render --check` names drift. The state file that holds the list is always a table row. No `[[values]]`, no `[[protected]]`: nothing is written.
- New gate step `protected` (`blueprint.protected`), rendered into `.config/blueprint/guards.just` only when `[[protected]]` is declared: fails when a protected path, or the state file, differs from the upstream merge-base (committed, staged, unstaged, untracked or deleted). Approval is the owner's `BLUEPRINT_PROTECTED_APPROVED=<path>,<path>` (exact paths) at run time, never a marker in the diff; git unable to say what changed (no upstream) fails with exit 2.
- New gate steps `size` and `size-all` (`blueprint.size`), rendered only when the Python stack's pyproject.toml has `[tool.shelf-size]`: `code-file`, `function` and `test-file` caps in source lines (blanks, comments and docstrings count zero; task-loop's count), enforced on the files changed against the upstream, every tracked file for `size-all`. A missing or non-integer key fails; no cap has a default. Before this the table was only copied and checked for drift.
- Breaking, once per consumer that has `[tool.shelf-size]` (every onboarded repo) or `[[protected]]`: re-run `blueprint gate render` (new part `guards.just`, step inputs); a repo with neither renders the same bytes as before.
- `stack.tools-installed` also asks `node`, `shellcheck`, `actionlint` and `hadolint` for their version (the probe table `VERSION_ARGV`); the pin comparison, the git floor and the mise-trust handling were already there.
- New row `stack.mise-no-ranges` (shelf-9g07): no mise config in the repo holds `latest` or a version range (`1.58`, `^1`, `~2`, empty), under any file name. `tool_pins` read `mise.toml` only, so `images/devbox/mise-config.toml` (installed as pix's `/etc/mise/config.toml`) was never judged; its `"npm:@openchamber/web" = "latest"` made mise run `npm view` through its own shim, which re-entered mise: ~4,240 processes ran pix out of memory (2026-12-04). The row reads every tracked `.toml` with a `[tools]` table (strings, tables with `version`, lists), skips other tools' config names, and fails naming `file: tool = 'version'` with that loop as the why. A tool in `tools.toml`'s `floor` list may keep `>=x`. Not applicable with no mise config. New checkpoints warn first (ADR 0018); [Correction 2026-12-22: ADR 0018 has no warn state; the pin enforces a new row and a waiver waits.] The fix is an exact pin plus `mise lock`.
- Breaking (shelf-zxig): `[[module]]` no longer takes a `name` (a typed problem, even when it equals the folder), so `gate.module-declared` no longer judges names; two modules with one folder name (`web/ui`, `admin/ui`) are a typed problem instead of a silent `modules/ui.just` collision.
- Migration test (shelf-geh3): an old rendered shebang `base.just` is drift, `blueprint gate render` rewrites it to `[script]`, `just --dry-run check` resolves and `gate.just-script` passes. The migration steps for a consumer are in `docs/consuming-the-shelf.md` § 6.
- Breaking for node consumers (shelf-zc4m.2): a node folder below the repo root renders as a just module named after the folder. Steps are `frontend::lint`, `::types`, `::deps`, `::arch`, `::test` (were `ui-lint` ...), the private install is `frontend::install` (was `ui-install`; a `[[tool.blueprint.gate.generated]]` `needs` names it so), and the recipes no longer `cd` into the folder. `blueprint gate render` writes `.config/blueprint/modules/<folder>.just` (the body), declares `mod <folder>` in `.config/blueprint/node.just`, and creates `<folder>/mod.just` once: the repo's own file, which imports the body and holds its custom recipes. Step-input keys are `<folder>::<slot>`. A node folder at the repo root stays flat (`ui-lint` ...).
- The gate graph reads `mod` recipes as `folder::recipe` (shelf-zc4m.1): a dependency written inside a module is relative to it, and `gate.recipe-shadowing` sees module names and fails a repo's `<folder>/mod.just` that redefines a recipe of the rendered module body (override scope `<folder>::<recipe>`).
- New row `gate.just-minimum-version` (shelf-zc4m.3): the gate's just text must declare `set minimum-version`, so an older just says which version it needs instead of a parse error. Rendered `base.just` carries `set minimum-version := '1.58.0'` and drops it when the repo's own justfile declares one (just rejects a second). A consumer re-runs `blueprint gate render` once; `just render` fails until it does.
- New row `gate.just-quoting` (shelf-zc4m.8): a recipe parameter used as `{{ param }}` outside quotes in a shell body splits on spaces and expands globs; the row names `recipe: {{ param }}`. Exempt: a variadic (`+names`, `*names`) parameter, one whose `[arg(pattern=...)]` refuses a value with a space, `quote()`, a python or node `[script]`/shebang body, and shell comments.
- New row `gate.just-comment-paths` (shelf-zc4m.10): a backticked path in a justfile comment (the justfile, its imports, each `mod` module's file and what that imports) must exist, from the repo root or the comment's module folder. Strict: only a single-backtick token that is one word with a `/` in it and ends in a known file extension or `/`; globs, URLs, flags, placeholders, commands, absolute paths and gitignored (generated) paths are never judged. The finding names `file:line` and the path.
- New rows for every python-uv repo, checks that replace tests with config: `stack.python-uv.pyrefly-errors` (`unused-coroutine`, `explicit-any`, `no-any-return-explicit`, `no-any-return-implicit`, `unused-ignore`, `unused-type-ignore` are `error`), `stack.python-uv.ruff-rules-kept` (B023, B006, RUF012, PLW0603, PLW2901, A001, F811, ASYNC stay selected), `stack.python-uv.pure-core-imports` (a core declared in `[tool.blueprint.verify] pure-core` has an import-linter `forbidden` contract over time, os, socket, random, datetime) and `stack.python-uv.platform-typecheck` (`platforms` declared: `mypy --platform <p>` each). The preset gains `unused-coroutine` and `explicit-any`.
- New gate step and row `blind-spots` (`stack.python-uv.blind-spots`): a defect planted in a temp copy of every tracked `.py` must be reported by pyrefly and ruff; reasoned exceptions in `.config/blind-spots/allow.toml`.
- Fix: a ruff select entry covers a rule only within its own linter (`A` no longer covers `ASYNC`).
- New row `gate.just-fmt` (shelf-zc4m.12): `just --fmt --check` over the root justfile, each rendered part under `.config/blueprint` and each folder's `mod.just`; auto-fixed by one `just --fmt --justfile <file> && ...` line when only the repo's own files differ (shelf-zc4m.13); a rendered part that differs is a renderer defect, an agent fix. It reads each `mod` file from `just --dump` (`mod x 'tools/x.just'`, `mod y` -> `y.just`), not by the name `mod.just` (shelf-yowo). The rendered `base.just` no longer carries a double blank line after `set minimum-version`, so it passes the row.
- New row `gate.just-script` (shelf-zc4m.4): a bash recipe is `[script]`, not a shebang. Rendered recipes (beads-lint, doctor, deps, scripts, images, workflows, the node install) are bare `[script]` under `set script-interpreter := ['bash', '-euo', 'pipefail']`, rendered once in `base.just` and in each node module body (a repo's own setting replaces it). The row fails a bash shebang recipe and a `[script('bash')]` with no interpreter setting (pipefail off). A consumer re-runs `blueprint gate render` once. Also: sh, dash and ksh shebang recipes are flagged; a bare `[script]` with no setting fails (it runs `sh -eu`); a module is judged by its own text; render adds no second setting to a node module whose `mod.just` sets one.
- New row `gate.just-arg` (shelf-zc4m.5): a recipe parameter its body compares against fixed words (`[ "{{ scope }}" = all ]`, `case`) carries `[arg('<param>', pattern='a|b')]`. Rendered `scripts` and `deps` take `[arg('scope', pattern='changed|all')]`, so a bad scope fails at parse time. A consumer re-runs `blueprint gate render` once. A comparison in either order, `=~`, and a comment listing the words (`scope=a|b`) count too.
- New row `gate.just-shellcheck` (shelf-zc4m.9): every shebang-bash or `[script]` recipe body, read from `just --dump`, passes shellcheck, with each `{{ expr }}` replaced by one safe word; findings read `recipe:line SCxxxx`. Not checked when shellcheck is absent. Rendered `beads-lint` and `deps` were fixed (an unused variable; word-split lists marked with `# shellcheck disable`).
- New row `gate.module-declared` and `[[module]]` in `.config/blueprint.toml` (shelf-zc4m.6): a repo states its code folders as modules (`path`, `stack` = node or python, `frameworks`); render reads them and nothing else: breaking, no detection fallback (owner decision 2026-12-03), so a node folder with no `[[module]]` renders no steps. The row fails a code folder below the root with no `[[module]]`, a declared folder that is missing, a declared module with no `<folder>/mod.just`, and a `name` that is not the folder's own. A repo with `ui/` or `backend/` adds the table once; `Repo.declare_module` is the test helper. Two declared folders with one name (`web/ui`, `admin/ui`) fail too: both would render as `mod ui` into one body file (shelf-jnzh). Module-path edges (custom `mod x 'path'`, nested `a::b`, one basename, a module file in the root) have tests.
- New rows for every python-uv repo, checks that replace tests with config: `stack.python-uv.pyrefly-errors` (`unused-coroutine`, `explicit-any`, `no-any-return-explicit`, `no-any-return-implicit`, `unused-ignore`, `unused-type-ignore` are `error`), `stack.python-uv.ruff-rules-kept` (B023, B006, RUF012, PLW0603, PLW2901, A001, F811, ASYNC stay selected), `stack.python-uv.pure-core-imports` (a core declared in `[tool.blueprint.verify] pure-core` has an import-linter `forbidden` contract over time, os, socket, random, datetime) and `stack.python-uv.platform-typecheck` (`platforms` declared: `mypy --platform <p>` each). The preset gains `unused-coroutine` and `explicit-any`.
- New gate step and row `blind-spots` (`stack.python-uv.blind-spots`): a defect planted in a temp copy of every tracked `.py` must be reported by pyrefly and ruff; reasoned exceptions in `.config/blind-spots/allow.toml`.
- Fix: a ruff select entry covers a rule only within its own linter (`A` no longer covers `ASYNC`).
- New row `gate.module-snippets` and per-plugin `.just` snippets (shelf-zc4m.7): a plugin ships `snippets/<name>.just` and a `[[snippet]]` (`name`, `stack`, `frameworks`) in its manifest; render composes the snippets of a declared module's stack(s) into `.config/blueprint/modules/<folder>.just` in `(plugin, name)` order (a module the node stack does not render gets the body plus a `mod` line in `.config/blueprint/snippets.just`, and its `<folder>/mod.just` created once). The row fails two snippets of one module defining one recipe, a `<folder>/mod.just` that redefines a snippet recipe, and a snippet naming a module's frameworks but a stack the module lacks.

## 0.33.0

- `framework.mcp` text pins `verbs>=0.3`, names the policy parameters (`ErrorWire`, `CliHooks`, `App.api`) and the `# verbs: raw <reason>` waiver, and says `verbs.lint` flags `.registry` access.

## 0.32.0

- A library workspace (a uv workspace root with no `[project.scripts]`) no longer detects frameworks from dependencies: a member that builds a `FastMCP` is a library for servers, not a server (shelf-siac.3). A marker file or a declared `[profile.frameworks]` still counts.
- `framework.mcp` text names `verbs` in place of the removed `mcp-feedback`, `mcp-result-wire` and `mcp-arg-errors`.

## 0.31.0

- `framework.mcp.surface-integrity` now also asks for the shelf's `verbs`: a `verbs>=` dependency and a test that runs `verbs.lint` (no raw `.tool(`, `add_tool(` or `from_function(`), beside the committed tool-list snapshot. A repo with FastMCP tools and no `verbs` reads not-set-up (shelf-siac).

## 0.30.0

- Rendered `base.just` gains a `doctor` recipe (shelf-49i): the version of every pinned tool, one line per missing piece, exit 1 when any is missing. A consumer re-runs `blueprint gate render` once; `just render` fails until it does. Windows and Unity-path parts of shelf-49i are not built.
- Snapshot carries `gate-runner` 0.12.0 (pool sized at 0.5 GB a worker) and `process-lock` 0.5.0.

## 0.29.2

- Snapshot carries `mcp-http` 0.1.2 (wire-aliased overload params kept; an empty list reply is `[]`).

## 0.29.1

- Snapshot carries `mcp-http` 0.1.1 (adds the three test helpers; 0.1.0 was never pushed).

## 0.29.0

- Snapshot carries the new `mcp-http` package (v0.1.0, candidate: a built FastMCP server to OpenAPI 3.1 and Starlette routes; ADR 0037) and `a2effect` 0.4.0 (`AppError.http_status` resolved per error class). No audit row changes; a consumer that adopts them pins this tag.

## 0.28.0

- Renames: `any-gate` is now `gate-runner` (module `gate_runner`), `any-gate-python` is `gate-runner-python`, `any-structure` is `coupling-report`. Rendered justfile parts call `gate_runner`: a consumer re-renders after bumping to this tag. Old `any-gate-v*` tags stay. Catalog manifests carry `kind = "tool"` (ADR 0008).
- The audit reads the repo's `blueprint.toml` from `.config/` first, then `docs/blueprint/`, then the root (shelf-y1cx, ADR 0035). New row `layout.blueprint-toml-in-config` (waivable): a root `blueprint.toml` fails with `git mv blueprint.toml .config/blueprint.toml`. Messages and the compose policy now name `.config/blueprint.toml`.

## 0.27.0

- New row `stack.python-uv.bdd-rows-collected` (audit only, waivable): every scenario and Examples row of a `.feature` file has a collected pytest-bdd test (shelf-wvf6). It lists what the repo's pytest collects (`uv run --frozen python -m pytest --collect-only`, a small plugin reading each item's feature file and scenario name; pytest-bdd 8 and 9) and compares per feature and scenario. Limit, measured 2026-12-01: the a2kay `colour` row that failed after the bump to pytest-bdd 9 was collected and ran, with its own value, under 8.1.0, so this row would not have caught it (the cause lies in step resolution or the assertion); it catches a feature no test module binds or a scenario a module forgot. A collection error is `not checked`.
- New row `stack.pytest-temp-base` (audit only, waivable): the pytest temp base (`pytest-of-<user>`) holds over 20,000 files. pytest prunes it at session start, which turned a 0.5 s test into 22-43 s; the time-budget failure message now names the folder and the fix.
- The audit asks the repo each child-process question once per run (`Context.run` caches by argv and env): one process fewer on a2kay and on the shelf.
- Release tools: `tools/consumer_smoke` prints the failing and not-set-up rows first; `tools/release_blueprint` bumps the version files and refuses a tag while the version commit is missing.

## 0.26.0

- New row `layout.no-stale-twin` (waivable): a file left in `.blueprint/` or `.mise/` while the same file exists in `.config/blueprint/` or `.config/mise/`. A half-done move (copy instead of `git mv`) left a2kay carrying both copies of the dclint lock.

## 0.25.2

- Every shelf package now allows pytest 9 (`<9.2` for now: 9.2 deprecates `CallSpec2`, which anyio 4.14 still imports), pytest-asyncio 1.x and pytest-bdd 9. A consumer can require `pytest>=9.0.3`.

## 0.25.1

- `stack.dockerfile.tests` counts the rendered `images` loop (`git ls-files '*Dockerfile' ...` feeding `docker build -f "$f"`) as building every Dockerfile it lists. Before, only a literal path (or a glob accident, for a root `Dockerfile`) counted, so `deploy/Dockerfile` read as unbuilt and a2kay's gate failed after the move.

## 0.25.0

- **Breaking: tool config moves to `.config/` (ADR 0035).** `.blueprint/` → `.config/blueprint/`, `gate-inputs.toml`, `pre-commit-config.yaml`, `mise.toml`/`mise.lock`, and Dockerfile/compose to `deploy/`. The engine reads the new place first and the old second; `layout.root-files-in-config` and `layout.blueprint-parts-in-config` (waivable) report a repo that has not moved. Adoption: `blueprint gate render`, `git mv`, `prek install -c .config/pre-commit-config.yaml`.
- New rows report on every repo (corpus diff 0.24.0 → 0.25.0): `stack.python-uv.dep-audit`, `stack.python-uv.stdlib-shadow`, `workflows.lint` (not set up until the step is rendered), `agents.templates-current` (behind or unmarked agent-doc copies; `blueprint template --update`).
- `stack.compose.dependencies` also reads the images recipe at the old `.blueprint/` place, so a repo not yet moved keeps passing.
- New verbs `blueprint plan` and `blueprint relay`; `SKILL.md` holds conduct only.

- `gate.lfs-binaries` is `not checked` (git's stderr as evidence) when `git check-attr` fails, no longer a pass (shelf-sfy).
- A folder-scoped `[[override]]` of `stack.python-uv.cli-help-tested` excuses every directly run script under it (shelf-3jh).
- `stack.python-uv.cli-help-tested` credits a directly run script only by its path, its name as a quoted argv word, `x.py`, `-m <name>`, a glob over it, or its package when a tested console script reaches it; no longer by its stem anywhere in a --help test (shelf-pu4). A repo whose untested script a short stem hid now fails the row.
- `layout.root-files-in-config`: a YAML `.dclintrc` is converted to JSON (comments dropped) instead of `git mv` to `.config/dclintrc.json` (shelf-kdxx).
- **New step `stdlib-shadow` for every Python repo (shelf-t6q6).** `blueprint gate render` adds it to `check` and `check-all` (`python -I -m blueprint.stdlib_shadow`): a tracked `*.py` file or package folder named like a standard library module where a script run puts it first on `sys.path` (a `scripts/queue.py`) fails. The repo's own reasoned exceptions: `.config/stdlib-shadow/allow.toml` (`"path" = "reason"`, or `{ reason, until }`). New waivable row `stack.python-uv.stdlib-shadow`; a repo that already runs the shelf's `tools/stdlib_shadow` deletes its recipe (a same-name recipe trips `gate.recipe-shadowing`) and re-renders.
- **New step `dep-audit` for every python-uv repo (shelf-sxf1).** `python -I -m blueprint.dep_audit`: `pip-audit` (a dev dependency: `uv add --dev pip-audit`, pinned by `uv.lock`) over the exported lock; a known vulnerability fails unless `.config/dep-audit/exceptions.toml` has an `[[exception]]` (`package`, `version`, `ids`, `reason`, `until`); an expired, undated or no-longer-needed entry fails. Runs when `uv.lock` or a `pyproject.toml` changed, always in `check-all`; offline it passes without recording the tree; a missing `pip-audit` is exit 2. New waivable row `stack.python-uv.dep-audit`.
- **New step `workflows` when `.github/workflows/` holds a workflow (shelf-pz7h).** actionlint (pin it in `.config/mise.toml`) over the tracked workflows, and `python -I -m blueprint.workflow_pins` fails any `uses:` that is not a full commit SHA, an image digest or a local path. New waivable row `workflows.lint`; a repo with no workflow has no step and no row.
- **`blueprint plan` and `blueprint relay` (shelf-fkx.9).** `plan [--audit] [--json]` prints the summary, the failing rows by who fixes them (auto, agent, owner) in layer order, and the facts to classify; `relay [--bead ID=TITLE] [--friction KIND=TEXT]` prints the block a run ends with (survey path and non-yes rows, drafts, beads, friction classed engine-defect, template-ergonomics, harness or agent-mistake). SKILL.md drops the profile roster, the concern listing and the relay template (190 -> about 100 lines). `test_cli_topology` now expects the verbs init, check, plan, relay, template, gate.
- **Versioned template copies (shelf-ycd).** `blueprint template [--diff | --update]` and new waivable row `agents.templates-current`: a `docs/agents/<name>.md` copied from an any-knowledge template starts with `<!-- shelf-template: NAME DIGEST -->` and ends with an additions marker; the row fails a copy behind its template, edited above the marker, or unmarked; `--update` rewrites the template part and keeps what is below the marker (an unmarked copy is adopted whole below it). Templates are read as data of the any-knowledge package (found without importing it, ADR 0017); not installed -> not checked. Not done: `any_knowledge seed` still writes unmarked copies, so a fresh seed fails the row until `blueprint template --update`.

- **BREAKING: `.blueprint/` -> `.config/blueprint/` (ADR 0035, shelf-ossx).** Render writes only the new folder and moves the `import '.blueprint/...'` lines; guard, drift and audit read the new folder first, the old second; new row `layout.blueprint-parts-in-config` (waivable) fails a repo still on `.blueprint/`. Consumer step at the bump: `uv run blueprint gate render` (or `git mv .blueprint .config/blueprint` plus the justfile import edit), commit.
- Dockerfile and compose spanning projects: root -> `deploy/` (shelf-ossx); `images` builds `deploy/` from the repo root and `layout.root-files-in-config` fails a root one in a multi-project repo (ADR 0035).
- **`mise.toml` and `mise.lock` move to `.config/` (shelf-ossx, ADR 0035).** `layout.root-files-in-config` lists both with `git mv mise.toml .config/mise.toml` and `git mv mise.lock .config/mise.lock`; the pin rows read `.config/` first, the root second; `blueprint init` writes `.config/mise.toml`; move both together (mise reads a lock only beside its config) -> a repo at the root now fails the row until it moves.
- `layout.root-files-in-config` fails a root `gate-inputs.toml` with `git mv gate-inputs.toml .config/gate-inputs.toml`; the gate-inputs rows read `.config/` first, the root second, and name the file read.
- **Hook config moves (shelf-ossx, ADR 0035).** `.pre-commit-config.yaml` -> `.config/pre-commit-config.yaml`: every reader takes `.config/` first and the root second, `blueprint init` writes it there and runs `prek install -c .config/pre-commit-config.yaml`, `layout.root-files-in-config` lists the `git mv`, and `gate.hooks-installed` fails a shim that lacks `--config=` and names the reinstall (re-run it in every existing clone).

## 0.24.0

- No engine change. Snapshot carrying any-gate 0.11.0 (test worker cap 4 -> 8), 0.10.0 (live gate output: per-step lines, heartbeat, per-run logs, `--plan`, `--wait 0`) and any-knowledge 0.3.0; consumers pin one tag for every shelf source. 0.23.0 was never tagged.

## 0.22.0

- No engine change. The tag is the shelf snapshot that carries any-work 0.3.0 (cancellation, RetryPolicy, live state, serving drain) and any-stt 0.10.0 (text to speech); consumers pin one tag for every shelf source.

## 0.21.0

- **Opt-in ADR index (shelf-dx58).** `adr-index = true` under `[tool.blueprint.gate]` makes `blueprint gate render` write `docs/adr/INDEX.md` from the ADR frontmatter (the shelf's `any_knowledge` generator, absorbed as `blueprint.adr_index`); `render --check`, so the gate's `blueprint` step, fails on a missing or stale index. The one command, in the header and in docs: `uv run blueprint gate render`. Frontmatter `superseded_by` and `amends` are parsed: the index shows `(amends NNNN)`, and a dangling reference or a superseded ADR with no `superseded_by` is drift. Off by default: no audit row, no step, no file. Corpus diff against 0.20.0 (42 repos): unchanged, 42 of 42. Not done: the audit row for prose restating a superseded decision.

## 0.20.0

- **Node stacks accept pnpm only (shelf-l73f).** The node stack renders only from a `pnpm-lock.yaml`; the install is `pnpm install --frozen-lockfile` and every `ui-*` step runs `pnpm exec`. A folder with `package-lock.json` or `yarn.lock` renders no `node.just` and no `ui-*` steps (the new row below fails it). `profiles/node.toml`: the toolchain role needs `pnpm-lock.yaml` (the npm and yarn alternatives are gone), the tests role no longer counts `npm test` / `yarn test`.
- **`ui-install` no longer hangs (shelf-txwh).** The rendered recipe (a2kay: 43 minutes, 2026-11-28) took `frontend/.node-install.lock`, then `cd frontend && npm ci` left the shell in `frontend/`, so the EXIT trap `rmdir frontend/.node-install.lock` hit a path that did not exist and the lock was never released; `A || cd f && B` also ran the install at the repo root. Now: absolute lock path in the trap (`rm -rf`, also after a failed install), the install in a `( cd <folder> && ... )` subshell, the holder's pid in `<lock>/pid`, a lock whose pid is dead is reclaimed, and a wait longer than `BLUEPRINT_INSTALL_WAIT` seconds (default 600) fails naming the lock and its holder pid. Tested by running the rendered recipe with two concurrent callers, a stale lock, a live holder and a failing install. Known gap: two waiters reclaiming the same dead lock at the same instant can delete each other's fresh lock; the second install then fails loudly or runs twice, never hangs.
- **New rows `tools.pnpm-only`, `tools.uv-only`, `tools.pyrefly-only`: `blueprint check` names every banned tool and what replaces it.** One data table, `concerns/tools/banned_tools.toml`: a family per replacement, a tool per banned name, with its evidence (file names, `[tool.x]` tables, Python dependency names, `packageManager`, regexes over recipe lines) and its fix. Comments and `echo` hints are skipped; a `requirements*.txt` beside a `uv.lock` is an export, not an install source; `uv pip` is uv. Rows apply to node (pnpm) or Python (uv, pyrefly) stacks and fail as `you use npm (frontend/package-lock.json, justfile:3 \`npm ci\`): use pnpm`, with the fix in the remediation. Banned: npm, yarn (-> pnpm); pip, poetry, pipenv (-> uv); mypy, ty (-> pyrefly; ty is not wanted). The only way out is a waiver (`[[tool.blueprint.waivers]]`, ADR 0018). Not audit-only: the gate step `blueprint gate blueprint` runs them too, so a repo with a banned tool fails `just check` until it migrates or waives.
- Corpus diff against 0.19.1 (42 repos): 35 repos moved, all on the three new rows, plus one old row on a2kay.
  - `stack.node.toolchain` passing -> not set up: **a2kay** (frontend has `package-lock.json`, no `pnpm-lock.yaml`). Migration: delete the lock, `pnpm import`, commit `pnpm-lock.yaml`, `packageManager` `pnpm@x`, re-render.
  - `tools.pnpm-only` failing (10): a2kay, a2sdlc-security-eval (labs/juice-shop), digital-battery-passport, full-stack-fastapi-template, fullstack-web-typescript-wasp, homelab (`.opencode/package-lock.json`), iorlas-perform (`video/engine`), iorlas.github.io, protea-sanity (yarn.lock), protea-woo (`npx wrangler`).
  - `tools.pyrefly-only` failing (15; ty: a2atlassian, a2db, a2kit, a2sdlc-security-eval, a2skill, a2web, agent-harness, agent-weiss, aggre, dokployctl, joi-hub, reelm, yosefactory; mypy: full-stack-fastapi-template, ha-core).
  - `tools.uv-only` failing: ha-core (requirements files, `pip3 install`), homelab (Dockerfile `pip install`), skillopt (`requirements.txt`).
  - New and passing: every other repo with a node or Python stack. a2kay's `tools.pyrefly-only` and `tools.uv-only` pass.
- **Projects (ADR 0036, shelf-mcnp).** A project is a folder with its own manifest (`pyproject.toml`, `package.json`, `Cargo.toml`, `go.mod`): `blueprint.projects.discover` finds them, workspace members included (uv, npm and pnpm workspaces, cargo). `[[tool.blueprint.waivers]]` and `[[override]]` take an optional `project = "<folder>"` (`"."` the root): the entry applies to the rows of that project only (a `stack/<name>` row belongs to the stack's folder; `Row.project`); no `project` is repo-wide as before. An unknown project is a problem listing the valid folders, a `project` on a repo-wide row is a problem, one whose checkpoint is judged for other projects only is a notice. A waiver with `project` keeps reason, `since` and `until` within 90 days. `blueprint check --repo <project folder>` resolves the git root and judges that project only. With two or more project folders the rendered `.blueprint/base.just` passes `--label STEP=PROJECT:STEP` and `--invoked-from` to `any_gate steps`: every gate line reads `backend:test`, `root:lint`, `repo:blueprint`; run from a project folder `just check` runs that project's steps and records no pass. A one-project repo renders and prints as before. `stack.*` rows keep their names; `Context.py()` and the stack roots are unchanged. JSON report rows and overrides carry `project` only when set.

- **Tool config in `.config/`, caches in `.cache/` (ADR 0035, shelf-mkfd).** New row `layout.root-files-in-config` (waivable, ADR 0018): fails a repo with `.gitleaks.toml`, `.hadolint.yaml`, `.yamlfmt.yaml`, `.dclintrc`, `typos.toml` at the root (the remedy is the `git mv` into `.config/`), or a used ruff or coverage with no cache setting under `.cache/` (the remedy is the exact setting). It lists only what the tool reads elsewhere when told to (measured in the ADR) and what the engine follows: a repo that cannot move a file never fails it. The rendered `images` step passes `hadolint -c`, `yamlfmt -conf` and `dclint -c` when the config is in `.config/` (its inputs list them); the secret scan passes `--config` for `.config/gitleaks.toml` or the root file (also for its temp copy of untracked files, which found no config before); the stack config rows accept the `.config/` names; rendered `arch` passes `lint-imports --cache-dir .cache/import_linter` and `python.just` exports `HYPOTHESIS_STORAGE_DIRECTORY` into `.cache/`. New row `layout.one-config-per-tool` (waivable): one tool (ruff, tsconfig, biome, eslintrc, gitleaks, hadolint, yamlfmt, dclint, typos, prettier) configured in two folders with at least 70% equal settings fails, naming the pair and the tool's extend mechanism or `cannot extend: waive`; a file that extends is a delta. Not yet: the hook config, `mise.toml`, `gate-inputs.toml`, `.blueprint/` and `deploy/` (beads filed). Corpus diff (42 repos): `layout.root-files-in-config` fails 20 (ruff cache 18, coverage 11, `.hadolint.yaml` 7, `.gitleaks.toml` 2, `.yamlfmt.yaml` 2, `.dclintrc` 2, `typos.toml` 2; each has a move or setting it can make), passes 22; `layout.one-config-per-tool` fails 0 (closest pair 62%).

## 0.19.1

- **The Python stack in `backend/` (shelf-meqv, a2kay: 8 rows read the repo root).** The six `framework.mcp.*` rows read `pyproject.toml`, `uv.lock` and `tests/` through the Python folder (`{py}` in `profiles/frameworks/mcp.toml`). `stack.node.spelling` and `stack.compose.spelling` accept the Python folder's `[tool.codespell]` when its `spell-paths` (relative to that folder) reach every file of the stack (`codespell-covers` in the profile); no `spell-paths`, or paths that miss the frontend or the compose file, still fail. `gate.lint-paths-cover-python` reads `lint-paths` relative to the Python folder, as the rendered recipe (`[working-directory]`) and the commit hook run ruff: `src` is `backend/src`, `../.a2kay/jobs` is `.a2kay/jobs`, `.` is `backend/` only; the remediation names entries in that form. A repo with the Python stack at the root reads the same as before.
- **`gate.recipe-shadowing` no longer returns not checked when a rendered part needs a recipe of another part** (shelf-1r07: `generated-ui-css: ui-install`): the parts are dumped together through one temporary justfile (the repo is not touched).
- Corpus diff against 0.19.0 (42 repos): no verdict moved. No corpus repo has its Python stack in a folder, so the folder-reading changes are covered by the fixture tests (Python in `backend/`, node in `frontend/`), not the corpus.

## 0.19.0

- **Root `blueprint.toml`** (ADR 0034): a repo's blueprint config (waivers, overrides, `[[edge]]`, classification) may live in `blueprint.toml` at the root, the one home for a multi-stack repo; `docs/blueprint/blueprint.toml` is still read, and both files at once is a problem naming the `git mv`. Each stack's own `[tool.*]` stays in its manifest. `stack.tool-pins` reads `rust-just` only from the root `pyproject.toml`: with the Python stack in `backend/` just must be pinned in mise.toml (ADR 0023 amended).
- **Repo layout (ADR 0034, shelf-e722).** New row `layout.stacks-in-own-folders` (waivable, ADR 0018): with two code bases (language stacks; `node-tooling` is a tool; a stack deeper than one folder or hidden is no code base of the repo) each lives in `backend/` or `frontend/`; a code base at the root or in another folder fails and the remedy names the `git mv`. Corpus diff against the pre-change engine (42 repos): the row is the only change; it fails a2kay and full-stack-fastapi-template (both have Python and node at the root or in `ui/`), passes 32, not applicable 8 (no code base).
- **Stack roots.** The Python stack is detected at the root or in the one folder below it that holds a `pyproject.toml` (a root manifest wins; `packages`, `tests`, `fixtures`, `examples`, `docs` and dependency folders never count; two such folders are no backend). `Profile.stack_roots` now holds the Python stack's folder too; `Context.py(name)` and `Context.py_folder()` read its files. The python-uv profile's paths use `{py}`; every row (`ruff-selects`, coverage, floors, python-pin, uv-version, tool-pins, cli-help, shelf-sources, uv-tool, the clean-clone `uv sync`) reads the Python folder. A single-stack repo's rows, evidence and rendered parts are byte-identical to before.
- **Render per stack root.** With the Python stack in a folder, `.blueprint/python.just` recipes carry `[working-directory('backend')]` and every other `uv run` in the rendered parts becomes `uv run --project backend`; `.blueprint/step-inputs.toml` scopes `lint-changed`, `typecheck`, `deps`, `arch` and `test` to `backend/*` (a frontend edit starts none of them; a repo widens in `gate-inputs.toml`; root documents lose the `lint-changed` spell-check unless widened). `gate_py.changed` asks `any_gate changed` from the git top level for a folder below it (asked from `backend/` it reported no changed file and passed); the guard, preset-drift and the commit hook read `backend/pyproject.toml`; `gate_py.manifest(repo)` is the one reader of the Python stack's `pyproject.toml`.

## 0.18.0

- One `lint-paths` reading (`gate_py.norm`, `gate_py.under`) for `lint-changed`'s globs, the commit hook and `gate.lint-paths-cover-python`: `.`, `./src` and `src/` no longer build globs that match nothing (lint-changed said "skipped lint: no Python file changed" forever; the hook never linted).
- `[tool.blueprint.test.units]` `reads` globs ending in `**` key every file below the folder (on Python 3.12 `glob("dir/**")` matches folders only).
- Step output carries `gate-note: <text>` lines (the protocol of `any_gate.note`; blueprint writes the line itself, it does not import any-gate): `lint`/`lint-changed` note the file count, `deps` the packages reached of all.

- `secret_scan range` scans every untracked file in one gitleaks process (a temp copy; findings keep the file's own path), not one process per file.

- Commit hook (`blueprint gate hook`): a git failure reading the index now fails the hook (exit 2) instead of skipping ruff and the preset check and passing; the rendered entry is `uv run --frozen blueprint gate hook` (no re-resolve per commit, as the old ruff hooks had). With no `lint-paths` every staged `.py` is still linted (documented).

- Corpus diff against 0.17.0 (42 repos): 24 Makefile-only repos moved passing -> not set up on the gate-reading rows (`gate.one-command`, `gate.recipe-calls`; four more rows not applicable -> not set up), 3 more were already failing; the 15 justfile repos did not move on any old row except `stack.python-uv.linter` on homelab (passing -> not set up: its `ignore` holds `C901`, which cancels the `C90` complexity selection; the row now parses the ruff TOML instead of matching text). New rows: `gate.no-audit-leftovers` fails 5 repos (those tracking `checkpoints.txt` or a report; `blueprint gate clean-reports` fixes each), `gate.lint-paths-cover-python` fails a2kay.

- `test_a_second_run_starts_no_test_process` is marked `slow` with a reason (shelf-q40b): three real gate runs, 11 s alone, over the 3.5 s rule; it runs in `check` when the suite's key changed and always in `check-all`.
- `secret_scan range` with no upstream (shelf-fycm) starts at the merge-base with the default branch (`origin/HEAD`, `origin/main`, `origin/master`, `main`, `master`; never HEAD's own branch), or covers HEAD's own history on the default branch itself: it no longer scans every ref of the shared git dir, so a sibling worktree's unpushed fixture fails nobody else. Uncommitted work is scanned in that case too. `full` (`secrets-all`) still scans every ref.
- **Waivers replace the baseline (ADR 0018, shelf-86uh).** `[[tool.blueprint.waivers]]` (`id`, `reason`, `since`, `until`: `until` at most 90 days after `since` and 90 days out, so a renewal cannot run forever; keep the first `since`) in `docs/blueprint/blueprint.toml` or `pyproject.toml` is the only way to wait on a checkpoint: a waived row passes with its days left and shows as a `waiver` notice; an expired, reasonless, dateless, `since`-less, over-90-days or unknown-id waiver fails the run (the row keeps its real verdict). A TOML datetime `until` counts by its day (it used to raise `TypeError`). A waiver cannot excuse `not checked` (the audit could not judge; the row stays and says the waiver was ignored). A waiver on a row that passes without it, and waivers in a TOML file the audit does not read, are named in notices. The engine no longer reads `docs/blueprint/checkpoints.txt`, no row is "new since the last audit" (`Row.new`, `runner.ACCEPTED` and the 🆕 gate line are gone), and `check --write` writes nothing tracked. **A new checkpoint now fails right after a pin bump.** A repo that ever ran an audit tracks `docs/blueprint/checkpoints.txt`, so `gate.no-audit-leftovers` turns it red on this bump until `blueprint gate clean-reports`; a repo that kept a list hiding new rows now fails on them.
- `gate.no-audit-leftovers` (shelf-cni5): fails while `docs/blueprint/checkpoints.txt` or a Markdown report (first line `# Blueprint`) is tracked; the fix is one command, `blueprint gate clean-reports` (`git rm` of exactly those files, printing each; commit the result).
- `gate.lint-paths-cover-python` (shelf-pv71): when `[tool.blueprint.gate] lint-paths` is set, every tracked `.py` must sit under one of them; else the row names the unlinted folders.
- `stack.python-uv.linter` (shelf-pv71) parses the ruff lint table (`.ruff.toml`, `ruff.toml`, then `pyproject.toml`) instead of matching text: `S` and `C90` (or `ALL`) must be selected (`select`, `extend-select`) and not ignored, so `ignore = ["S"]` fails.
- `[wide]` and `[narrow]` reasons in `gate-inputs.toml` that are only a placeholder (`todo`, `tbd`, `n/a`, `none`, a repeated word or character) fail (shelf-pv71).
- `stack.compose.dependencies` (shelf-0lv1) passes when the rendered `images` step runs `blueprint.compose_pins` (`image-pins = true`). Hook decision: no per-commit compose hook; the digest rule runs in `just check`, which pre-push runs (ADR 0027), and a second copy at commit would only repeat it.
- A Makefile-only repo's gate-reading rows (`gate.step-inputs`, `gate.wide-inputs-have-a-reason`, `gate.runs-blueprint`, `gate.guards-have-red-tests`, `gate.checkers-wired`, `gate.recipe-calls`) report "not set up because the gate is unreadable" instead of "not applicable"; a justfile that will not dump reports "not checked ... unreadable". A repo with no gate at all is unchanged.

- The python `deps` recipe checks only the packages the change reaches (`any_gate_python packages`; every package where the adapter is absent); `deps-all` is every package and the release gate (`check-all`) runs it.

- **`blueprint gate hook`** (shelf-3rm8): one commit-hook process runs the secret scan, the guard, preset drift (when pyproject.toml is staged) and ruff check and format over the staged files, so a commit starts one `uv run` instead of five. The pre-commit template has one `blueprint-hook`; the python-uv `hooks` row and `secrets.scanner` accept it.
- **Breaking: go and rust profiles removed** (shelf-rofp): no consumer used them. A `go.mod` or `Cargo.toml` still makes a stack, so `stack.<go|rust>.profile` fails with "no profile: the code is unjudged" instead of the repo going quiet. **Makefile support removed:** no profile row looks for a Makefile and `gate_graph` no longer parses one; a Makefile-only repo still fails `gate.runner` (its evidence now names `blueprint init`), and its sibling gate rows now read "not set up: gate unreadable". `node-tooling` now extends `node` (`extends = "node"` in a profile file: the base's roles, with its own rows replacing the same-named ones).
- **`check --write` writes the reports to `.blueprint/reports/`** (a self-ignoring folder), not `docs/blueprint/`; nothing tracked is written (shelf-rabg). **`blueprint init` writes `policy/compose.rego` only for a deployed repo.**
- Unit `paths` take globs (`tests/test_*.py`), and a unit may be `rest = true`: it owns every test file and folder under the test roots that no other unit claims (a new test file joins it; it is no unit when nothing is left; one per repo). Both expand when the settings are read, so keys, plan and runner see concrete sorted paths and a globbed unit has the key of the hand-listed one. a2kay's 70-line `root` unit becomes `rest = true`.
- Slow tests in `check` (shelf-nqal): with `marks` leaving `slow` out (`not slow`), `gate test` runs a second `-m slow` pass over the suites, each under its own key in a separate receipts file (`slow-<receipts>`, `gate-receipts-slow.json` in the shared git directory), so a suite's slow tests run when its key changed since they last passed and not for a docs-only change; a suite with no slow test is fine (pytest exit 5), `unit_runner --only` keeps no coverage data. `test-all` and override runs do not run it. A repo whose suites have no key (a bare `tests` folder) still runs slow tests only in `check-all`.
- Unit keys are computed once per `gate test` run (shelf-8r18): `gate_units.keys` reads each file once and parses it from the same bytes (it was parsed twice and read a third time, and every unit's key was recomputed by the cache check, the plan and `combine`). The keys go to the unit runner as `--keys`; `combine` is skipped when the repo declares no floor. Keys are byte-identical to 0.17.0's (a golden test, and a2kay's nine keys compared old against new). a2kay's key code: 22,509 file opens a no-op run before, 862 after.
- One test path (shelf-m0xw, absorbs shelf-nvj1): `blueprint gate test-all` is `gate test` over every suite (`any_gate_python plan --all`) and every mark, receipts ignored (blank keys), `randomize` honoured; `gate_py.test_all_command` is deleted. A floor applies only when the repo declares one (`[tool.blueprint.test] floor`, else `[tool.coverage.report] fail_under`): the built-in 65 is gone. A repo with `-p no:cov` in `pytest-args` passes `check-all` (the old path passed `--cov` and pytest exited 4); its floor is reported as not judged unless `coverage` mode measures it. Without `coverage` mode a declared floor is measured by pytest-cov across the stages (`--cov-append`) and one `coverage report --fail-under` judges it. `unit_runner --whole` runs every mark. Pytest arguments still make an override run: no receipts, no floor.

## 0.17.0

- Corpus diff against 0.16.0: 42 repos, no verdict moved (the new rows only turn a warning into a pass where a repo's gate runs codespell through `blueprint gate lint`).
- `stack.compose.spelling`, `stack.node.spelling`, `stack.node.hooks` (and the node-tooling twins) accept `blueprint gate lint|spell` as codespell (a2kay's gate runs codespell only through `lint-changed`; its justfile never says the word); a repo with no spelling check still fails (shelf-ab0f).
- `[tool.blueprint.gate] image-pins = true` also pins compose images: `images` runs `python -m blueprint.compose_pins`, one process over every tracked compose file, failing an `image:` that is not `name:tag@sha256:<64 hex>`; `image-pin-exempt = ["<prefix>"]` excuses an image whose text starts with the prefix (an image built from the same commit). A repo drops its own `compose-pins` (shelf-8p76).
- A `[[tool.blueprint.gate.generated]]` entry may name `needs = ["recipe"]`: rendered as just dependencies of `generated-<name>` (a private recipe works), so the command need not call the recipe itself (shelf-mgno).

## 0.16.0

- Corpus diff against 0.15.0 (42 repos): no verdict moved to worse except `stack.compose.spelling` on yosefactory (not set up -> warning): it configures `[tool.codespell]`, which the row now recognises, and its Makefile gate is not read (already `gate.runner`). New row `gate.narrowed-inputs-have-a-reason` and the optional `stack.dockerfile.dependencies` read not applicable on every repo that does not use them.
- `agents.worktrees-in-sync` (v3, shelf-tpq2): a worktree in the middle of merging main (MERGE_HEAD exists) is not held for the commits it is taking; the evidence now names the fix per line, `merge main: git merge origin/main` for being behind and `land it into main` for unmerged work (a2kay stayed red on this row: 22 ahead, 2 behind, and the message did not say which fix applied). Unmerged work still fails during a merge of main.

- Test standard (shelf-4wj3): a test marked `slow` is skipped by `check` (`[tool.blueprint.test] marks = "not slow"`) and run by `check-all`: `test-all` no longer applies `marks` (it used to skip them too). `just test` and `just test-all` take pytest's arguments (`just test-all -m slow`, `just test -k name`; `blueprint gate test|test-all -- <pytest args>`); an override run writes no receipt (the plan's keys are dropped), and `test-all` with arguments turns the coverage floor off. Docs: testing.md "Slow tests". A repo whose addopts excluded slow tests from `check-all` moves the exclusion to `marks`.
- Generated files are current (shelf-4wj3): `[[tool.blueprint.gate.generated]]` (name, command with `{out}`, outputs, optional reads) renders `.blueprint/generated.just` with one `generated-<name>` step each, run as `python -m blueprint.generated <name>`: the generator writes into a temp folder and the outputs must equal the committed files (differs, missing, left over; exit 2 when the generator fails). Default inputs: outputs, reads and pyproject, or `*` with no reads.

- `images` step (shelf-vdzh): a repo that tracks a Dockerfile or a compose file renders `.blueprint/images.just` and `check` runs `images`: hadolint, dockerfmt and `docker build --check` per Dockerfile; dclint (`--max-warnings 0`), yamlfmt (`-lint`) and Compose's `config --no-interpolate -q` per compose file; a missing tool is named (exit 2). Default inputs: the image files, their configs and mise.*. The digest-pin check is no longer required: `stack.dockerfile.dependencies` is an optional row (a new profile key `optional = true`: not set up reads not applicable, set up but not run still fails), and `[tool.blueprint.gate] image-pins = true` (with `image-pin-contexts`) makes `images` run `python -m blueprint.recipes.check_dockerfile_pins`, so a repo deletes its copy of the script. The dockerfile and compose rows read `.blueprint/images.just` as well as the justfile. A repo with a hand-written `images` recipe deletes it and re-renders, or declares an `[[override]]`. Compose digest pinning (a2kay's `compose-check` image rule) is not rendered: it stays the repo's own.

- `stack.node.spelling`, `stack.node-tooling.spelling` and `stack.compose.spelling` accept codespell (a `.codespellrc` or `[tool.codespell]`, run by the gate) as well as typos; `stack.node.hooks` and `stack.node-tooling.hooks` accept codespell in `.pre-commit-config.yaml`. Typos is no longer required (shelf-rw8k).
- python.just renders `arch` (`uv run lint-imports`) and `check` runs it when the repo declares import-linter contracts (`[tool.importlinter]` in pyproject.toml or `.importlinter`); default inputs python files, pyproject, uv.lock. A repo with its own `arch` recipe renames it (a2kay: `archlint` -> `arch` by deleting its own and re-rendering) or declares an `[[override]]`; a step named by both the stack and `[tool.blueprint.gate] steps` runs once.

- Node step set (shelf-3ht9): a node folder with a lockfile renders `.blueprint/node.just`: `ui-install` (private, one `mkdir` lock so parallel steps install once, `npm ci`/`pnpm install --frozen-lockfile`/`yarn install --immutable` by lockfile) and, for each tool whose config the folder commits, `ui-lint` (biome.json: `biome ci --error-on-warnings .`), `ui-types` (tsconfig.json: `tsc --noEmit`), `ui-deps` (knip.json or `"knip"` in package.json: `knip`), `ui-arch` (.dependency-cruiser.*: `depcruise src|*.js`), `ui-test` (vitest in package.json: `vitest run [--coverage]`). Default inputs `<folder>/*` and `mise.*`. One folder gets the set (the first with a lockfile). The `stack.node.*` rows accept the rendered recipes (tested). A repo with hand-written `ui-*` recipes must delete them and re-render, or declare an `[[override]]`.

- Step input defaults (shelf-9hne): the blueprint owns each known step's input globs per stack and renders them to `.blueprint/step-inputs.toml` (typecheck, deps, arch: python files, pyproject, uv.lock; scripts: `*.sh`, `.shellcheckrc`; blueprint, secrets, lint-changed, test: `*` with the reason). The repo's `gate-inputs.toml` holds only exceptions: a list widens a default, a step of its own declares its globs, `[narrow] <step> = "<why>"` replaces a default. `gate.step-inputs` now passes a repo with no `gate-inputs.toml` when every step has a default; new row `gate.narrowed-inputs-have-a-reason`. A repo re-renders and deletes the keys that equal a default and the `[wide]` entries of default-wide steps (a stale `[wide]` entry still fails).

## 0.15.0

- The gate has fewer steps. `blueprint` now runs the commit guard, the linter preset check, the render check and the audit in one process (`blueprint gate blueprint`); `lint-changed` (and `lint`) also run codespell; the standard list drops `guard`, `preset`, `render` and `spell-changed` (their recipes stay for hooks and humans). A consumer's `gate-inputs.toml` keys for dropped steps match nothing (an unkeyed step always runs); re-key `lint-changed` to `*` and `blueprint` to `*`. `gate.runs-blueprint` accepts `blueprint gate blueprint`; the python-uv spelling row accepts `blueprint gate lint`. Corpus diff against 0.14.2: no `passing -> failing`; the moves are the linter/tests rows below and `gate.wide-inputs-have-a-reason` on a2kay (absent -> failing: its six `*` steps need `[wide]` entries).
- The steps runner (any-gate 0.5.0): SIGTERM and SIGHUP stop every step's tree; a step the gate stopped is a flag, not exit 125; a crashed step is a failed step; `GATE_FAIL_FAST`; a clean tree no gate has passed runs every declared step once.

- `gate.wide-inputs-have-a-reason` (new; written as "warns until the next audit", [Correction 2026-12-22: ADR 0018 has no warn state; the pin enforces a new row and a waiver waits.): a step declared `["*"]` in gate-inputs.toml needs a `[wide]` entry `<step> = "<kind>: <why>"`, kind one of change-set, self-keyed, reads-everything, outside-files. It does not guess what a recipe reads.
- The audit reads the justfile once per run (a2kay: 30 processes and 2.4 s became 20 and 1.8 s); the steps runner shows a failure as it lands and takes `--fail-fast` and `--step-limit` (any-gate 0.4.0).

- Test doubles: `Repo.env` drops the developer's `BLUEPRINT_TIMEOUT`, and `gate_py._lease_installed` is the one seam where the machine's `any_lease` changes the release run's command (both shapes tested).

- `agents.worktrees-in-sync` ignores the age of unmerged work while prek runs the pre-push hooks (`PRE_COMMIT_TO_REF` set): the push is the step that lands it, and the row used to refuse that push. Being behind main still fails. An ordinary audit is unchanged.

- `[tool.blueprint.test] randomize = true`: `blueprint gate test-all` (the release run) passes `-p randomly`; `check` does not. The repo keeps `-p no:randomly` in `addopts`.

- python-uv `tests` row also requires `filterwarnings` in `pyproject.toml` (`["error", ...]`: a leaked process, file or stream fails the test that made it). The `linter` row requires the bandit (`S`) and complexity (`C90`) rules, by name or through `ALL`. Both warn until the next audit (ADR 0018). [Correction 2026-12-22: ADR 0018 has no warn state; the pin enforces a new row and a waiver waits.] Corpus diff against 0.14.2: 7 of 42 repos move to not set up (a2kay tests; a2skill, a2web, iorlas-task-loop, mcp-gateway, mempalace, yosefactory linter).

## 0.14.2

- Snapshot also carries any-gate (the test-slot waiter names a hung holder's pid and age, repeats every 5 minutes) and the any-knowledge `working-with-agents` template (delivery scope for multi-ticket work).

- `blueprint check --brief` (what `just blueprint` prints) clips evidence to 200 and the fix to 240 characters, and says when it cut; the full text stays in `blueprint check`. A not-set-up standard row was ~1 KB each.

- Dead code removed (`LAYERS`, `OUTCOMES`, `_LINT_BEAD`, `CALLS_ID`); `render` uses `gate_graph.JUSTFILES`. No behaviour change.
- python-uv `tests` row also requires `--strict-markers` in pytest `addopts` (a marker typo fails instead of selecting nothing). New row: warns until the next audit (ADR 0018). [Correction 2026-12-22: ADR 0018 has no warn state; the pin enforces a new row and a waiver waits.]
- `blueprint.testing`: `run_cli` runs the engine in-process (no interpreter start per call); `Repo.git` turns commit and tag signing off so a developer's global config cannot hang a throwaway repo.
- `hooks.pre-push-is-the-gate` accepts a `git lfs push` hook (prek replaces LFS's own pre-push hook) and a hook that runs a `bash <script>.sh` whose script runs `just check`.
- `gate.no-ci` takes a per-workflow `[[override]] id = "gate.no-ci"` (scope, reason, expiry): no CI stays the default, a repo that needs one says so (ADR 0027 amended).

## 0.14.1

- Version files corrected: tag `blueprint-v0.14.0` was cut on a commit whose `pyproject.toml` still said 0.13.2 (0.13.1 and 0.13.2 had been released meanwhile). The code in `blueprint-v0.14.0` is the 0.14.0 content below; pin `blueprint-v0.14.1`, which carries it with the right version.

- The mcp framework rows (`build`, `tests`, `surface-integrity`) accept `blueprint gate test` as running pytest, so a repo on the standard rendered test step no longer fails them.

## 0.14.0

- **A comment or a message naming a tool no longer counts as running it**: the gate text the stack rows read drops comment lines and the text of `echo`/`printf` lines (a command chained after them still counts). Before, `# ruff check .` or `echo "docker build -f Dockerfile ."` passed the linter and Dockerfile-tests rows.
- `stack.roles` version 5: the python-uv `tests` role also needs `pytest-timeout` in the dependencies and `timeout = <seconds>` in `[tool.pytest.ini_options]` (a hung test fails the run; no repository has CI to kill it). It warns until the next audit (ADR 0018). [Correction 2026-12-22: ADR 0018 has no warn state; the pin enforces a new row and a waiver waits.]
- Editor and interpreter litter (`.DS_Store`, `.pyc`, `.swp`) beside reached code no longer changes a test unit's key. The rendered `deps` recipe hands package folders to `xargs` NUL-separated.
- `agents.worktrees-in-sync` and `agents.other-worktrees` compare against `origin/main` when it exists (a clone's local `main` goes stale beside worktrees), else `main`.
- `lint` and `spell` (whole-repo linters) render without `release-gate`; only the release recipes are opt-in.
- Units under `pytest-cov` run with `--cov-fail-under=0`: the floor is applied once, to the combined data.
## 0.13.2

- Snapshot only, no blueprint change: carries git-porcelain 0.31.0 (`take_branch`/`restart_branch` `track=`, `BranchTaken.upstream`).

## 0.13.1

- Snapshot only, no blueprint change: carries any-agent 0.23.0 (`Harness.effort_levels`, `Summary.res["tokens"]["reasoning"]`).

## 0.13.0

- Node coverage floors and alternatives are judged in the node project's folder (`ui/`), not the repo root; the coverage config accepts any `vitest.config.*` extension.
- Python stack rows recognize pinned Ruff commands through `uv tool run` and `uvx`; mixed-stack tests verify `node-tooling` edges.
- Gate tests refuse invalid or unowned units; CLI-filtered runs cannot populate plain-run coverage caches. Keys include external test
  configuration and test package initializers. Recipe checks resolve imported/defaulted recipes and quoted or continued calls; Node
  installs use the detected folder and its lockfile. Lint preserves the first failure, including signal exits, while running both tools.
- Release recipes render only with `[tool.blueprint.gate] release-gate = true`; measured test units can enforce their floor inside `check`.
- Rendered `tools` installs Node dependencies after mise in the detected folder, using npm, pnpm or yarn only with its lockfile.
- `[tool.blueprint.test]` `pytest-args`, `marks` and `env` configure every test run and invalidate every unit's cached key.
- The `python-uv` stack accepts `ruff.toml` / `.ruff.toml` and `pyrefly.toml`, preserving lint-table and strict-preset requirements.
- `gate test-all` uses `[tool.coverage.report] fail_under` when `[tool.blueprint.test] floor` is unset, before falling back to 65.
- **Test units for a repo that is not a workspace**: `[tool.blueprint.test]` units, keys from the import graph, per-unit coverage data cached and combined before the floor (`coverage run` or pytest-cov). `gate_test.run`'s `pytest_args` defaults to none with coverage.
- New rows: `gate.recipe-shadowing`, `gate.recipe-calls`, `agents.other-worktrees` (audit-only). `agents.worktrees-in-sync` (version 2) judges this worktree only.
- New stack `node-tooling` for a build-tool-only `package.json`.
- **The python steps are engine commands**: `blueprint gate lint|format|spell|test-all`, with `lint-changed` and `spell-changed` in `check`; a repo's paths, extra steps and floor are data in `[tool.blueprint.gate]` and `[tool.blueprint.test]`, so it defines no recipe of its own. `check-all` runs `check-extra`. `stack.roles` is version 4.
- `stack.dockerfile.tests` needs a `docker build` line naming the path (`--check` counts). `gate.clean-clone` shows the failing step and 20 lines of its log. See ADR 0033.

## 0.12.0

- `blueprint` opts in to the public-`Any` rule: each remaining `Any` in a public signature is parsed TOML and says so. `check_dockerfile_pins` and `testing` bound their git calls with `timeout=` (a git timeout in the recipe falls back to the file walk).

## 0.11.0

- `gate.clean-clone` points mise at the injected env's `HOME` (`$HOME/.config/mise`), not the process home.

## 0.10.0

- **Breaking: `secret_scan.scan(repo, mode)` and `Mode` are gone.** `scan_staged(repo)`, `scan_range(repo)` and `scan_full(repo)` are the three scans; `python -m blueprint.secret_scan staged|range|full` is unchanged.
- `stack.shelf-sources` fails mixed shelf tags/spellings and re-pinning overrides; `init` normalizes them.
- Gate steps declare their inputs (`gate-inputs.toml`); an unaffected step is not started; new `gate.step-inputs` audit row. `stack.agent-cli-pins` added.
- The knowledge, ADR and agent-docs checks moved to the `any-knowledge` package.

## 0.8.0

- **Breaking: `runner.run` lost its `audit` flag.** `run(...)` is the per-commit gate, `run_audit(...)` also runs the audit-only checks (the CLI picks one by `--audit`). What is checked and rendered is unchanged.
- **Breaking: `report.write` lost its `prune` flag.** `write(...)` prunes the reports of a concern the run no longer has, `write_concern(...)` (a one-concern run) leaves the others. Written files are unchanged.
- Test helper `Repo.write(..., executable=True)` is now `Repo.write_executable(...)`.
- Every text read and write carries `encoding="utf-8"`; every `errors="replace"` carries a `# lossy-ok:` marker; globs that feed output are wrapped in `sorted()`. No output changes on a UTF-8 machine.
- `secret_scan` and `guard`: every child process has a timeout (a hang is `ScanError`, or exit 2 for the guard, never a pass); `secret_scan` no longer reads `os.environ` or calls `shutil.which` (a missing gitleaks is the same `ScanError` message).
- Left alone on purpose: the engine is stdlib only (it runs from a bare clone on `PYTHONPATH`, README), so it does not use stream-proc, child-env, content-digest or any-clock.
