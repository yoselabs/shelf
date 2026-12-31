# any-ticket-loop: changelog

AI-facing only: one line per contract-shape change, arrow notation.

## 0.1.0

- first release: `Loop(tracker, dispatch, runner, store, Config).tick()`, `status()`, `drain()`, `stop_all()`; `TicketRunner` (`launch`, `poll`, `stop`), `Landing`, `Store` (`JsonStore`, `MemoryStore`), outcomes `Running | Done | Failed | Quota | Gone`; `any_ticket_loop.testing` ⇒ `FakeRunner`, `FakeLanding`

## Releases
