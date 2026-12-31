from __future__ import annotations

import argparse
import json
import shlex
import sys
from dataclasses import asdict
from pathlib import Path

from any_slot.pool import BrokenLimitError, DirtySlotError, NoFreeSlotError, Pool, RepoNotReadyError, SlotPrepareError


def main(argv: list[str] | None = None) -> int:
    p = argparse.ArgumentParser(prog="any-slot", description="Manage a pool of reusable git checkouts.")
    p.add_argument("--repo", type=Path, default=Path.cwd())
    p.add_argument("--base", default="origin/main")
    p.add_argument("--max", type=int, default=1, dest="max_slots")
    p.add_argument("--prepare", help="command that prepares a slot (e.g. 'just bootstrap')")
    p.add_argument("--ready", help="cheap readiness command the repository chooses (not its full check)")
    p.add_argument("--max-broken", type=int, default=3)
    p.add_argument("--input", action="append", default=[], help="file whose change means the slot must be prepared again")
    sub = p.add_subparsers(dest="cmd", required=True)
    sub.add_parser("list")
    sub.add_parser("create").add_argument("count", type=int, nargs="?", default=1)
    sub.add_parser("check").add_argument("name")
    sub.add_parser("retire").add_argument("name")
    r = sub.add_parser("resolve")
    r.add_argument("name")
    r.add_argument("--discard", action="store_true")
    args = p.parse_args(argv)
    pool = Pool(
        args.repo,
        base=args.base,
        max_slots=args.max_slots,
        prepare=tuple(shlex.split(args.prepare)) if args.prepare else None,
        ready=tuple(shlex.split(args.ready)) if args.ready else None,
        max_broken=args.max_broken,
        inputs=args.input,
    )
    try:
        match args.cmd:
            case "list":
                out = pool.list()
            case "create":
                out = pool.create(args.count)
            case "check":
                out = (pool.check(args.name),)
            case "retire":
                out = (pool.retire(args.name),)
            case _:
                out = (pool.resolve(args.name, "discard" if args.discard else "park"),)
    except (BrokenLimitError, RepoNotReadyError, SlotPrepareError, DirtySlotError, NoFreeSlotError, ValueError) as exc:
        sys.stderr.write(f"{exc}\n")
        return 1
    sys.stdout.write(json.dumps([{**asdict(i), "path": str(i.path)} for i in out], indent=2) + "\n")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
