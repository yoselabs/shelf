from __future__ import annotations

import signal


def _stop_on_signal(_number: int, _frame: object) -> None:
    raise KeyboardInterrupt


def stop_on_terminate() -> None:
    for number in (signal.SIGTERM, signal.SIGHUP):
        try:
            signal.signal(number, _stop_on_signal)
        except ValueError:
            break
