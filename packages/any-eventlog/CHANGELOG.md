# any-eventlog — changelog

AI-facing only: one line per contract-shape change, arrow notation. No prose, no rationale
(see the ledger for why). Read this before source/README when reconciling a pin
(agent-loop.md WORKFLOW: RECEIVE).

- 0.1.0: new. `EventLog(path, kinds: type[StrEnum], reducers: Mapping[kind, Reducer], initial)`; `append(Event)`; `events() -> tuple[Event, ...]`; `state() -> S`; `Event(event_id, ts, actor, kind, data)`; `EventLogError`
