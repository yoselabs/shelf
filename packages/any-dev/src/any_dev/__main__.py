"""``python -m any_dev up|stop|restart|status``: a thin layer over :mod:`any_dev.client`. Exit 0 as asked, 1 not.

``supervise`` and ``watch`` are the two processes ``up`` starts (hidden from the help); nobody types them.
"""

from __future__ import annotations

import argparse
import os
import sys
from pathlib import Path

from any_dev import client, daemon, watcher
from any_dev.errors import DevError
from any_dev.render import failure_logs, render
from any_dev.spec import IDLE_S


def main(argv: list[str] | None = None) -> int:
    args = _parser().parse_args(argv)
    try:
        code: int = args.run(args)
    except (DevError, OSError) as exc:
        sys.stderr.write(f"any_dev: {exc}\n")
        return 1
    return code


def _parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        prog="any_dev", description="One dev session per worktree: the services of .config/dev.toml on held ports."
    )
    sub = parser.add_subparsers(dest="verb", required=True, metavar="{up,stop,restart,status}")

    def verb(name: str, text: str | None, run: object) -> argparse.ArgumentParser:
        if text is None:  # an internal verb: reachable, but not listed
            p = sub.add_parser(name, description=f"Internal: the {name} process `up` starts.")
        else:
            p = sub.add_parser(name, help=text, description=text)
        p.set_defaults(run=run)
        return p

    def rooted(name: str, text: str | None, run: object) -> argparse.ArgumentParser:
        p = verb(name, text, run)
        p.add_argument("--root", type=Path, default=Path(), help="the worktree (default: the current folder)")
        return p

    idle = f"stop after this many seconds nobody asks about it; 0 never (default: {IDLE_S:g}, or never from a terminal)"
    p = rooted("up", "Start the session and wait until every service is ready; a live session is only reported. Idempotent.", _up)
    p.add_argument("--max-idle", type=float, default=None, help=idle)
    rooted("stop", "Stop the session and release its ports.", _stop)
    p = rooted("restart", "Restart one service; its port stays held, so its url does not change.", _restart)
    p.add_argument("service", help="a service name of .config/dev.toml")
    rooted("status", "Show this worktree's session. Exit 1 unless every service is ready.", _status)
    p = rooted("supervise", None, _supervise)
    p.add_argument("--max-idle", type=float, required=True, help="seconds unasked before the session stops; 0 never")
    verb("watch", None, _watch).add_argument("fd", type=int, help="the read end of the supervisor's pipe")
    return parser


def _report(status: client.Status) -> int:
    sys.stdout.write(render(status) + "\n")
    if logs := failure_logs(status):
        sys.stdout.write(logs + "\n")
    return 0 if status.ok else 1


def _up(args: argparse.Namespace) -> int:
    # An agent starts a session without a terminal and may forget it; a person at a terminal asked for it and stops it himself.
    max_idle = args.max_idle if args.max_idle is not None else (0.0 if sys.stdin.isatty() else IDLE_S)
    return _report(client.up(args.root, os.environ, max_idle=max_idle))


def _status(args: argparse.Namespace) -> int:
    return _report(client.status(args.root))


def _stop(args: argparse.Namespace) -> int:
    sys.stdout.write("dev: stopped\n" if client.stop(args.root) else "dev: not running\n")
    return 0


def _restart(args: argparse.Namespace) -> int:
    client.restart(args.root, args.service)
    sys.stdout.write(f"dev: restarted {args.service}\n")
    return 0


def _supervise(args: argparse.Namespace) -> int:
    return daemon.serve(args.root, os.environ, max_idle=args.max_idle)


def _watch(args: argparse.Namespace) -> int:
    return watcher.run(args.fd)


if __name__ == "__main__":
    sys.exit(main())
