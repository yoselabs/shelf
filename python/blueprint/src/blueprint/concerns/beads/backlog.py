from __future__ import annotations

import json
import re
from collections import Counter

from blueprint import hook_config, listing
from blueprint.concerns.git_hooks.hooks import installed_hooks_dir
from blueprint.model import USES_BEADS, Context, Finding, FixedBy, Profile, check, failing, not_checked, not_set_up, passing, uses_beads

STRICT = {
    "no-git-ops": "true",
    "create.require-description": "true",
    "validation.on-create": "error",
    "validation.on-close": "error",
    "validation.metadata.mode": "error",
    "export.auto": "false",
    "export.git-add": "false",
    "import.auto": "false",
    "dolt.auto-push": "true",
}
_METRICS_ENV = "BD_DISABLE_METRICS"
_LINT_MISSING = re.compile(r"Missing: ## (.+?)\s*$", re.MULTILINE)
_LINT_BLOCK = re.compile(r"^(\S+) \[[^\]]+\]:.*(?:\n(?!\S+ \[).*)*", re.MULTILINE)
_LINT_NAMED = 5


def _settings_env(ctx: Context) -> dict[str, str] | None:
    raw = ctx.read(".claude/settings.json")
    if raw is None:
        return {}
    try:
        env = json.loads(raw).get("env", {})
    except (json.JSONDecodeError, AttributeError):
        return None
    return {str(k): str(v) for k, v in env.items()} if isinstance(env, dict) else {}


_NO_BD = "install beads (https://github.com/gastownhall/beads) and run the audit from a clone with its database"


@check("backlog.tracker", "the repo tracks its work in beads")
def tracker(ctx: Context) -> Finding:
    if ctx.read(".beads/config.yaml") is None:
        return not_set_up("no .beads/config.yaml", "`bd init`, then apply the strict settings (backlog.strict-config)", FixedBy.AUTO)
    return passing("beads initialised (.beads/config.yaml)")


@check(
    "backlog.strict-config",
    "bd's effective config is the strict set, none of it from the environment",
    applies=uses_beads,
    applies_when=USES_BEADS,
    audit_only=True,
    version=3,
)
def strict_config(ctx: Context) -> Finding:
    linked = ctx.path(".git").is_file()
    env = {**ctx.env, "BEADS_DIR": str(ctx.path(".beads").resolve())} if linked else ctx.env
    done = ctx.run("bd", "config", "show", "--json", timeout=60, env=env)
    if done is None or done.returncode != 0:
        if linked:
            return not_checked(
                "`bd config show --json` did not answer for the edited worktree's .beads/config.yaml",
                "inspect this branch's .beads/config.yaml and bd's config probe failure; do not initialize a private worktree database",
            )
        return not_checked("`bd config show --json` did not answer", _NO_BD)
    try:
        shown = [(str(e["key"]), str(e["value"]), str(e.get("source", ""))) for e in json.loads(done.stdout)]
    except (json.JSONDecodeError, KeyError, TypeError):
        return not_checked("`bd config show --json` printed something that is not its JSON")
    wrong: list[str] = []
    for key, want in STRICT.items():
        seen = [(value, source) for k, value, source in shown if k == key]
        if not seen:
            wrong.append(f"{key} unset (want {want})")
            continue
        value, source = min(seen, key=_precedence)
        if value != want:
            wrong.append(f"{key}={value} (want {want})")
        elif source == "env":
            wrong.append(f"{key} comes from an env var, not .beads/config.yaml")
        elif source != "config.yaml":
            wrong.append(f"{key} comes from {source}, not .beads/config.yaml")
    if wrong:
        return failing("; ".join(wrong), _remediation(wrong), FixedBy.AGENT)
    return passing(f"{len(STRICT)} strict settings in effect from .beads/config.yaml")


def _precedence(entry: tuple[str, str]) -> tuple[int, str, str]:
    value, source = entry
    return ({"env": 0, "config.yaml": 1}.get(source, 2), source, value)


def _remediation(wrong: list[str]) -> str:
    keys = [k for k in STRICT if any(w.startswith((f"{k}=", f"{k} ")) for w in wrong)]
    lines = "; ".join(f"{k}: {STRICT[k]}" for k in keys)
    return (
        f"edit .beads/config.yaml directly (a dotted key is nested YAML, `import.auto` is `import:` then `  auto: false`): {lines}; "
        "not `bd config set`, which writes bd's database; unset any BD_*/BEADS_* override, then confirm `bd config show --json` "
        'lists each with "source": "config.yaml"'
    )


_ROOT_LOCK = ".beads.gate.lock"


@check(
    "backlog.lock-ignored",
    "bd's lock file beside .beads/ (.beads.gate.lock) is git-ignored",
    applies=uses_beads,
    applies_when=USES_BEADS,
    fix="blueprint.fixes.ignore_paths:backlog_lock",
)
def lock_ignored(ctx: Context) -> Finding:
    done = ctx.run("git", "check-ignore", "-q", "--no-index", _ROOT_LOCK)
    if done is None or done.returncode > 1:
        return ctx.not_a_repository()
    if done.returncode == 0:
        return passing(f"{_ROOT_LOCK} is git-ignored")
    return failing(f"{_ROOT_LOCK} is not git-ignored: bd writes it at the repo root", f"add `{_ROOT_LOCK}*` to .gitignore", FixedBy.AUTO)


@check(
    "backlog.no-tracked-export",
    "no beads JSONL export is tracked by git (the Dolt history is the record)",
    applies=uses_beads,
    applies_when=USES_BEADS,
)
def no_tracked_export(ctx: Context) -> Finding:
    listed = ctx.listing()
    if listed is None:
        return ctx.not_a_repository()
    tracked = [p for p in listing.under(listed.tracked, ".beads") if p.endswith(".jsonl")]
    if tracked:
        return failing(
            f"tracked: {', '.join(tracked)}",
            f"git rm --cached {' '.join(tracked)}; add `*.jsonl` to .beads/.gitignore",
            FixedBy.AUTO,
        )
    return passing("no JSONL under .beads is tracked")


@check(
    "backlog.no-export-file",
    "no .beads/issues.jsonl on disk: it is a passive export, not a sync path",
    applies=uses_beads,
    applies_when=USES_BEADS,
)
def no_export_file(ctx: Context) -> Finding:
    if not ctx.path(".beads/issues.jsonl").exists():
        return passing("no .beads/issues.jsonl")
    return failing(
        ".beads/issues.jsonl exists: a passive export that nothing syncs from, so it only goes stale and misleads",
        "delete it (rm .beads/issues.jsonl); keep export.auto and export.git-add false (backlog.strict-config). Recovery is the Dolt "
        "remote (refs/dolt/data), pulled with `bd sync`, not this file",
    )


_SYNC_REMOTE = re.compile(r"^sync:\s*\n\s+remote:\s*['\"]?([^'\"\s]+)", re.MULTILINE)


def _same_place(url: str) -> str:
    plain = url.removeprefix("git+")
    found = re.match(r"^[\w.-]+@([\w.-]+):(.+)$", plain) or re.match(r"^[a-z+]+://(?:[^@/]+@)?([^/:]+)(?::\d+)?/(.+)$", plain)
    if found is None:
        return plain
    return f"{found.group(1)}/{found.group(2)}".removesuffix(".git").strip("/").lower()


@check(
    "backlog.no-duplicate-remote",
    "`sync.remote` does not repeat git origin (bd derives the Dolt remote from origin; a copy drifts, e.g. ssh against https)",
    applies=uses_beads,
    applies_when=USES_BEADS,
)
def no_duplicate_remote(ctx: Context) -> Finding:
    committed = ctx.git("show", ":.beads/config.yaml")
    config = ctx.read(".beads/config.yaml") if committed is None else committed
    found = _SYNC_REMOTE.search(config or "")
    if found is None:
        return passing("no sync.remote: bd uses git origin")
    origin = ctx.git("remote", "get-url", "origin")
    if origin is None or not origin.strip():
        return passing("sync.remote is set and the repo has no git origin to repeat")
    remote = found.group(1)
    if _same_place(remote) != _same_place(origin.strip()):
        return passing("sync.remote names a different repository than origin")
    return failing(
        f"sync.remote {remote} repeats git origin {origin.strip()}"
        + ("" if remote.removeprefix("git+") == origin.strip() else " (only the transport differs)"),
        "delete the `sync:` block from .beads/config.yaml and commit it: bd takes the Dolt remote from git origin, so the clone's "
        "own transport always works; a copy goes wrong the day one machine uses ssh and another https",
    )


_BD_EVENTS = ("pre-commit", "post-merge", "pre-push", "post-checkout", "prepare-commit-msg")
_BEADS_MARKER = "BEGIN BEADS INTEGRATION"


@check(
    "backlog.hooks-recipe",
    "bd's five events run from the prek config (`bd hooks run <event>`), the config installs every stage, and no bd hook files are tracked",
    applies=uses_beads,
    applies_when=USES_BEADS,
    version=2,
)
def hooks_recipe(ctx: Context) -> Finding:
    where = hook_config.locate(ctx.repo)
    config = hook_config.read(ctx)
    if config is None:
        return not_set_up(
            f"no hook config ({where})",
            f"`uv run blueprint apply --approve DIGEST` writes the recipe; {hook_config.SHARED_HOOKS}",
            FixedBy.AUTO,
        )
    problems: list[str] = []
    listed = ctx.listing()
    tracked: list[str] = []
    if listed is not None:
        tracked = [*listing.under(listed.tracked, ".beads/hooks"), *listing.under(listed.tracked, ".beads-hooks")]
    if tracked:
        problems.append(f"bd's own hook files are tracked ({len(tracked)}): git rm -r --cached .beads/hooks")
    missing = [e for e in _BD_EVENTS if f"bd hooks run {e}" not in config]
    if missing:
        problems.append(f"bd events not run from {where}: {', '.join(missing)}")
    uninstalled = [e for e in _BD_EVENTS if e not in hook_config.install_types(config)]
    if uninstalled:
        problems.append(
            f"default_install_hook_types leaves out {', '.join(uninstalled)}, so `prek install` never installs "
            + ("them" if len(uninstalled) > 1 else "it")
            + (" (no pre-push: a git push runs no `bd sync`)" if "pre-push" in uninstalled else "")
        )
    if problems:
        return failing(
            "; ".join(problems),
            f"merge the recipe's bd `repo: local` block first under `repos:` in {where} and `default_install_hook_types` at the top, "
            f"keeping the hooks the repo already has (`blueprint apply` writes the recipe); "
            f"{hook_config.SHARED_HOOKS}; then `{hook_config.install_command(ctx.repo)}`",
        )
    return passing(f"{where} runs bd's five events")


@check(
    "backlog.hooks-installed",
    "bd has injected no block into the installed git hooks",
    applies=uses_beads,
    applies_when=USES_BEADS,
    audit_only=True,
    version=1,
)
def hooks_installed(ctx: Context) -> Finding:
    if ctx.git("rev-parse", "--git-dir") is None:
        return ctx.not_a_repository()
    hooks_dir = installed_hooks_dir(ctx)
    if not hooks_dir.is_dir():
        return passing("no hooks directory, so nothing injected")
    injected = sorted(
        p.name for p in hooks_dir.iterdir() if p.is_file() and _BEADS_MARKER in p.read_text(encoding="utf-8", errors="replace")
    )  # lossy-ok: parse
    if injected:
        fix = f"{hook_config.SHARED_HOOKS}; bd hooks uninstall; {hook_config.install_command(ctx.repo)}"
        return failing(f"bd injected its block into {', '.join(injected)}", fix, FixedBy.AUTO)
    return passing("no bd block in the installed hooks")


@check(
    "backlog.worktree-database",
    "a linked git worktree holds no bd database of its own: every worktree shares the main checkout's",
    applies=uses_beads,
    applies_when=USES_BEADS,
)
def worktree_database(ctx: Context) -> Finding:
    if not ctx.path(".git").is_file():
        return passing("not a linked worktree")
    if not ctx.path(".beads/embeddeddolt").exists():
        return passing("this worktree uses the main checkout's bd database")
    return failing(
        ".beads/embeddeddolt exists in this worktree: bd has a private database here (BEADS_DIR set to this worktree, or bd init or "
        "bootstrap run here); beads written to it are lost with the worktree and auto-push warns `remote 'origin' not found`",
        "check it holds nothing you need (`BEADS_DIR=$PWD/.beads bd stats`), then "
        "`rm -rf .beads/embeddeddolt .beads/backup .beads/push-state.json`; unset BEADS_DIR; "
        "`bd where` must then name the main checkout's .beads/embeddeddolt",
    )


@check(
    "backlog.no-local-override",
    "nothing outside .beads/config.yaml weakens bd: no config.local.yaml, no BD_* in the session env",
    applies=uses_beads,
    applies_when=USES_BEADS,
)
def no_local_override(ctx: Context) -> Finding:
    problems: list[str] = []
    if ctx.path(".beads/config.local.yaml").exists():
        problems.append(".beads/config.local.yaml exists")
    env = _settings_env(ctx) or {}
    extra = sorted(k for k in env if k.startswith(("BD_", "BEADS_")) and k != _METRICS_ENV)
    if extra:
        problems.append(f".claude/settings.json env sets {', '.join(extra)}")
    if problems:
        return failing("; ".join(problems), "move the setting into .beads/config.yaml, or delete it")
    return passing("no local file or session env overrides bd")


LINTED_STATUSES = ("open", "blocked")


_NETWORK = re.compile(
    r"Could not resolve host|Temporary failure in name resolution|Network is unreachable|Connection (?:timed out|refused)"
    r"|Operation timed out|Failed to connect|No route to host"
)


def _git_url(remote: dict[str, object]) -> str | None:
    url = str(remote.get("url", ""))
    return url.removeprefix("git+") if url.startswith("git+") else None


def _unprobed_note(remotes: list[object]) -> str:
    unprobed = [str(r.get("name", "?")) for r in remotes if isinstance(r, dict) and _git_url(r) is None]
    return f" (not a git url, reachability not probed: {', '.join(unprobed)})" if unprobed else ""


def _probe_remotes(ctx: Context, remotes: list[dict[str, object]]) -> Finding | None:
    env = {
        **ctx.env,
        "GIT_TERMINAL_PROMPT": "0",
        "GIT_SSH_COMMAND": ctx.env.get("GIT_SSH_COMMAND", "ssh -o BatchMode=yes -o ConnectTimeout=15"),
    }
    for remote in remotes:
        if (url := _git_url(remote)) is None:
            continue
        done = ctx.run_fresh("git", "ls-remote", url, "refs/dolt/data", timeout=45, env=env)
        if done is not None and done.returncode == 0:
            continue
        cause = "no answer in 45 s" if done is None else _last_error(done.stderr)
        name = remote.get("name", "?")
        if done is None or _NETWORK.search(done.stderr):
            return not_checked(f"Dolt remote {name} ({url}) could not be reached: {cause}", "re-run the audit with a network")
        return failing(
            f"Dolt remote {name} ({url}) refuses this machine or does not exist: {cause}; the pre-push `bd sync` fails every push",
            "give this machine access to that repository (an ssh key or a credential helper), or point the remote at one it can "
            "reach: `bd dolt remote remove <name>` then `bd sync --yes` adopts git origin",
        )
    return None


def _last_error(stderr: str) -> str:
    lines = [ln.strip() for ln in stderr.splitlines() if ln.strip() and ln.strip() != "fatal: Could not read from remote repository."]
    return lines[0] if lines else "git ls-remote failed"


@check(
    "backlog.sync-remote",
    "bd's database has a Dolt remote this machine can reach, so `dolt.auto-push` and the pre-push `bd sync` have somewhere to push",
    applies=uses_beads,
    applies_when=USES_BEADS,
    audit_only=True,
    version=2,
)
def sync_remote(ctx: Context) -> Finding:
    done = ctx.run("bd", "dolt", "remote", "list", "--json", timeout=60)
    if done is None:
        return not_checked("`bd` did not answer", _NO_BD)
    try:
        remotes = json.loads(done.stdout) if done.returncode == 0 else None
    except json.JSONDecodeError:
        remotes = None
    if isinstance(remotes, list) and remotes:
        return _probe_remotes(ctx, [r for r in remotes if isinstance(r, dict)]) or passing(
            f"Dolt remote: {', '.join(str(r.get('name', r)) if isinstance(r, dict) else str(r) for r in remotes)}" + _unprobed_note(remotes)
        )
    return failing(
        "bd's database has no Dolt remote: auto-push writes nowhere and the pre-push `bd sync` refuses every git push",
        "`bd sync --yes` adopts git origin as the Dolt remote and pushes (it may commit a `sync.remote` line into "
        ".beads/config.yaml under your git identity: drop that commit, the row `backlog.no-duplicate-remote` refuses it); "
        "if origin already holds refs/dolt/data from an older database, archive it first "
        "(`git push origin refs/dolt/data:refs/archive/<name>`) or `bd bootstrap` to pull it",
    )


@check(
    "backlog.lint",
    "every bead still to be started (open or blocked) carries the sections bd requires (`bd lint` exits 0)",
    applies=uses_beads,
    applies_when=USES_BEADS,
    audit_only=True,
    version=2,
)
def lint(ctx: Context) -> Finding:
    probe = ctx.run("bd", "list", "--limit", "1", "--json", timeout=60)
    if probe is None:
        return not_checked("`bd` did not answer", _NO_BD)
    if probe.returncode != 0:
        cause = next((ln.strip() for ln in (probe.stderr + probe.stdout).splitlines() if ln.strip().startswith("Error")), "bd list failed")
        fix = (
            "in a fresh clone, in order: `mise trust --yes && mise install --locked` (until trusted every mise shim refuses, bd "
            "included), then `bd bootstrap` (pulls the database from refs/dolt/data); then re-run"
        )
        if "not initialized" in cause:
            fix = "the local database exists but is broken: mv .beads/embeddeddolt .beads/embeddeddolt.broken, then bd bootstrap"
        return failing(f"bd's database does not answer in this clone: {cause}", fix)
    failed: list[str] = []
    for status in LINTED_STATUSES:
        done = ctx.run("bd", "--readonly", "lint", "--status", status, timeout=120)
        if done is None:
            return not_checked("`bd lint` did not answer", _NO_BD)
        if done.returncode != 0:
            failed.append(done.stdout or done.stderr)
    if failed:
        return failing(_lint_evidence("\n".join(failed)), "add the missing sections (acceptance criteria, description) to each bead named")
    return passing(f"`bd lint` passes for {', '.join(LINTED_STATUSES)} beads")


def _lint_evidence(output: str) -> str:
    blocks = {m.group(1): m.group(0) for m in _LINT_BLOCK.finditer(output)}
    beads = list(blocks)
    sections = Counter(name for block in blocks.values() for name in _LINT_MISSING.findall(block))
    if not beads:
        lines = [line.strip() for line in output.splitlines() if line.strip()]
        return f"`bd lint`: {' / '.join(lines[:3]) or 'failed'}"
    counts = ", ".join(f"{name} x{n}" for name, n in sorted(sections.items())) or "see `bd lint`"
    return f"{len(beads)} beads miss sections: {counts}; first: {', '.join(beads[:_LINT_NAMED])}"


def _has_tracker(profile: Profile) -> bool:
    return profile.tracker is not None


_HAS_TRACKER = "The repo names an issue tracker"


@check(
    "backlog.no-tracker-file",
    "no second backlog: no TODO.md or docs/backlog.md beside beads",
    applies=_has_tracker,
    applies_when=_HAS_TRACKER,
)
def no_tracker_file(ctx: Context) -> Finding:
    found = [f for f in ("TODO.md", "TODO", "docs/backlog.md", "BACKLOG.md", "docs/todo.md") if ctx.path(f).exists()]
    if found:
        return failing(f"second backlog: {', '.join(found)}", "move each item into beads (`bd create`), then delete the file")
    return passing("beads is the only backlog")


_FIXERS = ("end-of-file-fixer",)
_HOOK_ID = re.compile(r"^(\s*)-\s*id:\s*([\w-]+)", re.MULTILINE)


def _spares_beads(block: str) -> bool:
    return any(".beads" in line for line in block.splitlines() if line.strip().startswith("exclude:"))


@check(
    "backlog.hooks-spare-beads", "an end-of-file-fixer hook excludes .beads/, which bd writes", applies=uses_beads, applies_when=USES_BEADS
)
def hooks_spare_beads(ctx: Context) -> Finding:
    text = hook_config.read(ctx) or ""
    top = "\n".join(line for line in text.splitlines() if line.startswith("exclude:"))
    starts = list(_HOOK_ID.finditer(text))
    ends: list[int] = [found.start() for found in starts[1:]] + [len(text)] if starts else []
    bare = [
        found.group(2)
        for found, end in zip(starts, ends, strict=True)
        if found.group(2) in _FIXERS and not _spares_beads(text[found.end() : end])
    ]
    if bare and not _spares_beads(top):
        return failing(
            f"{', '.join(bare)} run over .beads/, which bd rewrites (a fresh clone's `bd bootstrap` fails them)",
            "add `exclude: ^\\.beads/` to each of those hooks in the hook config",
        )
    return passing("no end-of-file-fixer reaches .beads/")
