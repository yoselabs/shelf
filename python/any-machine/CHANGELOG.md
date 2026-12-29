# any-machine — changelog

AI-facing only: one line per contract-shape change, arrow notation. No prose, no rationale
(see the ledger for why). Read this before source/README when reconciling a pin
(agent-loop.md WORKFLOW: RECEIVE).

- 0.1.0: new. `Machine(moves: Mapping[(state, event), state], *, initial, terminal)`; `Machine.transition(current, event, *, at: Cell | None = None) -> Shifted | Barred | Raced`; `Cell(con, table, key_col, key, rev, revisioned, state_col="status")`; `Shifted(before, after, event)`; `Barred(state, event, cause: BarCause)`; `Raced(state, event)`; `BarCause`; `MachineError`; `any_machine.testing.check_machine(machine, states, events)`
