"""``any-dev`` (or ``python -m any_dev``) ``up|stop|restart|status|open|logs``: a thin layer over the session. Exit 0 as asked, 1 not.

``supervise`` and ``watch`` are the two processes ``up`` starts (hidden from the help); nobody types them.
"""

from __future__ import annotations

import argparse
import os
import sys
from pathlib import Path

from any_dev import client, daemon, watcher
from any_dev.errors import DevError
from any_dev.layout import tail_lines
from any_dev.overview import Line, lines_of, live_sessions, render_json, render_table
from any_dev.pick import open_in_browser, pick_service, pick_session
from any_dev.render import failure_logs, render
from any_dev.spec import IDLE_S

TAIL = 50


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
        prog="any-dev", description="One dev session per worktree: the services of .config/dev.toml on held ports."
    )
    sub = parser.add_subparsers(dest="verb", required=True, metavar="{up,stop,restart,status,open,logs}")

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
    p = rooted(
        "status",
        "Show this worktree's session (exit 1 unless every service is ready), or with --all every live session of this user.",
        _status,
    )
    p.add_argument("--all", action="store_true", help="one row per service of every live session of this user, from any folder (exit 0)")
    p.add_argument("--json", action="store_true", help="the rows as a JSON list with stable keys instead of a table")
    p = verb("open", "Print a service's url; open it in the browser when stdout is a terminal or with --open.", _open)
    _where(p)
    p.add_argument("service", nargs="?", help="a service name (default: the primary one)")
    p.add_argument("--open", action="store_true", help="open it in the default browser even when stdout is not a terminal")
    p = verb("logs", "Print the last lines of a service's log.", _logs)
    _where(p)
    p.add_argument("service", nargs="?", help="a service name (default: the primary one)")
    p.add_argument("--tail", type=int, default=TAIL, help=f"how many lines (default {TAIL})")
    p = rooted("supervise", None, _supervise)
    p.add_argument("--max-idle", type=float, required=True, help="seconds unasked before the session stops; 0 never")
    verb("watch", None, _watch).add_argument("fd", type=int, help="the read end of the supervisor's pipe")
    return parser


def _where(parser: argparse.ArgumentParser) -> None:
    parser.add_argument("--root", type=Path, default=None, help="the worktree (default: the one the current folder is in)")
    parser.add_argument("--session", default=None, help="a live session of this user, by a prefix of <repo>@<folder>")


def _report(status: client.Status) -> int:
    sys.stdout.write(render(status) + "\n")
    if logs := failure_logs(status):
        sys.stdout.write(logs + "\n")
    return 0 if status.ok else 1


def _up(args: argparse.Namespace) -> int:
    # An agent starts a session without a terminal and may forget it; a person at a terminal asked for it and stops it himself.
    max_idle = args.max_idle if args.max_idle is not None else (0.0 if sys.stdin.isatty() else IDLE_S)
    seen = client.up(args.root, os.environ, max_idle=max_idle)
    if seen.index_problem:
        sys.stderr.write(f"any_dev: {seen.index_problem}\n")
    return _report(seen)


def _status(args: argparse.Namespace) -> int:
    if args.all:
        sessions, problem = live_sessions(os.environ)
        if problem:
            sys.stderr.write(f"any_dev: {problem}\n")
        _lines(tuple(line for seen in sessions for line in lines_of(seen)), as_json=args.json)
        return 0
    seen = client.status(args.root)
    if args.json:
        _lines(lines_of(seen), as_json=True)
        return 0 if seen.ok else 1
    return _report(seen)


def _lines(lines: tuple[Line, ...], *, as_json: bool) -> None:
    sys.stdout.write((render_json(lines) if as_json else render_table(lines)) + "\n")


def _open(args: argparse.Namespace) -> int:
    seen = pick_session(os.environ, root=args.root, name=args.session, cwd=Path.cwd())
    row = pick_service(seen, args.service)
    if row.url is None:
        sys.stderr.write(f"any_dev: {row.name} has {'no address yet' if row.ready is not None else 'no port'}\n")
        return 1
    seen.layout.touch()
    sys.stdout.write(row.url + "\n")
    sys.stdout.flush()
    if (args.open or sys.stdout.isatty()) and not open_in_browser(row.url):
        sys.stderr.write("any_dev: no browser took the url (set $BROWSER)\n")
        return 1
    return 0


def _logs(args: argparse.Namespace) -> int:
    seen = pick_session(os.environ, root=args.root, name=args.session, cwd=Path.cwd())
    row = pick_service(seen, args.service)
    path = seen.layout.log(row.name)
    if not path.is_file():
        sys.stderr.write(f"any_dev: {row.name} has no log yet ({path})\n")
        return 1
    if args.tail > 0:
        sys.stdout.write("".join(f"{line}\n" for line in tail_lines(path, args.tail)))
    return 0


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
