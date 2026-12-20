"""blueprint: the shelf's standard for a software repo, as one installed tool.

  blueprint         (no verb) the state, what was detected, the plan, what did not run; writes no tracked file; may sync .venv
                    (it judges with the repo's pinned blueprint via `uv run --frozen`; the State line says when it could not)
  blueprint apply   write the plan: `--approve DIGEST` (the digest `blueprint` printed); stops if the plan changed since
  blueprint classify  which files apply wrote and which lines are generated, edited by hand or set, from the receipt
  blueprint relay   the block a run ends with, to paste into a shelf session
  blueprint gate    the steps of `just check` (guard, mise_trust, preset, render, test): the justfile and the git hooks
                    call them; you rarely type one

Installed as a dev dependency (`uv run blueprint --repo .`), or from a shelf clone with no install:

    PYTHONPATH=<shelf>/packages/blueprint/src python3 -m blueprint --repo .

Exit codes of bare `blueprint`: 0 every checkpoint passes or does not apply · 1 something fails or is not set up ·
2 nothing fails but something could not be checked (never a pass).
"""

from __future__ import annotations

import argparse
import os
import shlex
import sys
from datetime import date
from pathlib import Path
from typing import TYPE_CHECKING

from blueprint import (
    checkpoints,
    config,
    friction_bead,
    gate_fix,
    gate_hook,
    gate_py,
    gate_test,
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
from blueprint.concerns.gate import gate_audit_leftovers
from blueprint.model import walk_cache
from blueprint.projects import locate
from blueprint.runner import run, scoped

if TYPE_CHECKING:
    from collections.abc import Callable

TEMPLATES_EXIT = 3  # the environment cannot read the agent-doc templates (any-knowledge missing): nothing was planned or written

_GATE_HELP = """\
The steps of `just check`. The justfile and the git hooks run them; each one is also a recipe (`just guard`, `just preset`, ...).

  blueprint  guard, preset, the render check and every checkpoint, in one process (`just blueprint`): the gate's one step for them
  hook       the commit hook, one process: secret scan, guard, preset drift, ruff check and format over the staged files
  guard      refuse a local shelf path in [tool.uv.sources] (`just guard`)
  preset     compare the repo's ruff and pyrefly config with the shelf's preset, or with the differences it declares (`just preset`)
  ratchet    judge the declared [[ratchet]]s (numbers that only shrink); --lock lowers the recorded ones
  render     write the justfile parts blueprint owns (.config/blueprint/*.just); with --check, fail on any difference (`just render`)
  test       run the tests the change reaches, through gate-runner (`just test`)
  lint (ruff and codespell), format, fix, spell, test-all   the python stack's steps; a repo's paths and extra steps are data
                                                       in `[tool.blueprint.gate]`
"""


def _friction(value: str) -> str:
    kind, sep, _ = value.partition("=")
    if not sep or kind not in relay.FRICTION_KINDS:
        message = f"expected KIND=TEXT with KIND one of {', '.join(relay.FRICTION_KINDS)}"
        raise argparse.ArgumentTypeError(message)
    return value


def _verb_parsers(sub: argparse._SubParsersAction[argparse.ArgumentParser]) -> None:
    """The `apply` and `relay` verbs."""
    app = sub.add_parser("apply", help="write the plan `blueprint` printed: --approve DIGEST (it stops if the plan changed since)")
    app.add_argument("--approve", metavar="DIGEST", required=True, help="the digest `blueprint` printed")
    app.add_argument("--repo", default=".", type=Path, help="the repository (default: cwd)")
    cls = sub.add_parser(
        "classify", help="list the files apply wrote (the receipt) as current, stale, edited or deleted, and the lines by owner"
    )
    cls.add_argument("--repo", default=".", type=Path, help="the repository (default: cwd)")
    cls.add_argument("--json", action="store_true", dest="as_json", help="print JSON")
    rly = sub.add_parser("relay", help="print the block a run ends with, for a shelf session (needs the run's filled-in answers)")
    rly.add_argument("--repo", default=".", type=Path, help="the repository (default: cwd)")
    rly.add_argument("--bead", action="append", default=[], metavar="ID=TITLE", help="a bead filed in the shelf (repeat)")
    rly.add_argument("--row", metavar="ID", help="print a failed row as ready-to-file shelf bead text (needs no survey)")
    rly.add_argument(
        "--friction",
        action="append",
        default=[],
        type=_friction,
        metavar="KIND=TEXT",
        help=f"friction no checkpoint covers; KIND is one of {', '.join(relay.FRICTION_KINDS)} (repeat)",
    )


def _bare_args(parser: argparse.ArgumentParser) -> None:
    """The flags of bare `blueprint` (state, detected, plan), which names no verb."""
    parser.add_argument("--repo", default=".", type=Path, dest="bare_repo", help="bare `blueprint`: the repository (default: cwd)")
    parser.add_argument(
        "--audit",
        action="store_true",
        dest="bare_audit",
        help="bare `blueprint`: also run the slow rows and the ones needing this machine's state",
    )
    parser.add_argument("--json", action="store_true", dest="bare_json", help="bare `blueprint`: print JSON")
    parser.add_argument("--concern", dest="bare_concern", help="bare `blueprint`: only this concern's rows")
    parser.add_argument(
        "--list",
        nargs="?",
        const="",
        dest="bare_list",
        metavar="PREFIX",
        help="bare `blueprint`: list the rows (those starting with PREFIX)",
    )
    parser.add_argument(
        "--write", action="store_true", dest="bare_write", help="bare `blueprint`: write the reports (git-ignored) and the audit record"
    )


def _parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(prog="blueprint", description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    _bare_args(parser)
    sub = parser.add_subparsers(dest="command", required=False, metavar="{apply,classify,relay,gate}")
    _verb_parsers(sub)
    gate = sub.add_parser(
        "gate",
        help="the steps of `just check` (guard, preset, render, test): for the justfile and hooks",
        description=_GATE_HELP,
        formatter_class=argparse.RawDescriptionHelpFormatter,
    )
    steps = gate.add_subparsers(dest="step", required=True, metavar="STEP")
    grd = steps.add_parser("guard", help="refuse a local shelf source in [tool.uv.sources] (the commit hook and `just guard`)")
    grd.add_argument("--committed", action="store_true", help="check HEAD (the gate's question); the default checks the index (the hook's)")
    hk = steps.add_parser("hook", help="the commit hook: one process over the staged files")
    hk.add_argument("--repo", default=".", type=Path, help="the repository (default: cwd)")
    cr = steps.add_parser("clean-reports", help="git rm the tracked audit leftovers in docs/blueprint (checkpoints.txt, narrative reports)")
    cr.add_argument("--repo", default=".", type=Path, help="the repository (default: cwd)")
    pre = steps.add_parser("preset", help="compare the repo's linter config with the shelf's preset (`just preset`)")
    pre.add_argument("--repo", default=".", type=Path, help="the repository to check (default: cwd)")
    pre.add_argument("--reference", type=Path, help="compare with this snapshot instead of the packaged one")
    rnd = steps.add_parser(
        "render", help="write the justfile parts the blueprint owns (.config/blueprint/*.just), or with --check fail on drift"
    )
    rnd.add_argument("--repo", default=".", type=Path, help="the repository (default: cwd)")
    rnd.add_argument("--check", action="store_true", help="change nothing; exit 1 when the committed parts differ from what is rendered")
    bpt = steps.add_parser("blueprint", help="guard, preset, the render check and the checkpoints in one process (`just blueprint`)")
    bpt.add_argument("--repo", default=".", type=Path, help="the repository (default: cwd)")
    tst = steps.add_parser("test", help="run the tests the change reaches, through gate-runner (`just test`)")
    tst.add_argument("--repo", default=".", type=Path, help="the repository (default: cwd)")
    tst.add_argument("--receipts", type=Path, help="gate-runner's receipts file (default: gate-receipts.json in the git directory)")
    tst.add_argument("--lease-root", type=Path, help="the test-slot lease folder (default: gate-runner's)")
    tst.add_argument(
        "--pytest-args",
        default=None,
        help=f"extra arguments for every pytest stage, as one string (default `{gate_test.DEFAULT_PYTEST_ARGS}`; none with coverage)",
    )
    for name, text in (("lint", "ruff check and format --check"), ("spell", "codespell")):
        sp = steps.add_parser(name, help=f"{text} over `[tool.blueprint.gate]` paths (`just {name}`)")
        sp.add_argument("--repo", default=".", type=Path, help="the repository (default: cwd)")
        sp.add_argument("--changed", action="store_true", help="only the files changed against the base (the per-commit gate)")
    rat = steps.add_parser("ratchet", help="judge the declared [[ratchet]]s; with --lock, lower their recorded numbers")
    rat.add_argument("--repo", default=".", type=Path, help="the repository (default: cwd)")
    rat.add_argument("--lock", action="store_true", help="write the baseline of an unrecorded ratchet and lower any the measure fell below")
    fmt = steps.add_parser("format", help="ruff format over `[tool.blueprint.gate]` lint-paths (`just format`)")
    fmt.add_argument("--repo", default=".", type=Path, help="the repository (default: cwd)")
    fx = steps.add_parser("fix", help="ruff safe fixes and format over the changed files only, naming each touched file (`just fix`)")
    fx.add_argument("--repo", default=".", type=Path, help="the repository (default: cwd)")
    ta = steps.add_parser("test-all", help="`test` over every suite and mark, receipts ignored, floor if declared (`just test-all`)")
    ta.add_argument("--repo", default=".", type=Path, help="the repository (default: cwd)")
    ta.add_argument("--receipts", type=Path, help=argparse.SUPPRESS)
    ta.add_argument("--lease-root", type=Path, help="the test-slot lease folder (default: gate-runner's)")
    ta.add_argument("--pytest-args", default=None, help="extra arguments for every pytest stage, as one string")
    for sub_parser in (tst, ta):
        sub_parser.set_defaults(rest=[])
    return parser


def known_flags(argv: list[str]) -> tuple[str, set[str]]:
    """`(command path, flags that command accepts)` for the words of a `blueprint` call (`check --brief`, `gate test --repo .`)."""
    parser = _parser()
    path: list[str] = []
    for word in argv:
        subs = [a for a in parser._actions if isinstance(a, argparse._SubParsersAction)]  # noqa: SLF001 -- argparse lists no public subparsers
        if word.startswith("-") or not subs or word not in subs[0].choices:
            break
        parser = subs[0].choices[word]
        path.append(word)
    return " ".join(path), {flag for action in parser._actions for flag in action.option_strings}  # noqa: SLF001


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
    args = _parser().parse_args(words)
    if rest:
        args.rest = rest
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
    code, lines = ratchet.command(repo, config.state(repo)[0].ratchets, dict(os.environ), date.today(), lock_it=args.lock)  # noqa: DTZ011 -- a calendar date in the owner's zone
    sys.stdout.write("".join(f"{line}\n" for line in lines))
    return code


def _clean_reports(args: argparse.Namespace) -> int:
    return gate_audit_leftovers.clean(args.repo.expanduser().resolve())


def _preset(args: argparse.Namespace) -> int:
    return preset.check(args.repo.expanduser().resolve(), args.reference)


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
    "hook": _hook,
    "clean-reports": _clean_reports,
    "preset": _preset,
    "ratchet": _ratchet,
    "render": _render,
    "test": _test_changed,
    "lint": _lint,
    "spell": _spell,
    "format": _format,
    "fix": _fix,
    "test-all": _test_all,
}


# The verbs with one handler each; `check` and `init` stay in `main`.
_VERBS = {"apply": _apply_verb, "classify": _classify, "relay": _relay}


if __name__ == "__main__":
    sys.exit(main())
