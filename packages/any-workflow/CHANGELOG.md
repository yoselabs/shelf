# any-workflow — changelog

AI-facing only: one line per contract-shape change, arrow notation. No prose, no rationale
(see the ledger for why). Read this before source/README when reconciling a pin
(agent-loop.md WORKFLOW: RECEIVE).

- 0.1.0: new. `load(text) -> Workflow` (schema `factory.workflow/2`, unknown key / bad reference → `WorkflowError(where, why)`); `Workflow(name, version, defaults, requires, nodes, digest)` with `digest` = content_digest of the text; `Node`, `Retry(max, goto, feedback, stop_if_same)`, `Defaults`; `compile_plan(workflow) -> Plan(name, version, digest, steps)`, `Step(node, back_to, max_tries)`, `Plan.render()` (dry run); order = dependencies first, declaration order, `final` last; `retry.goto` must be an ancestor; cycles refused.
