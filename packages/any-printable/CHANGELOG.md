# any-printable — changelog

AI-facing only: one line per contract-shape change, arrow notation. No prose, no rationale
(see the ledger for why). Read this before source/README when reconciling a pin
(agent-loop.md WORKFLOW: RECEIVE).

- 0.1.0: new. `check(text) -> Unprintable | None`; `Unprintable(index, char, category)`
- 0.1.0: `one_line(text, cap=300) -> str`; `block(text, line=2000, total=20000, indent=20) -> str`; `title_line(text, cap, tail="") -> str`
