# any-drain: changelog

AI-facing only: one line per contract-shape change, arrow notation.

- 0.1.0: first release: `gate_ddl(table)`, `Gate(Outbox, table)` (`boundary`, `read`, `admit`, `admit_at`, `request`, `complete`, `reopen`, `drained`), `Drain(gate, outbox, me, observe, world, owners, wait, report, interval)` (`inspect`, `settle`, `drain`, `restart`), `Boundary`, `Phase`, `Seen`, `Conclusion`, `Worker`, `Result`, `GateClosedError`
