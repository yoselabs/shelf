from typing import Literal, Protocol

from any_agent import events as ev

type EndStatus = Literal["done", "error", "killed", "timeout"]


class LiveSink(Protocol):
    def started(self, pid: int) -> None: ...

    def feed(self, e: ev.HarnessEvent) -> None: ...

    def poll(self, idle_s: float) -> None: ...

    def end(self, status: EndStatus, cost_usd: float | None = None) -> None: ...


class NullSink:
    def started(self, pid: int) -> None:
        pass

    def feed(self, e: ev.HarnessEvent) -> None:
        pass

    def poll(self, idle_s: float) -> None:
        pass

    def end(self, status: EndStatus, cost_usd: float | None = None) -> None:
        pass
