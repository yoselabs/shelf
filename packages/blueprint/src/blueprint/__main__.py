"""blueprint: the shelf's standard for a software repo, as one installed tool.

  blueprint         (no verb) the state, what was detected, the plan, what did not run; writes no tracked file; may sync .venv
                    (it judges with the repo's pinned blueprint via `uv run --frozen`; the State line says when it could not)
  blueprint apply   write the plan: `--approve DIGEST` (the digest `blueprint` printed); stops if the plan changed since
  blueprint classify  which files apply wrote and which lines are generated, edited by hand or set, from the receipt
  blueprint relay   the block a run ends with, to paste into a shelf session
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
from typing import TYPE_CHECKING

from blueprint import (
    approvals,
    checkpoints,
    comment_ban,
    config,
    coverage_lint,
    escape_ledger,
    findings,
    friction_bead,
    gate_fix,
    gate_hook,
    gate_js,
    gate_py,
    gate_shell,
    gate_test,
    gate_types,
    guard,
    mise_trust,
    preset,
    ratchet,
    receipt_report,
    relay,
    render,
    report,
    status,
)
from blueprint.cli_args import build_parser
from blueprint.concerns.gate import gate_audit_leftovers
from blueprint.concerns.layout import structure
from blueprint.model import walk_cache
from blueprint.projects import locate
from blueprint.runner import run, scoped

if TYPE_CHECKING:
    import argparse
    from collections.abc import Callable
    from pathlib import Path

TEMPLATES_EXIT = 3  # the environment cannot read the agent-doc templates (any-knowledge missing): nothing was planned or written


def main(argv: list[str] | None = None) -> int:
    """The command line."""
    for stream in (sys.stdout, sys.stderr):  # Windows redirects to cp1252: the report's glyphs would raise UnicodeEncodeError
        if hasattr(stream, "reconfigure"):
            stream.reconfigure(encoding="utf-8", errors="replace")  # lossy-ok: display: the report is only shown
    words = sys.argv[1:] if argv is None else argv
    rest: list[str] = []
    if "--" in words:  # everything after `--` is pytest's: `blueprint gate test -- -m slow`
        cut = words.index("--")
        words, rest = words[:cut], words[cut + 1 :]
    args = build_parser(__doc__).parse_args(words)
    if rest:
        args.rest = rest
    try:
        return _dispatch(args)
    except config.ConflictError as exc:
        sys.stderr.write(f"blueprint: {exc}\n")
        return 2


def _dispatch(args: argparse.Namespace) -> int:
    if args.command is None:
        return _run_named_verb(_bare, args)
    if args.command == "gate":
        return _GATE_STEPS[args.step](args)
    if args.command in _VERBS:
        return _run_named_verb(_VERBS[args.command], args) if args.command == "apply" else _VERBS[args.command](args)
    raise AssertionError(args.command)  # argparse admits only the verbs above


def _run_named_verb(run_verb: Callable[[argparse.Namespace], int], args: argparse.Namespace) -> int:
    """Run a verb that plans from the agent-doc templates; a missing template package is a named error with its fix, never a plan row."""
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
    return status.apply(root, os.environ, args.approve)


def _classify(args: argparse.Namespace) -> int:
    root, _ = locate(args.repo.expanduser(), os.environ)
    return receipt_report.command(root, os.environ, as_json=args.as_json)


def _relay(args: argparse.Namespace) -> int:
    root, project = locate(args.repo.expanduser(), os.environ)
    if line := mise_trust.diagnosis(root, os.environ):
        sys.stderr.write(f"relay: {line}\n")
        return mise_trust.EXIT
    if args.row:
        return _friction_bead(root, project, args.row)
    text = relay.block(root, scoped(run(root), project), date.today(), args.bead, args.friction)  # noqa: DTZ011 -- the owner's calendar
    if text is None:
        sys.stdout.write(f"no {relay.SURVEY}: fill the survey (survey.toml) before the relay\n")
        return 1
    sys.stdout.write(text + "\n")
    return 0


def _friction_bead(root: Path, project: str, row_id: str) -> int:
    text = friction_bead.bead_text(root, scoped(run(root), project), row_id, date.today())  # noqa: DTZ011 -- the owner's calendar
    if text is None:
        sys.stdout.write(f"no row {row_id}: `blueprint --list` names the rows\n")
        return 1
    sys.stdout.write(text + "\n")
    return 0


def _guard(args: argparse.Namespace) -> int:
    return guard.check(committed=args.committed)


def _hook(args: argparse.Namespace) -> int:
    return gate_hook.run(args.repo.expanduser().resolve())


def _ratchet(args: argparse.Namespace) -> int:
    repo = args.repo.expanduser().resolve()
    sizes = structure.measure(coverage_lint.context(repo, os.environ))
    own = {structure.ROW: sizes} if sizes else {}
    code, lines = ratchet.command(repo, config.state(repo)[0].ratchets, dict(os.environ), lock_it=args.lock, own=own)
    sys.stdout.write("".join(f"{line}\n" for line in lines))
    return code


def _escapes(args: argparse.Namespace) -> int:
    repo = args.repo.expanduser().resolve()
    code, lines = escape_ledger.command(repo, approvals.local_today(), lock_it=args.lock)
    sys.stdout.write("".join(f"{line}\n" for line in lines))
    return code


def _clean_reports(args: argparse.Namespace) -> int:
    return gate_audit_leftovers.clean(args.repo.expanduser().resolve())


def _preset(args: argparse.Namespace) -> int:
    return preset.check(args.repo.expanduser().resolve(), args.reference)


def _baseline(args: argparse.Namespace) -> int:
    return findings.baseline(args.repo.expanduser().resolve(), lock_it=args.lock)


def _comments(args: argparse.Namespace) -> int:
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
    with walk_cache():  # read-only: the diagnosis and the audit walk the same tree hundreds of times
        if line := mise_trust.diagnosis(repo, os.environ):
            sys.stderr.write(f"blueprint: {line}\n")
            return mise_trust.EXIT
        codes = [guard.check(committed=True), preset.check(repo), render.check(repo)]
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


def _lint(args: argparse.Namespace) -> int:
    repo = args.repo.expanduser().resolve()
    return gate_py.lint_changed(repo) if args.changed else gate_py.lint(repo)


def _spell(args: argparse.Namespace) -> int:
    repo = args.repo.expanduser().resolve()
    return gate_py.spell_changed(repo) if args.changed else gate_py.spell(repo)


def _typecheck(args: argparse.Namespace) -> int:
    return gate_types.typecheck(args.repo.expanduser().resolve(), whole=args.scope == "all")


def _shellcheck(args: argparse.Namespace) -> int:
    return gate_shell.shellcheck(args.repo.expanduser().resolve(), whole=args.scope == "all")


def _js_lint(args: argparse.Namespace) -> int:
    return gate_js.js_lint(args.repo.expanduser().resolve(), whole=args.scope == "all")


def _format(args: argparse.Namespace) -> int:
    return gate_py.format_(args.repo.expanduser().resolve())


def _fix(args: argparse.Namespace) -> int:
    return gate_fix.fix(args.repo.expanduser().resolve())


def _test_changed(args: argparse.Namespace) -> int:
    return _test(args, whole=False)


def _test_all(args: argparse.Namespace) -> int:
    return _test(args, whole=True)


def _pytest_args(args: argparse.Namespace) -> str | None:
    """`--pytest-args` plus what followed `--`, as one string; None when neither was given (the defaults apply)."""
    words = [*shlex.split(args.pytest_args or ""), *args.rest]
    return shlex.join(words) if words else args.pytest_args


_GATE_STEPS = {
    "blueprint": _blueprint,
    "guard": _guard,
    "escapes": _escapes,
    "hook": _hook,
    "clean-reports": _clean_reports,
    "preset": _preset,
    "baseline": _baseline,
    "comments": _comments,
    "ratchet": _ratchet,
    "render": _render,
    "test": _test_changed,
    "lint": _lint,
    "spell": _spell,
    "typecheck": _typecheck,
    "shellcheck": _shellcheck,
    "js-lint": _js_lint,
    "format": _format,
    "fix": _fix,
    "test-all": _test_all,
}


# The verbs with one handler each; `check` and `init` stay in `main`.
_VERBS = {"apply": _apply_verb, "classify": _classify, "relay": _relay}


if __name__ == "__main__":
    sys.exit(main())
