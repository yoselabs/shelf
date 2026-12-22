"""Hook anti-patterns (mission blueprint-multi-stack-contracts, design D6): what a hook config does that costs a commit or hides a failure.

The hook config (`.config/pre-commit-config.yaml`; the root `.pre-commit-config.yaml` while a repo has not moved, ADR 0035) is read as text,
a block per `- id:` (blueprint has no YAML dependency). Every finding names the hook and the
line to change or delete. The pre-push gate itself, bd's events and the installed files are `gate.hooks-recipe` and `gate.hooks-installed`.

One gate per tree: the pre-push hook is the only hook that runs the whole gate. A post-merge gate re-ran `just check` on every
merge and the push ran it again (2026-12-19); a tree no receipt names gets its full gate at the push.
"""

from __future__ import annotations

import re
from dataclasses import dataclass
from pathlib import Path
from typing import TYPE_CHECKING

from blueprint import hook_config
from blueprint.fix import Fix
from blueprint.model import check, failing, not_applicable, passing

if TYPE_CHECKING:
    from blueprint.model import Context, Finding

_NONE = "no hook config: nothing to judge (gate.hooks-recipe asks for one)"
_ID = re.compile(r"^\s*-\s*id:\s*['\"]?([\w./-]+)", re.MULTILINE)
_STAGES = re.compile(r"^\s*stages:\s*\[(.*?)\]", re.MULTILINE)
_ENTRY = re.compile(r"^\s*entry:\s*(.+?)\s*$", re.MULTILINE)
# Per-commit stages: a hook here delays every commit, so it must be fast. A hook with no `stages:` runs at pre-commit.
_AT_COMMIT = {"pre-commit", "commit", "prepare-commit-msg", "commit-msg", "pre-merge-commit"}
_TESTS = re.compile(
    r"\bpytest\b|\bjust\s+(?:check|test-all)\b|\bmake\s+(?:check|test)\b|\bdotnet\s+test\b|\bnpm\s+(?:run\s+)?test\b|\bcargo\s+test\b|\bgo\s+test\b"
    r"|\byarn\s+test\b|\bpnpm\s+(?:run\s+)?test\b"
)
# The keyed entries: `gate-runner` skips a unit whose inputs already passed, so they cost nothing on a repeat commit.
_KEYED_TESTS = re.compile(r"\bblueprint\s+gate\s+test\b|\bjust\s+test(?![\w-])")
_GATE = re.compile(r"\b(?:just|make)\s+check\b")
_BD = re.compile(r"\bbd\s+(?:hooks\s+run|dolt\s+push|sync)\b")
# Git LFS uploads its objects from its own pre-push hook, which prek replaces: a hook that runs it is not a second gate.
_LFS = re.compile(r"\bgit\s+lfs\s+push\b")
_SCRIPT = re.compile(r"^(?:ba|z)?sh\s+(\S+\.sh)\b")
_ALWAYS_OK = re.compile(r"\|\|\s*(?:true|exit\s+0|:)(?!\w)|;\s*exit\s+0\s*['\"]?\s*$")
_CLONE = re.compile(r"\bSHELF_HOME\b|\.\./shelf\b|~/Workspaces/shelf|\$HOME/Workspaces/shelf|\$\{HOME\}/Workspaces/shelf")


@dataclass(frozen=True)
class Hook:
    id: str
    line: int
    text: str
    stages: frozenset[str]
    entry: str

    @property
    def at_commit(self) -> bool:
        return bool(self.stages & _AT_COMMIT)


def installed_hooks_dir(ctx: Context) -> Path:
    """The clone's git hooks directory (`core.hooksPath` aside), absolute."""
    path = Path((ctx.git("rev-parse", "--git-path", "hooks") or ".git/hooks").strip())
    return path if path.is_absolute() else ctx.repo / path


def hooks_in(config: str) -> list[Hook]:
    found = list(_ID.finditer(config))
    ends = [m.start() for m in found[1:]] + [len(config)]
    hooks: list[Hook] = []
    for m, end in zip(found, ends, strict=True):
        text = config[m.start() : end]
        stages = _STAGES.search(text)
        names = {s.strip().strip("'\"") for s in stages.group(1).split(",")} if stages else {"pre-commit"}
        entry = _ENTRY.search(text)
        hooks.append(Hook(m.group(1), config.count("\n", 0, m.start()) + 1, text, frozenset(names - {""}), entry.group(1) if entry else ""))
    return hooks


def _is_gate(hook: Hook) -> bool:
    return "pre-push" in hook.stages and bool(_GATE.search(hook.entry))


def _runs_gate_script(ctx: Context, hook: Hook) -> bool:
    """A pre-push hook whose entry is `bash <script>.sh` and whose script runs `just check`: the gate behind a wrapper."""
    shell = _SCRIPT.match(hook.entry)
    return "pre-push" in hook.stages and shell is not None and bool(_GATE.search(ctx.read(shell.group(1)) or ""))


def _named(hooks: list[Hook]) -> str:
    return ", ".join(f"{h.id} (line {h.line})" for h in hooks)


@check("hooks.no-tests-at-commit", "no hook that runs at commit time runs the test suite or the gate: tests belong to the pre-push gate")
def no_tests_at_commit(ctx: Context) -> Finding:
    """A commit is the fastest loop a person has; a suite in it is skipped with --no-verify, and then nothing guards the push."""
    config = hook_config.read(ctx)
    if config is None:
        return not_applicable(_NONE)
    slow = [h for h in hooks_in(config) if h.at_commit and _TESTS.search(_KEYED_TESTS.sub("", h.entry))]
    if slow:
        return failing(
            f"a commit-time hook runs tests: {_named(slow)}",
            "set `stages: [pre-push]` on it, or delete it: the pre-push `gate` hook runs `just check`; commit hooks stay format and lint "
            "(`blueprint gate test` and `just test` are allowed: they skip a unit whose inputs already passed)",
        )
    return passing("no commit-time hook runs tests or the gate")


@check("hooks.pre-push-is-the-gate", "pre-push hooks are only the gate, bd's own and git lfs push: no second, partial gate")
def pre_push_is_the_gate(ctx: Context) -> Finding:
    """A pre-push lint or test beside the gate disagrees with it, and one of the two is what people trust."""
    config = hook_config.read(ctx)
    if config is None:
        return not_applicable(_NONE)
    extra = [
        h
        for h in hooks_in(config)
        if "pre-push" in h.stages and not (_is_gate(h) or _runs_gate_script(ctx, h) or _BD.search(h.entry) or _LFS.search(h.entry))
    ]
    if extra:
        return failing(
            f"pre-push runs something other than the gate: {_named(extra)}",
            "move its check into a `just check` step and delete the hook",
        )
    return passing("pre-push runs the gate and bd's events only")


@check("hooks.fail-closed", "no hook swallows its own failure (`|| true`, a trailing `exit 0`)")
def fail_closed(ctx: Context) -> Finding:
    """A hook that cannot fail says nothing: a consumer's push `Passed` while the Dolt push failed."""
    config = hook_config.read(ctx)
    if config is None:
        return not_applicable(_NONE)
    soft = [h for h in hooks_in(config) if _ALWAYS_OK.search(h.entry)]
    if soft:
        return failing(
            f"a hook exits 0 whatever happens: {_named(soft)}",
            "delete the `|| true` or `exit 0`; an optional step prints FAILED and exits non-zero unless an env var allows it",
        )
    return passing("no hook ends in an unconditional exit 0")


@check(
    "hooks.no-clone-path",
    "no hook is resolved through a shelf clone (SHELF_HOME, ../shelf, ~/Workspaces/shelf): the tool is a pinned dependency",
)
def no_clone_path(ctx: Context) -> Finding:
    """A path into a clone is another machine's layout: the hook breaks (or silently skips) on a fresh checkout and in a worktree."""
    config = hook_config.read(ctx)
    if config is None:
        return not_applicable(_NONE)
    bad = [h for h in hooks_in(config) if any(_CLONE.search(ln) for ln in h.text.splitlines() if not ln.lstrip().startswith("#"))]
    if bad:
        return failing(
            f"a hook reaches into a shelf clone: {_named(bad)}",
            "run it through the pinned dependency instead (`uv run blueprint gate guard`, `uv run python -m gate_runner ...`)",
        )
    return passing("no hook path goes through a shelf clone")


@check(
    "hooks.gate-always-runs",
    "the pre-push gate hook sets always_run and has no files filter, so a push cannot skip it by touching other files",
)
def gate_always_runs(ctx: Context) -> Finding:
    """prek skips a hook whose `files` match nothing, so a gate with a filter is skipped by a push that touches other files."""
    config = hook_config.read(ctx)
    if config is None:
        return not_applicable(_NONE)
    gates = [h for h in hooks_in(config) if _is_gate(h)]
    if not gates:
        return not_applicable("no pre-push gate hook (gate.hooks-recipe asks for one)")
    leaky = [
        h
        for h in gates
        if not re.search(r"^\s*always_run:\s*true\b", h.text, re.MULTILINE)
        or re.search(r"^\s*(?:files|exclude|types):", h.text, re.MULTILINE)
    ]
    if leaky:
        return failing(
            f"the gate hook can be skipped (no `always_run: true`, or a files/exclude/types filter): {_named(leaky)}",
            "give it `always_run: true` and `pass_filenames: false`, and remove its `files`, `exclude` and `types` keys",
        )
    return passing("the gate hook always runs")


# A plain (unquoted) YAML scalar cannot hold `: ` or ` #`; prek then fails to parse the whole file and no hook runs.
_PLAIN_BAD = re.compile(r": |\s#")


@check("hooks.parses", "no hook `entry:` is an unquoted YAML value that YAML cannot read (a `: ` or ` #` inside it)")
def parses(ctx: Context) -> Finding:
    """prek refuses a file with such a line, and then no hook runs at all; the gate had passed it (2026-11-21)."""
    config = hook_config.read(ctx)
    if config is None:
        return not_applicable(_NONE)
    bad = []
    for number, line in enumerate(config.splitlines(), 1):
        m = re.match(r"^\s*(?:-\s+)?(entry|name|args):\s*(\S.*)$", line)
        if m and m.group(2)[0] not in "'\"|>[{&*!" and _PLAIN_BAD.search(m.group(2)):
            bad.append(f"line {number} ({m.group(1)})")
    if bad:
        return failing(
            f"an unquoted value YAML cannot read: {', '.join(bad)}",
            "quote the value (single quotes, doubling any inner ones) or drop the `: ` / ` #` from the text; "
            "prek parses the whole file or runs nothing",
        )
    return passing("every entry, name and args value is readable YAML")


# The hooks whose entry the recipe owns: the rest of a hook config is the consumer's.
_RECIPE_OWNED = ("blueprint-hook", "gate")
_UV_FLAG = re.compile(r"--frozen|--project \S+")
_UV_FLAGS = re.compile(r"uv run ((?:(?:--frozen|--project \S+) )+)")


def _same_uv_flags(entry: str) -> str:
    """The entry with the flags after each `uv run` in a fixed order: `--frozen --project x` and `--project x --frozen` are one command."""
    return _UV_FLAGS.sub(lambda m: "uv run " + " ".join(sorted(_UV_FLAG.findall(m.group(1)))) + " ", entry)


def recipe_owned_entries(repo: Path) -> dict[str, str]:
    """Hook id -> the entry the recipe gives it, for the hooks the recipe owns."""
    return {h.id: h.entry for h in hooks_in(hook_config.recipe_text(repo)) if h.id in _RECIPE_OWNED}


def restore_entries(config: str, shipped: dict[str, str]) -> str:
    """The hook config with each recipe-owned hook's `entry:` line the recipe's; every other line stays as it is."""
    out = config
    for hook in reversed(hooks_in(config)):
        want = shipped.get(hook.id)
        if want is None or _same_uv_flags(hook.entry) == _same_uv_flags(want):
            continue
        start = config.index(hook.text)
        line = _ENTRY.search(hook.text)
        if line is None:
            continue
        cut = start + line.start(1)
        out = out[:cut] + want + out[start + line.end(1) :]
    return out


def _restore_hook_entries(ctx: Context) -> Fix | None:
    """A recipe-owned hook (`blueprint-hook`, `gate`) whose entry drifted: its `entry:` line becomes the recipe's, the rest stays."""
    where = hook_config.locate(ctx.repo)
    shipped = recipe_owned_entries(ctx.repo)
    if not (ctx.repo / where).is_file():
        return None
    return Fix(edits={where: lambda text: restore_entries(text, shipped)})


@check(
    "hooks.entry-is-the-recipe",
    "the blueprint-hook and gate entries are the recipe's, so a hand edit shows as drift",
    fix=_restore_hook_entries,
)
def entry_is_the_recipe(ctx: Context) -> Finding:
    """The recipe is written once; an entry edited since (the gate as bare `just check`, which has no pre-push skip) drifts silently."""
    config = hook_config.read(ctx)
    if config is None:
        return not_applicable(_NONE)
    shipped = recipe_owned_entries(ctx.repo)
    drifted = [(h, shipped[h.id]) for h in hooks_in(config) if h.id in shipped and _same_uv_flags(h.entry) != _same_uv_flags(shipped[h.id])]
    if drifted:
        return failing(
            "a hook entry differs from the recipe: " + "; ".join(f"{h.id} (line {h.line}) should be `{want}`" for h, want in drifted),
            "run `blueprint apply` (it writes the recipe's entry), or restore it by hand",
        )
    return passing("the recipe-owned hook entries are the recipe's")
