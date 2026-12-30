from __future__ import annotations

from blueprint import image_delivery
from blueprint.model import Context, Finding, FixedBy, failing, passing

_SUFFIXES = {".yml", ".yaml"}


def actions_files(ctx: Context) -> list[str]:
    found: list[str] = []
    for folder, pick in ((".github/workflows", "*"), (".github/actions", "**/action.*")):
        root = ctx.path(folder)
        if root.is_dir():
            found += [p.relative_to(ctx.repo).as_posix() for p in sorted(root.glob(pick)) if p.is_file() and p.suffix in _SUFFIXES]
    return sorted(found)


def no_ci(ctx: Context) -> Finding:
    found = actions_files(ctx)
    files = [f for f in found if not image_delivery.accepted(ctx.repo, f) and ctx.excused("gate.no-ci", f) is None]
    if not found:
        return passing("no .github/workflows or .github/actions configuration")
    if not files:
        return passing(
            f'{len(found)} GitHub Actions file(s), managed image delivery or excused by an [[override]] id = "gate.no-ci" with a reason'
        )
    return failing(
        f"GitHub Actions configuration: {', '.join(files)}",
        "delete these files: the gate runs locally (pre-push hook, `just check`), never in CI. A duty a workflow carried that is not "
        "CI (image publish, deploy, a scheduled eval) moves to a local command or waits for an owner decision; "
        "never keep the workflow to hold it. A repo that needs CI (a deploy, an image build) uses "
        "`blueprint exception add override gate.no-ci --scope <workflow-path> --reason <why> --expires <date>`; "
        'ask the owner in chat, then `blueprint exception yes <id> --said "<their words>"`',
        FixedBy.OWNER,
    )
