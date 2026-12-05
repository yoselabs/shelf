# any-machine

**Stop spreading "which state may follow which" across `if` chains and SQL `WHERE` clauses.** A status column plus scattered guards lets a
wrong move be written and found weeks later. Here the moves are one table over an enum of states and an enum of events; anything not in
it is refused with a typed cause, and a stored row moves by compare-and-swap so two writers cannot both win.

Default view: `machine.transition(current, event)` returns `Shifted`, `Barred` (with a `BarCause`) or, with a `Cell`, `Raced`.
Opt-ins: a `Cell` (a row of a revisioned sqlite table) to apply the move through sqlite-store's `cas_update`;
`any_machine.testing.check_machine` for your suite.

```python
from enum import StrEnum
from any_machine import Machine, Shifted
from any_machine.testing import check_machine

class Lamp(StrEnum):
    OFF = "off"
    ON = "on"
    BROKEN = "broken"

class Press(StrEnum):
    TOGGLE = "toggle"
    SMASH = "smash"

lamp = Machine(
    {(Lamp.OFF, Press.TOGGLE): Lamp.ON, (Lamp.ON, Press.TOGGLE): Lamp.OFF, (Lamp.ON, Press.SMASH): Lamp.BROKEN},
    initial=Lamp.OFF,
    terminal=frozenset({Lamp.BROKEN}),
)
check_machine(lamp, Lamp, Press)          # in a test: no unreachable state, no dead end, no undeclared move
lamp.transition(Lamp.OFF, Press.TOGGLE)   # Shifted(before=OFF, after=ON, event=TOGGLE)
```

A write: `lamp.transition(Lamp.OFF, Press.TOGGLE, at=Cell(con, "lamps", "id", 1, rev, frozenset({"lamps"})))` inside the caller's transaction
returns `Raced` when the row is no longer `OFF` or its `rev` moved; nothing is written for `Barred` or `Raced`.

Not any-eventlog: that folds an append-only file of events into a state with one reducer per kind; this guards one stored state. Not
any-work's retry logic: the table says which status may follow which, never when to retry.
