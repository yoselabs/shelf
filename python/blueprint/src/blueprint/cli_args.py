from __future__ import annotations

import argparse
from pathlib import Path

from blueprint import gate_test, relay

Arguments = argparse.Namespace


def _exception_parsers(sub: argparse._SubParsersAction[argparse.ArgumentParser]) -> None:
    group = sub.add_parser("exception", help="record an exception and the owner's chat approval", allow_abbrev=False)
    group.add_argument("--repo", type=Path, default=Path(), help="the repository (default: cwd)")
    verbs = group.add_subparsers(dest="exception_verb", required=True)
    listing = verbs.add_parser("list", help="list every exception, its id and approval state", allow_abbrev=False)
    listing.add_argument("--repo", type=Path, default=argparse.SUPPRESS, help="the repository (default: cwd)")
    adding = verbs.add_parser("add", help="record a pending exception and print the question for the owner", allow_abbrev=False)
    adding.add_argument("--repo", type=Path, default=argparse.SUPPRESS, help="the repository (default: cwd)")
    kinds = adding.add_subparsers(dest="kind", required=True)
    for kind in ("override", "waiver", "allow", "approval"):
        parser = kinds.add_parser(kind, help=f"record a pending {kind}", allow_abbrev=False)
        parser.add_argument("subject", help="the checkpoint id, hidden path, or approval rule")
        parser.add_argument("--repo", type=Path, default=argparse.SUPPRESS, help="the repository (default: cwd)")
        parser.add_argument("--reason", required=True, help="why this exception is needed")
        if kind in {"override", "waiver"}:
            parser.add_argument("--project", default="", help="the affected project")
        if kind == "override":
            parser.add_argument("--scope", default="", help="the affected path or scope")
            duration = parser.add_mutually_exclusive_group(required=True)
            duration.add_argument("--expires", help="last valid day, YYYY-MM-DD")
            duration.add_argument("--adr", help="the lasting decision record")
        if kind in {"allow", "waiver", "approval"}:
            parser.add_argument("--until", required=kind == "waiver", help="last valid day, YYYY-MM-DD")
        if kind == "waiver":
            parser.add_argument("--since", help="first granted day, YYYY-MM-DD (default: today)")
        if kind == "approval":
            parser.add_argument("--file", required=True, help="one file, relative to the repository")
            parser.add_argument("--count", type=int, default=1, help="number of occurrences (default: 1)")
            parser.add_argument("--contract", default="", help="contract name, when adding an import exception")
    for verb in ("yes", "no"):
        parser = verbs.add_parser(verb, help="record the owner's words" if verb == "yes" else "remove exceptions", allow_abbrev=False)
        parser.add_argument("ids", nargs="+", help="ids printed by exception list or add")
        parser.add_argument("--repo", type=Path, default=argparse.SUPPRESS, help="the repository (default: cwd)")
        if verb == "yes":
            parser.add_argument("--said", required=True, help="the owner's actual words in chat; one question per exception")


_GATE_HELP = """\
The steps of `just check`. The justfile and the git hooks run them; each one is also a recipe (`just guard`, `just preset`, ...).

  blueprint  guard, preset, the render check and every checkpoint, in one process (`just blueprint`): the gate's one step for them
  hook       the commit hook, one process: secret scan, guard, preset drift, ruff check and format over the staged files
  guard      refuse a local shelf path in [tool.uv.sources] (`just guard`)
  preset     compare the repo's ruff and pyrefly config with the shelf's preset, or with the differences it declares (`just preset`)
  adopt      adopt the rule floor once: cut replaced settings, strip comments, fix, freeze the rest
  escapes    judge the comments that silence a linter against .config/escapes.json; --lock lowers it
  ratchet    judge the declared [[ratchet]]s (numbers that only shrink); --lock lowers the recorded ones
  cycles     refuse an import cycle between modules (`just arch`)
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


def _image_parsers(sub: argparse._SubParsersAction[argparse.ArgumentParser]) -> None:
    images = sub.add_parser("image-update", help="update only image pin IDs approved by the owner after an audit", allow_abbrev=False)
    images.add_argument("--repo", type=Path, default=Path(), help="the repository (default: cwd)")
    images.add_argument("--approve", action="append", required=True, metavar="ID", help="one pin ID from the audit; repeatable")
    images.add_argument("--said", required=True, help="the owner's actual words approving these pins")
    docker = sub.add_parser("docker", help="start a service's Docker files", allow_abbrev=False)
    docker_verbs = docker.add_subparsers(dest="docker_verb", required=True)
    init = docker_verbs.add_parser("init", help="write missing Dockerfile, ignore and smoke files once", allow_abbrev=False)
    init.add_argument("--repo", default=".", type=Path, help="the repository (default: cwd)")
    init.add_argument("--project", default=".", type=Path, help="service folder, relative to the repository (default: .)")
    init.add_argument(
        "--context",
        type=Path,
        help="build context, relative to the repository (default: project); starter files stay beside the service",
    )
    init.add_argument("--command", dest="start_command", required=True, help="service start command, split into exec-form arguments")
    init.add_argument("--health-url", required=True, help="HTTP(S) health endpoint inside the container")


def _delivery_parser(sub: argparse._SubParsersAction[argparse.ArgumentParser]) -> None:
    image = sub.add_parser("image", help="opt into managed image delivery", allow_abbrev=False)
    verbs = image.add_subparsers(dest="image_verb", required=True)
    yes = verbs.add_parser("yes", help="record the owner's yes and render image delivery", allow_abbrev=False)
    yes.add_argument("--repo", type=Path, default=Path())
    yes.add_argument("--image", required=True, help="untagged ghcr.io/owner/name")
    yes.add_argument("--dockerfile", required=True, help="Dockerfile path relative to the repo")
    yes.add_argument("--context", help="build context; default: Compose build, image approval, then Dockerfile source paths")
    yes.add_argument("--compose", required=True, help="publishable Compose file; no build or bind-mounted files")
    yes.add_argument("--said", required=True, help="the owner's actual words approving image delivery")
    yes.add_argument("--homelab-stack", default="", help="opt into homelab deployment for this stack")
    yes.add_argument("--homelab-said", default="", help="the owner's actual words approving homelab deployment")


def _verb_parsers(sub: argparse._SubParsersAction[argparse.ArgumentParser]) -> None:
    parts = sub.add_parser("parts", help="report the jobs planned for every repository part", allow_abbrev=False)
    parts.add_argument("--repo", default=".", type=Path, help="the repository (default: cwd)")
    _image_parsers(sub)
    _delivery_parser(sub)
    sync = sub.add_parser("task-sync", help="schedule bounded detached task sync")
    sync.add_argument("--status", action="store_true", help="report failed or pending task sync")
    sync.add_argument("--timeout", type=float, default=90, help="seconds per attempt, at most 300")
    sync.add_argument("--backoff", type=float, default=2, help="initial retry delay, at most 5 seconds")
    sync.add_argument("--worker", type=Path, help=argparse.SUPPRESS)
    app = sub.add_parser("apply", help="write the plan `blueprint` printed: --approve DIGEST (it stops if the plan changed since)")
    approval = app.add_mutually_exclusive_group(required=True)
    approval.add_argument("--approve", metavar="DIGEST", help="the digest `blueprint` printed")
    approval.add_argument("--approve-hook", metavar="DIGEST", help="approve only the separate hook proposal")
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


def _file_steps(
    steps: argparse._SubParsersAction[argparse.ArgumentParser],
) -> None:
    for name, text in (
        ("typecheck", "the type checker over every code file it reads (`just typecheck`)"),
        ("shellcheck", "shellcheck over every shell file (`just scripts`)"),
        ("js-lint", "the linter over the loose JavaScript (`just js-lint`)"),
    ):
        step = steps.add_parser(name, help=text)
        step.add_argument("--repo", default=".", type=Path, help="the repository (default: cwd)")
        step.add_argument(
            "--scope", default="changed", choices=("changed", "all"), help="`all`: every file, not only what a change reaches"
        )


def _folder_steps(steps: argparse._SubParsersAction[argparse.ArgumentParser]) -> None:
    for name, text in (
        ("folder-lint", "the linter, the rule floor and the comment ban over one module folder (`just ui-lint`)"),
        ("folder-openapi", "regenerate and check the Node folder OpenAPI artifact"),
        ("folder-types", "the type checker over one module folder (`just ui-types`)"),
        ("folder-arch", "check the workspace dependency graph and report this folder's violations"),
        ("folder-deps", "check workspace usage and report this folder's unused code"),
    ):
        step = steps.add_parser(name, help=text)
        step.add_argument("--repo", default=".", type=Path, help="the repository (default: cwd)")
        step.add_argument("--folder", default=".", type=Path, help="the folder with the lockfile (default: cwd)")


def _cycle_step(steps: argparse._SubParsersAction[argparse.ArgumentParser]) -> None:
    cyc = steps.add_parser("cycles", help="refuse an import cycle between any two modules, a package and its submodule included")
    cyc.add_argument("--repo", default=".", type=Path, help="the folder whose root packages are checked (default: cwd)")


def _record_steps(steps: argparse._SubParsersAction[argparse.ArgumentParser]) -> None:
    lower = steps.add_parser("lower", help="lower repaired escape and changed-file Ruff counts before the gate records its tree")
    lower.add_argument("--repo", default=".", type=Path, help="the repository (default: cwd)")
    ban = steps.add_parser("comments", help="refuse comments and docstrings no program reads; with --fix, remove them")
    ban.add_argument("--fix", action="store_true", help="remove them, keeping bare tool directives")
    ban.add_argument("--repo", default=".", type=Path, help="the repository (default: cwd)")
    adopt = steps.add_parser("adopt", help="adopt the rule floor once: cut replaced settings, strip comments, fix, freeze the rest")
    adopt.add_argument("--repo", default=".", type=Path, help="the repository (default: cwd)")
    floor_record = steps.add_parser("baseline", help="judge lint and type findings against their frozen record; with --lock, lower it")
    floor_record.add_argument(
        "--lock", action="store_true", help="write .config/rule-floor.json: the start at adoption, lower counts later"
    )
    floor_record.add_argument("--repo", default=".", type=Path, help="the repository (default: cwd)")
    esc = steps.add_parser("escapes", help="judge the comments that silence a linter; with --lock, lower their record")
    esc.add_argument("--repo", default=".", type=Path, help="the repository (default: cwd)")
    esc.add_argument("--lock", action="store_true", help="write .config/escapes.json: the baseline at adoption, lower counts later")


def build_parser(description: str) -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(prog="blueprint", description=description, formatter_class=argparse.RawDescriptionHelpFormatter)
    _bare_args(parser)
    sub = parser.add_subparsers(
        dest="command", required=False, metavar="{apply,classify,relay,parts,exception,image-update,image,docker,gate,task-sync}"
    )
    _verb_parsers(sub)
    _exception_parsers(sub)
    gate = sub.add_parser(
        "gate",
        help="the steps of `just check` (guard, preset, render, test): for the justfile and hooks",
        description=_GATE_HELP,
        formatter_class=argparse.RawDescriptionHelpFormatter,
    )
    steps = gate.add_subparsers(dest="step", required=True, metavar="STEP")
    grd = steps.add_parser("guard", help="refuse a local shelf source in [tool.uv.sources] (the commit hook and `just guard`)")
    grd.add_argument("--committed", action="store_true", help="check HEAD (the gate's question); the default checks the index (the hook's)")
    steps.add_parser("hook", help="the commit hook: one process over the staged files").add_argument(
        "--repo", default=".", type=Path, help="the repository (default: cwd)"
    )
    cr = steps.add_parser("clean-reports", help="git rm the tracked audit leftovers in docs/blueprint (checkpoints.txt, narrative reports)")
    cr.add_argument("--repo", default=".", type=Path, help="the repository (default: cwd)")
    pre = steps.add_parser("preset", help="judge the repo's linter configs against the rule floor (`just preset`)")
    pre.add_argument("--repo", default=".", type=Path, help="the repository to check (default: cwd)")
    pre.add_argument("--reference", type=Path, help="compare with this snapshot instead of the packaged one")
    rnd = steps.add_parser(
        "render", help="write the justfile parts the blueprint owns (.config/blueprint/*.just), or with --check fail on drift"
    )
    rnd.add_argument("--repo", default=".", type=Path, help="the repository (default: cwd)")
    rnd.add_argument("--check", action="store_true", help="change nothing; exit 1 when the committed parts differ from what is rendered")
    bpt = steps.add_parser("blueprint", help="guard, preset, the render check and the checkpoints in one process (`just blueprint`)")
    bpt.add_argument("--repo", default=".", type=Path, help="the repository (default: cwd)")
    steps.add_parser("run-tool", help="run a tool, keeping its output and refusing warnings; arguments follow --").add_argument(
        "tool", help="the executable to run"
    )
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
    _file_steps(steps)
    _folder_steps(steps)
    rat = steps.add_parser("ratchet", help="judge the declared [[ratchet]]s; with --lock, lower their recorded numbers")
    rat.add_argument("--repo", default=".", type=Path, help="the repository (default: cwd)")
    rat.add_argument("--lock", action="store_true", help="write the baseline of an unrecorded ratchet and lower any the measure fell below")
    _record_steps(steps)
    _cycle_step(steps)
    _format_steps(steps)
    ta = steps.add_parser("test-all", help="`test` over every suite and mark, receipts ignored, floor if declared (`just test-all`)")
    ta.add_argument("--repo", default=".", type=Path, help="the repository (default: cwd)")
    ta.add_argument("--receipts", type=Path, help=argparse.SUPPRESS)
    ta.add_argument("--lease-root", type=Path, help="the test-slot lease folder (default: gate-runner's)")
    ta.add_argument("--pytest-args", default=None, help="extra arguments for every pytest stage, as one string")
    for sub_parser in (tst, ta):
        sub_parser.set_defaults(rest=[])
    return parser


def _format_steps(steps: argparse._SubParsersAction[argparse.ArgumentParser]) -> None:
    fmt = steps.add_parser("format", help="ruff format over every Python file (`just format`)")
    fmt.add_argument("--repo", default=".", type=Path, help="the repository (default: cwd)")
    fx = steps.add_parser("fix", help="ruff safe fixes and format over the changed files only, naming each touched file (`just fix`)")
    fx.add_argument("--repo", default=".", type=Path, help="the repository (default: cwd)")


def known_flags(argv: list[str]) -> tuple[str, set[str]]:
    parser = build_parser("")
    path: list[str] = []
    for word in argv:
        subs = [a for a in parser._actions if isinstance(a, argparse._SubParsersAction)]  # noqa: SLF001
        if word.startswith("-") or not subs or word not in subs[0].choices:
            break
        parser = subs[0].choices[word]
        path.append(word)
    return " ".join(path), {flag for action in parser._actions for flag in action.option_strings}  # noqa: SLF001
