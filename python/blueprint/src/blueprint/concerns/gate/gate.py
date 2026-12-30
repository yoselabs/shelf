from __future__ import annotations

from blueprint.concerns.gate import (
    gate_arg,
    gate_audit_leftovers,
    gate_check_managed,
    gate_clone,
    gate_code_owned,
    gate_command,
    gate_git,
    gate_guards,
    gate_input_names,
    gate_inputs,
    gate_just_comment_paths,
    gate_just_fmt,
    gate_just_quoting,
    gate_lfs,
    gate_minimum_version,
    gate_module_declared,
    gate_module_snippets,
    gate_no_ci,
    gate_one_test_run,
    gate_ratchets,
    gate_reads,
    gate_recipes,
    gate_script,
    gate_shellcheck,
)
from blueprint.concerns.git_hooks import gate_hooks
from blueprint.model import check

check("gate.one-command", "`just check` exists and every recipe it names resolves")(gate_command.one_command)
check(
    "gate.check-managed",
    "`just check` is blueprint's rendered gate: the repo defines no `check` recipe of its own",
    fix=gate_check_managed.managed_check,
)(gate_check_managed.check_managed)
check("gate.runner", "the gate runner is just: a justfile holds the gate, not a Makefile")(gate_command.runner)
check("gate.no-ci", "the repo holds no GitHub Actions configuration (no repository has CI, ADR 0027)")(gate_no_ci.no_ci)
check(
    "gate.no-audit-leftovers",
    "docs/blueprint holds no tracked audit baseline (checkpoints.txt) or narrative report: the audit writes nothing tracked (ADR 0018)",
    fix=gate_audit_leftovers.remove_leftovers,
)(gate_audit_leftovers.audit_leftovers)
check(
    gate_input_names.ROW,
    "every gate input declaration names a live step, beyond the once-recorded historical orphans",
    fix=gate_inputs.repair_input_names,
)(gate_inputs.input_names)
check(
    "gate.step-inputs",
    "every `check` step has inputs: the blueprint default or the repo exception in gate-inputs.toml, so an unaffected commit does no work",
)(gate_inputs.step_inputs)
check(
    "gate.narrowed-inputs-have-a-reason",
    "a step narrowing its default inputs has a reason and an exact, valid owner approval recorded through blueprint exception",
    version=2,
)(gate_inputs.narrowed_inputs)
check("gate.wide-inputs-have-a-reason", "every gate step declared `*` (runs on any change) says why in gate-inputs.toml's [wide]")(
    gate_inputs.wide_inputs
)
check(
    "gate.hooks-recipe",
    "prek owns the git hooks through .pre-commit-config.yaml and pre-push runs the gate",
    version=5,
)(gate_hooks.hooks_recipe)
check(
    "gate.hooks-installed",
    "the installed git hooks are prek's, in .git/hooks, pre-push included",
    version=4,
    audit_only=True,
    fix=gate_hooks.unset_hooks_path,
)(gate_hooks.hooks_installed)
check(
    "gate.runs-blueprint",
    "`just check` runs blueprint's per-commit checkpoints (`just blueprint`)",
    version=2,
)(gate_guards.runs_blueprint)
check("gate.guards-have-red-tests", "every repo-local script `just check` runs has a test that names it", version=2)(
    gate_guards.guards_have_red_tests
)
check("gate.clean-clone", "a fresh clone passes `just check` within its recorded budget", audit_only=True)(gate_clone.clean_clone)
check("gate.checkers-wired", "every check/lint script under tools/ or scripts/ is run by `just check`")(gate_guards.checkers_wired)
check("gate.superseded-scripts", "no gate script the shelf now ships as a package is copied into tools/ or scripts/")(
    gate_guards.superseded_scripts
)
check("gate.default-branch", "the default branch is `main`", audit_only=True)(gate_git.default_branch)
check("gate.git-remote", "an `origin` remote exists, so pushes and bd's Dolt sync have somewhere to go", audit_only=True)(
    gate_git.git_remote
)
check("gate.lfs-binaries", "in a repo that uses LFS, every binary blob in git is an LFS pointer")(gate_lfs.lfs_binaries)
check("gate.git-config-clean", "this clone's own git config sets neither core.worktree nor core.bare", audit_only=True)(
    gate_git.git_config_clean
)
check("gate.lfs-installed", "in a repo that uses LFS, this clone has git-lfs and its filter installed", audit_only=True)(
    gate_lfs.lfs_installed
)
check(
    "gate.recipe-calls",
    "every recipe's call of blueprint uses flags that exist and runs the pinned engine, never a shelf clone",
)(gate_recipes.calls)
check(
    "gate.recipe-shadowing",
    "the justfile redefines no recipe blueprint renders unless an [[override]] declares why (a shadowed step is unchecked)",
)(gate_recipes.shadowing)
check("gate.one-test-run", "the suite runs in the rendered `test` step only: a pytest under `check-extra` runs it twice")(
    gate_one_test_run.one_test_run
)
check("gate.just-minimum-version", "the just text declares `set minimum-version`, so an older just says which version it needs")(
    gate_minimum_version.minimum_version
)
check("gate.just-quoting", "no recipe parameter stands outside quotes in a shell body (it splits on spaces)")(
    gate_just_quoting.just_quoting
)
check("gate.just-comment-paths", "a backticked path in a justfile comment exists (from the repo root or the comment's module folder)")(
    gate_just_comment_paths.comment_paths
)
check(
    "gate.just-fmt",
    "every justfile (the root one, the rendered parts, each module) is what `just --fmt` writes",
    fix=gate_just_fmt.format_justfiles,
)(gate_just_fmt.just_fmt)
check("gate.just-script", "a bash recipe is `[script]` under one strict `set script-interpreter`, not a shebang header written by hand")(
    gate_script.script
)
check(
    "gate.just-arg", "a recipe parameter its body compares against fixed words carries an `[arg(pattern=...)]` (a bad value fails at parse)"
)(gate_arg.arg)
check(
    "gate.just-shellcheck",
    "every shell recipe passes shellcheck; line recipes run in separate shells and historical findings only shrink",
    version=2,
    fix=gate_shellcheck.freeze,
)(gate_shellcheck.shellcheck)
check("gate.code-owned", "every code file belongs to a [[module]], hidden folders included")(gate_code_owned.code_owned)
check(
    "gate.module-declared",
    "every code folder below the root is a declared [[module]] named by its folder, with its folder and the mod.just its recipes need",
)(gate_module_declared.module_declared)
check(
    "gate.module-snippets",
    "the plugin snippets composed into a module do not collide with each other or with its mod.just, and fit its stacks",
)(gate_module_snippets.module_snippets)
check(
    "gate.ratchets",
    "every declared [[ratchet]] measures at or below its recorded number in .config/ratchets.json: a ratchet only shrinks",
)(gate_ratchets.ratchets)
check(
    "gate.test-reads-match",
    "every `reads` glob of a test unit matches a tracked file below the module folder that declares it, so the unit's key sees the file",
)(gate_reads.reads_match)
