from __future__ import annotations

from typing import TYPE_CHECKING

from blueprint import beads_sync as sync_launcher
from blueprint import hook_config
from blueprint.concerns.git_hooks.hooks import hooks_in
from blueprint.fix import Fix
from blueprint.model import USES_BEADS, check, failing, not_applicable, passing, uses_beads

if TYPE_CHECKING:
    from blueprint.model import Context, Finding

_NONE = "no hook config: nothing to judge (gate.hooks-recipe asks for one)"
_SYNC_FIX = "run `blueprint apply`: install the detached task-sync launcher and its Git, SessionStart and Stop hooks"


def _sync_upgrade(ctx: Context) -> Fix:
    text = hook_config.read(ctx)
    if text is None:
        return Fix(creates=sync_launcher.session_files(ctx))
    where = hook_config.locate(ctx.repo)
    shipped = {h.id: h for h in hooks_in(hook_config.recipe_text(ctx.repo)) if h.id.startswith("bd-sync-")}
    updated = text
    for hook in reversed(hooks_in(text)):
        if hook.id in shipped:
            _, separator, remainder = hook.text.partition("\n- repo:")
            updated = updated.replace(hook.text, shipped[hook.id].text + separator + remainder, 1)
    present = {h.id for h in hooks_in(text)}
    for name, stages in (("bd-sync-push", "pre-push"), ("bd-sync-pull", "post-merge, post-checkout")):
        if name not in present:
            if updated.strip() == "repos: []":
                updated = "repos:\n"
            updated += (
                f"\n- repo: local\n  hooks:\n  - id: {name}\n    name: task sync\n    entry: {sync_launcher.command(ctx.repo)}\n"
                f"    language: system\n    always_run: true\n    pass_filenames: false\n    stages: [{stages}]\n"
            )
    return Fix(
        creates={where: updated, **sync_launcher.session_files(ctx)},
    )


@check(
    "hooks.beads-sync",
    "a beads repo schedules bounded detached task sync at Git and agent session boundaries",
    applies=uses_beads,
    applies_when=USES_BEADS,
    fix=_sync_upgrade,
    version=2,
)
def beads_sync(ctx: Context) -> Finding:
    config = hook_config.read(ctx)
    if config is None:
        return not_applicable(_NONE)
    synced = {stage for h in hooks_in(config) if h.entry.strip() == sync_launcher.command(ctx.repo) for stage in h.stages}
    missing = [stage for stage in ("pre-push", "post-merge", "post-checkout") if stage not in synced]
    problems = [f"no detached sync hook at: {', '.join(missing)}"] if missing else []
    if "BD_DOLT_PUSH_OPTIONAL" in config:
        problems.append("obsolete foreground-sync instructions")
    for path, expected in sync_launcher.session_files(ctx).items():
        if ctx.read(path) != expected:
            problems.append(f"{path} needs SessionStart and Stop task-sync hooks")
    if problems:
        return failing("; ".join(problems), _SYNC_FIX)
    return passing("detached task sync runs at pre-push, post-merge, post-checkout, SessionStart and Stop")
