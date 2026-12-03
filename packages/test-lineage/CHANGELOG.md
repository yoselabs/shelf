# test-lineage — changelog

AI-facing only: one line per contract-shape change, arrow notation. No prose, no rationale
(see the ledger for why). Read this before source/README when reconciling a pin
(agent-loop.md WORKFLOW: RECEIVE).

- unreleased: breaking (types only)  ⇒  `Shape.asdict()` `dict[str, Any]` ⇒ `dict[str, object]`
- 0.1.0: new. `functions(text) -> {qual: Shape}`; `Shape(qual, line, end, cc, branches, stmts, fanout, io, src_hash)`; `bodies_of_tests(root, tests, src, packages) -> {test_id: Body}`; `act_target(body, fns) -> key | None`; `rank(root, tests="tests", src="src", packages=None) -> list[Ranked]`; `change_report(root, *, base=None, head=None, src="src", tests="tests", packages=None) -> Report`; CLI `test-lineage rank ROOT`, `test-lineage change ROOT [--base REF] [--head REF]`, `test-lineage gate ROOT` (exit 1 on a flag); no merge-base and no base: empty Report(base="none")
