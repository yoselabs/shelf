from __future__ import annotations

import argparse
import os
import shlex
import sys
from pathlib import Path
from typing import TYPE_CHECKING

import stream_proc

from any_slot.errors import SlotError
from any_slot.model import Config
from any_slot.pool import Pool
from any_slot.preparer import CommandPreparer

if TYPE_CHECKING:
    from collections.abc import Mapping, Sequence

    from any_slot.model import SavedWork, SlotInfo

__all__ = ["main"]


def _parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(prog="any-slot", description="Operate a pool of reusable git checkouts.")
    parser.add_argument("--repo", type=Path, default=Path.cwd())
    parser.add_argument("--prepare", default="", help="command that makes a checkout ready, run when the inputs change")
    parser.add_argument("--ready", default="", help="quick command that must pass every time a slot is handed out")
    parser.add_argument("--input", action="append", default=[], help="file whose content decides when prepare runs again")
    parser.add_argument("--max-slots", type=int, default=2)
    parser.add_argument("--min-free-gb", type=float, default=Config.min_free_gb)
    verbs = parser.add_subparsers(dest="verb", required=True)
    verbs.add_parser("list")
    verbs.add_parser("saved")
    verbs.add_parser("doctor")
    create = verbs.add_parser("create")
    create.add_argument("count", type=int)
    for verb in ("check", "save", "retire", "shell"):
        one = verbs.add_parser(verb)
        one.add_argument("name")
        if verb == "check":
            one.add_argument("--scrub", action="store_true")
        if verb == "retire":
            one.add_argument("--why", default="retired by an operator")
    discard = verbs.add_parser("discard")
    discard.add_argument("name")
    discard.add_argument("--yes", action="append", default=[], metavar="FILE", help="a file that may be thrown away; repeat for each one")
    drop = verbs.add_parser("drop-saved")
    drop.add_argument("ref")
    probe = verbs.add_parser("probe")
    probe.add_argument("--at", default="HEAD")
    return parser


def _line(info: SlotInfo) -> str:
    extra = f" owner={info.owner}" if info.owner else ""
    extra += f" files={len(info.files)}" if info.files else ""
    extra += f" why={info.why}" if info.why else ""
    return f"{info.name} {info.state}{extra}"


def _saved_line(work: SavedWork) -> str:
    return f"{work.ref} ticket={work.ticket or '-'} run={work.run} kind={work.kind} {'finished' if work.finished else 'open'}"


def main(argv: Sequence[str] | None = None, ambient: Mapping[str, str] | None = None) -> int:
    args = _parser().parse_args(argv)
    env = dict(os.environ if ambient is None else ambient)
    preparer = CommandPreparer(
        prepare_argv=tuple(shlex.split(args.prepare)),
        ready_argv=tuple(shlex.split(args.ready)),
        inputs=tuple(args.input),
    )
    pool = Pool(args.repo, preparer, env, Config(max_slots=args.max_slots, min_free_gb=args.min_free_gb))
    try:
        return _run(pool, args, env)
    except SlotError as exc:
        sys.stderr.write(f"{exc}\n")
        return 1


def _run(pool: Pool, args: argparse.Namespace, env: Mapping[str, str]) -> int:
    match args.verb:
        case "list" | "doctor" | "saved" | "create" | "check":
            _show(pool, args)
        case "probe":
            result = pool.probe(args.at)
            sys.stdout.write(f"{'ok' if result.ok else 'fails at ' + result.step}\n")
            return 0 if result.ok else 1
        case "shell":
            with pool.hold(args.name) as slot:
                return stream_proc.completed_text(
                    [env.get("SHELL", "/bin/sh")], cwd=slot.path, env=env, check=False, timeout=None
                ).returncode
        case _:
            _change(pool, args)
    return 0


def _show(pool: Pool, args: argparse.Namespace) -> None:
    match args.verb:
        case "saved":
            lines = [_saved_line(work) for work in pool.saved()]
        case "create":
            lines = [_line(info) for info in pool.create(args.count)]
        case "check":
            lines = [_line(pool.check(args.name, scrub=args.scrub))]
        case _:
            pool.reconcile()
            lines = [_line(info) for info in pool.slots()]
    sys.stdout.write("".join(f"{line}\n" for line in lines))


def _change(pool: Pool, args: argparse.Namespace) -> None:
    match args.verb:
        case "save":
            sys.stdout.write(_saved_line(pool.save(args.name)) + "\n")
        case "retire":
            pool.retire(args.name, args.why)
        case "discard":
            sys.stdout.write(_line(pool.discard(args.name, confirm=args.yes)) + "\n")
        case "drop-saved":
            pool.drop_saved(args.ref)


if __name__ == "__main__":
    raise SystemExit(main())
