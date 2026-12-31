from __future__ import annotations

from typing import TYPE_CHECKING

from any_ticket_loop.model import Done, Gone, Landed

if TYPE_CHECKING:
    from any_tracker import Held

    from any_ticket_loop.model import Outcome


class FakeRunner:
    """Runs live in this object, not in the Loop, so a test can drop a Loop (a kill) and build another over the same runs.

    `script(key, *outcomes)` says what each poll of that task's runs answers, in order; the last repeats. Default: done at once.
    """

    def __init__(self) -> None:
        self.runs: dict[str, str] = {}
        self.launches: list[tuple[str, bool]] = []
        self.stopped: list[str] = []
        self._scripts: dict[str, list[Outcome]] = {}
        self._polls: dict[str, int] = {}

    def script(self, key: str, *outcomes: Outcome) -> None:
        self._scripts[key] = list(outcomes)

    def vanish(self, run_id: str) -> None:
        self.runs.pop(run_id, None)

    def launch(self, task: Held, run_id: str, *, resume: bool) -> None:
        self.launches.append((run_id, resume))
        self.runs.setdefault(run_id, task.key)
        self._polls.setdefault(run_id, 0)

    def poll(self, run_id: str, /) -> Outcome:
        if run_id not in self.runs:
            return Gone()
        script = self._scripts.get(self.runs[run_id], [Done("ok")])
        at = self._polls[run_id]
        self._polls[run_id] = at + 1
        return script[min(at, len(script) - 1)]

    def stop(self, run_id: str, /) -> None:
        self.stopped.append(run_id)
        self.runs.pop(run_id, None)

    def live(self) -> list[str]:
        return sorted(self.runs)


class FakeLanding:
    def __init__(self, refuse: dict[str, str] | None = None) -> None:
        self.refuse = refuse or {}
        self.asked: list[tuple[str, str]] = []
        self.summaries: list[str] = []

    def land(self, task: Held, done: Done, run_id: str) -> Landed:
        self.asked.append((task.key, run_id))
        self.summaries.append(done.summary)
        reason = self.refuse.get(task.key)
        return Landed(False, reason) if reason else Landed(True)

