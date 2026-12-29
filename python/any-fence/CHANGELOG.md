# any-fence — changelog

AI-facing only: one line per contract-shape change, arrow notation. No prose, no rationale
(see the ledger for why). Read this before source/README when reconciling a pin
(agent-loop.md WORKFLOW: RECEIVE).

- 0.1.0: new. `Fence(store: Generations)`; `Fence.take(key, actor) -> Claim`; `Fence.offline(key, actor) -> Claim`; `Fence.stale(claim) -> str` ("" may write); `Fence.check(claim) -> None | raises FencedError(why)`; `Generations.read(key) -> int | None`, `.bump(key) -> int`; `SqliteGenerations(conn)` (table `fence(key, gen)`); `connect(path | factory) -> Fence`; `Claim(key, actor, generation, is_offline)`
