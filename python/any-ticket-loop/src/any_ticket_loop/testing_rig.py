from __future__ import annotations

from dataclasses import dataclass

from any_tracker import Board, Held, Item, apply, board, plan
from any_tracker.graph_testing import FakeGraph
from any_tracker.testing import FakeDispatch, FakeTracker

from any_ticket_loop import Config, Landing, Loop, MemoryStore
from any_ticket_loop.testing import FakeRunner

LABEL = "task"


@dataclass
class Rig:
    tracker: FakeTracker
    dispatch: FakeDispatch
    graph: FakeGraph
    runner: FakeRunner
    store: MemoryStore
    clock: list[float]

    def loop(
        self, *, slots: int = 2, landing: Landing | None = None, max_attempts: int = 2, max_wakes: int = 6, stop_after: int = 3
    ) -> Loop:
        config = Config(
            LABEL,
            "me",
            slots,
            landing=landing,
            max_attempts=max_attempts,
            max_wakes=max_wakes,
            stop_after_parked=stop_after,
            now=lambda: self.clock[0],
        )
        return Loop(self.tracker, self.dispatch, self.runner, self.store, config)

    def tree(self, spec: dict[str, tuple[str, ...]]) -> None:
        items = [Item("f:1", "Feature", "", ("feature",), acceptance="the feature holds")]
        items += [
            Item(f"f:1/{k}", k, "", (LABEL,), acceptance=f"{k} holds", parent="f:1", needs=tuple(f"f:1/{n}" for n in needs))
            for k, needs in spec.items()
        ]
        apply(self.tracker, plan(items, []))

    def kids(self) -> list[Held]:
        return list(self.graph.children("f:1"))

    def board(self) -> Board:
        return board(self.kids())


def make_rig() -> Rig:
    tracker = FakeTracker()
    dispatch = FakeDispatch(tracker)
    return Rig(tracker, dispatch, FakeGraph(tracker), FakeRunner(), MemoryStore(), [0.0])
