"""Child for the cancel tests: drain the table with a handler that runs until cancelled.

Run with `python -I`; argv: db_path lease_root. Prints `STARTED <key>` when a handler begins and `CANCELLED <key>` when it is
cancelled, then `DRAINED` when the drain returns. Ends on stdin EOF (stop event) so a test can also stop it cleanly.
"""

from __future__ import annotations

import asyncio
import sys
from pathlib import Path

from any_work import Claimed, Work, drain

work = Work(Path(sys.argv[1]), Path(sys.argv[2]))


async def handler(claimed: Claimed) -> None:
    print(f"STARTED {claimed.key}", flush=True)
    try:
        await asyncio.Event().wait()
    except asyncio.CancelledError:
        print(f"CANCELLED {claimed.key}", flush=True)
        raise


async def main() -> None:
    stop = asyncio.Event()
    loop = asyncio.get_running_loop()
    watcher = asyncio.create_task(asyncio.to_thread(sys.stdin.read))
    watcher.add_done_callback(lambda _: loop.call_soon_threadsafe(stop.set))
    await drain(work, handler, idle_exit_s=None, poll_s=0.05, stop=stop)
    print("DRAINED", flush=True)


asyncio.run(main())
