from __future__ import annotations

import argparse
import sys

from any_tasks import sync
from any_tasks.board import board


def main(argv: list[str] | None = None) -> int:
    words = sys.argv[1:] if argv is None else argv
    if words and words[0] == "board":
        return board.main(words[1:])
    if words and words[0] == "sync":
        return sync.main(words[1:])
    parser = argparse.ArgumentParser(description="A local beads task board and bounded detached task sync.")
    sub = parser.add_subparsers(dest="command", required=True)
    sub.add_parser("board", help="serve the local task board")
    sub.add_parser("sync", help="schedule bounded detached task sync")
    parser.parse_args(words)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
