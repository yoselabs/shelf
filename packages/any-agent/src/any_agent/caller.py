import signal


class EntrySignal(SystemExit):
    def __init__(self, signum: int) -> None:
        super().__init__(128 + signum)
        self.signum = signum


class ParentGone(SystemExit):
    def __init__(self) -> None:
        super().__init__(1)


def caller_cause(exc: BaseException) -> tuple[str, int | None]:
    if isinstance(exc, EntrySignal):
        return "entry_signal", exc.signum
    if isinstance(exc, KeyboardInterrupt):
        return "interrupt", signal.SIGINT
    if isinstance(exc, ParentGone):
        return "parent_gone", None
    return "caller", None
