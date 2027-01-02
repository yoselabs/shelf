"""blueprint: the shelf's standard for a software repo, as one installed tool.

  blueprint         (no verb) the state, what was detected, the plan, what did not run; writes no tracked file; may sync .venv
                    (it judges with the repo's pinned blueprint via `uv run --frozen`; the State line says when it could not)
  blueprint apply   write the plan: `--approve DIGEST` (the digest `blueprint` printed); stops if the plan changed since
  blueprint classify  which files apply wrote and which lines are generated, edited by hand or set, from the receipt
  blueprint relay   the block a run ends with, to paste into a shelf session
  blueprint parts   the planned jobs for every part, including missing and unknown jobs
  blueprint gate    the steps of `just check` (guard, mise_trust, preset, render, test): the justfile and the git hooks
                    call them; you rarely type one

Installed as a dev dependency: `uv run blueprint --repo .`.

Exit codes of bare `blueprint`: 0 every checkpoint passes or does not apply · 1 something fails or is not set up ·
2 nothing fails but something could not be checked (never a pass).
"""

from __future__ import annotations

import os
import shlex
import sys
from datetime import date
from pathlib import Path
from typing import TYPE_CHECKING

from any_tasks import sync
from gate_runner.git_env import clear_git_location

from blueprint import (
    approvals,
    checkpoints,
    comment_ban,
    config,
    coverage_lint,
    docker_scaffold,
    escape_ledger,
    exception_cli,
    findings,
    findings_baseline,
    floor_adoption,
    friction_bead,
    gate_fix,
    gate_hook,
    gate_lower,
    gate_member,
    gate_py,
    gate_shell,
    gate_test,
    gate_types,
    guard,
    hook_proposal,
    image_cli,
    image_updates,
    import_cycles,
    mise_trust,
    owner_yes,
    part_checks,
    preset,
    ratchet,
    receipt_report,
    relay,
    render,
    report,
    status,
)
from blueprint.cli_args import build_parser
from blueprint.concerns.gate import gate_audit_leftovers, gate_inputs, gate_ratchets
from blueprint.concerns.layout import structure
from blueprint.model import REGISTRY, walk_cache
from blueprint.projects import locate
from blueprint.runner import run, scoped
from blueprint.stacks.node import coverage_floor_lock, gate_js, node_gate, node_lint, node_openapi

if TYPE_CHECKING:
    import argparse
    from collections.abc import Callable

TEMPLATES_EXIT = 3


def main(argv: list[str] | None = None) -> int:
    for stream in (sys.stdout, sys.stderr):
        if hasattr(stream, "reconfigure"):
            stream.reconfigure(encoding="utf-8", errors="replace")  # lossy-ok: display
    words = sys.argv[1:] if argv is None else argv
    if words and words[0] == "task-sync":
        return sync.main(words[1:])
    rest: list[str] = []
    if "--" in words:
        cut = words.index("--")
        words, rest = words[:cut], words[cut + 1 :]
    parser = build_parser(__doc__)
    args = parser.parse_args(words)
    valid_concerns = sorted({c.concern for c in REGISTRY})
    if args.bare_concern is not None and args.bare_concern not in valid_concerns:
        parser.error(f"argument --concern: invalid choice: {args.bare_concern!r} (choose from {', '.join(valid_concerns)})")
    if rest and args.command in {"exception", "image-update", "docker", "image"}:
        parser.error(f"unrecognized arguments: {' '.join(rest)}")
    if rest:
        args.rest = rest
    try:
        return _dispatch(args)
    except config.ConflictError as exc:
        sys.stderr.write(f"blueprint: {exc}\n")
        return 2


def _dispatch(args: argparse.Namespace) -> int:
    if args.command == "image":
        return image_cli.command(args, os.environ)
    if args.command is None:
        return _run_named_verb(_bare, args)
    if args.command == "gate":
        if args.step != "hook" and (args.step != "guard" or args.committed):
            clear_git_location(os.environ)
        return _GATE_STEPS[args.step](args)
    if args.command in _VERBS:
        return _run_named_verb(_VERBS[args.command], args) if args.command == "apply" else _VERBS[args.command](args)
    raise AssertionError(args.command)


def _run_named_verb(run_verb: Callable[[argparse.Namespace], int], args: argparse.Namespace) -> int:
    try:
        return run_verb(args)
    except ModuleNotFoundError as exc:
        sys.stderr.write(f"blueprint: {exc}\n")
        return TEMPLATES_EXIT


def _bare(args: argparse.Namespace) -> int:
    if args.bare_list is not None:
        rows = checkpoints.listing(args.bare_list)
        sys.stdout.write((checkpoints.as_json(rows) if args.bare_json else checkpoints.as_table(rows)) + "\n")
        return 0
    root, _ = locate(args.bare_repo.expanduser(), os.environ)
    return status.command(
        root, os.environ, audit=args.bare_audit, as_json_=args.bare_json, concern=args.bare_concern, write=args.bare_write
    )


def _apply_verb(args: argparse.Namespace) -> int:
    root, _ = locate(args.repo.expanduser(), os.environ)
    if args.approve_hook is not None:
        return hook_proposal.approve(root, args.approve_hook)
    return status.apply(root, os.environ, args.approve)


def _classify(args: argparse.Namespace) -> int:
    root, _ = locate(args.repo.expanduser(), os.environ)
    return receipt_report.command(root, os.environ, as_json=args.as_json)


def _parts_report(args: argparse.Namespace) -> int:
    sys.stdout.write("".join(f"{line}\n" for line in part_checks.lines(args.repo.expanduser().resolve())))
    return 0


def _relay(args: argparse.Namespace) -> int:
    root, project = locate(args.repo.expanduser(), os.environ)
    if line := mise_trust.diagnosis(root, os.environ):
        sys.stderr.write(f"relay: {line}\n")
        return mise_trust.EXIT
    if args.row:
        return _friction_bead(root, project, args.row)
    text = relay.block(root, scoped(run(root), project), date.today(), args.bead, args.friction)  # noqa: DTZ011
    if text is None:
        sys.stdout.write(f"no {relay.SURVEY}: fill the survey (survey.toml) before the relay\n")
        return 1
    sys.stdout.write(text + "\n")
    return 0


def _friction_bead(root: Path, project: str, row_id: str) -> int:
    text = friction_bead.bead_text(root, scoped(run(root), project), row_id, date.today())  # noqa: DTZ011
    if text is None:
        sys.stdout.write(f"no row {row_id}: `blueprint --list` names the rows\n")
        return 1
    sys.stdout.write(text + "\n")
    return 0


def _guard(args: argparse.Namespace) -> int:
    code = guard.check(committed=args.committed, env=os.environ)
    return code if args.committed else max(code, owner_yes.judge_commit(Path.cwd()))


def _tool_run(args: argparse.Namespace) -> int:
    if args.tool == "deptry":
        return gate_py.deptry(Path.cwd(), getattr(args, "rest", []))
    done = findings.run_tool(Path.cwd(), [args.tool, *getattr(args, "rest", [])])
    sys.stdout.write(done.stdout)
    sys.stderr.write(done.stderr)
    warned = findings.refuse_warnings(args.tool, findings.warnings_in(done))
    return done.returncode or warned


def _hook(args: argparse.Namespace) -> int:
    return gate_hook.run(args.repo.expanduser().resolve(), os.environ)


def _ratchet(args: argparse.Namespace) -> int:
    repo = args.repo.expanduser().resolve()
    if why := node_gate.coverage_problem(repo):
        sys.stderr.write(why + "\n")
        return 1
    if args.lock and coverage_floor_lock.lock(repo):
        return 1
    context = coverage_lint.context(repo, os.environ)
    own = gate_inputs.input_ratchet(context) | structure.ratchets(context) | node_gate.coverage_ratchets(repo)
    code, lines = ratchet.command(
        repo,
        config.state(repo)[0].ratchets,
        dict(os.environ),
        lock_it=args.lock,
        own=ratchet.Owned(own, gate_ratchets.base_measures(repo, os.environ)),
    )
    sys.stdout.write("".join(f"{line}\n" for line in lines))
    return code


def _escapes(args: argparse.Namespace) -> int:
    repo = args.repo.expanduser().resolve()
    code, lines = escape_ledger.command(repo, approvals.local_today(), lock_it=args.lock)
    sys.stdout.write("".join(f"{line}\n" for line in lines))
    return code


def _lower_counts(args: argparse.Namespace) -> int:
    try:
        lines = gate_lower.run(args.repo.expanduser().resolve(), os.environ)
    except ValueError as exc:
        sys.stderr.write(f"lower: {exc}\n")
        return 2
    sys.stdout.write("".join(f"{line}\n" for line in lines))
    return 0


def _clean_reports(args: argparse.Namespace) -> int:
    return gate_audit_leftovers.clean(args.repo.expanduser().resolve())


def _preset(args: argparse.Namespace) -> int:
    return preset.check(args.repo.expanduser().resolve(), args.reference)


def _adopt(args: argparse.Namespace) -> int:
    return floor_adoption.command(args.repo.expanduser().resolve(), approvals.local_today(), os.environ)


def _baseline(args: argparse.Namespace) -> int:
    return findings_baseline.baseline(args.repo.expanduser().resolve(), lock_it=args.lock)


def _comment_ban(args: argparse.Namespace) -> int:
    return comment_ban.command(args.repo.expanduser().resolve(), fix_them=args.fix)


def _render(args: argparse.Namespace) -> int:
    repo = args.repo.expanduser().resolve()
    if line := mise_trust.diagnosis(repo, os.environ):
        sys.stderr.write(f"render: {line}\n")
        return mise_trust.EXIT
    if args.check:
        return render.check(repo)
    try:
        written = render.write(repo)
    except ModuleNotFoundError as exc:
        sys.stderr.write(f"render: {exc}\n")
        return 2
    for changed in written:
        sys.stdout.write(f"wrote {changed}\n")
    return 0


def _blueprint(args: argparse.Namespace) -> int:
    repo = args.repo.expanduser().resolve()
    with walk_cache():
        if line := mise_trust.diagnosis(repo, os.environ):
            sys.stderr.write(f"blueprint: {line}\n")
            return mise_trust.EXIT
        codes = [guard.check(committed=True, env=os.environ), preset.check(repo), render.check(repo), node_openapi.removals(repo)]
        result = run(repo)
    sys.stdout.write(report.gate(result) + "\n")
    return max(*codes, result.exit_code)


def _test(args: argparse.Namespace, *, whole: bool) -> int:
    return gate_test.run(
        args.repo.expanduser().resolve(),
        receipts=args.receipts,
        lease_root=args.lease_root,
        pytest_args=_pytest_args(args),
        env=dict(os.environ),
        whole=whole,
    )


@walk_cache()
def _lint(args: argparse.Namespace) -> int:
    repo = args.repo.expanduser().resolve()
    if (member := gate_member.selected(repo, os.environ)) is not None:
        return gate_member.lint(repo, member, changed=args.changed)
    return gate_py.lint_changed(repo) if args.changed else gate_py.lint(repo)


def _spell(args: argparse.Namespace) -> int:
    repo = args.repo.expanduser().resolve()
    return gate_py.spell_changed(repo) if args.changed else gate_py.spell(repo)


def _typecheck(args: argparse.Namespace) -> int:
    repo = args.repo.expanduser().resolve()
    if args.scope != "all" and (member := gate_member.selected(repo, os.environ)) is not None:
        return gate_member.typecheck(repo, member)
    return gate_types.typecheck(repo, whole=args.scope == "all")


def _cycles(args: argparse.Namespace) -> int:
    return import_cycles.check(args.repo.expanduser().resolve())


def _shellcheck(args: argparse.Namespace) -> int:
    return gate_shell.shellcheck(args.repo.expanduser().resolve(), os.environ, whole=args.scope == "all")


def _js_lint(args: argparse.Namespace) -> int:
    return gate_js.js_lint(args.repo.expanduser().resolve(), whole=args.scope == "all")


def _node_step(args: argparse.Namespace) -> int:
    return node_lint.run(args.step, args.repo.expanduser(), args.folder.expanduser())


def _format(args: argparse.Namespace) -> int:
    repo = args.repo.expanduser().resolve()
    if (member := gate_member.selected(repo, os.environ)) is not None:
        return gate_member.format_(repo, member)
    return gate_py.format_(repo)


def _fix(args: argparse.Namespace) -> int:
    return gate_fix.fix(args.repo.expanduser().resolve())


def _test_changed(args: argparse.Namespace) -> int:
    return _test(args, whole=False)


def _test_all(args: argparse.Namespace) -> int:
    return _test(args, whole=True)


def _pytest_args(args: argparse.Namespace) -> str | None:
    words = [*shlex.split(args.pytest_args or ""), *args.rest]
    return shlex.join(words) if words else args.pytest_args


_GATE_STEPS = {
    "run-tool": _tool_run,
    "blueprint": _blueprint,
    "guard": _guard,
    "escapes": _escapes,
    "lower": _lower_counts,
    "hook": _hook,
    "clean-reports": _clean_reports,
    "preset": _preset,
    "adopt": _adopt,
    "baseline": _baseline,
    "comments": _comment_ban,
    "ratchet": _ratchet,
    "render": _render,
    "test": _test_changed,
    "lint": _lint,
    "spell": _spell,
    "typecheck": _typecheck,
    "shellcheck": _shellcheck,
    "js-lint": _js_lint,
    "folder-lint": _node_step,
    "folder-types": _node_step,
    "folder-openapi": _node_step,
    "folder-arch": _node_step,
    "folder-deps": _node_step,
    "cycles": _cycles,
    "format": _format,
    "fix": _fix,
    "test-all": _test_all,
}


_VERBS = {
    "apply": _apply_verb,
    "classify": _classify,
    "relay": _relay,
    "parts": _parts_report,
    "exception": exception_cli.command,
    "image-update": image_updates.command,
    "docker": docker_scaffold.command,
}


if __name__ == "__main__":
    sys.exit(main())
