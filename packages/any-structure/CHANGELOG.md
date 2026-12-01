# any-structure — changelog

AI-facing only: one line per contract-shape change, arrow notation. No prose, no rationale
(see the ledger for why). Read this before source/README when reconciling a pin
(agent-loop.md WORKFLOW: RECEIVE).

- 0.1.0: new. `build_report(roots, packages=None, tests=None) -> dict` (schema_version 1: totals, module_cycles, folder_cycles, hubs, prefix_groups, composition_roots, contracts; every section `basis: "static"`); `render_markdown(report) -> str`; `ANTIPATTERNS` (id, detector, threshold, remedy, seen_in); `THRESHOLDS`; CLI `any-structure report ROOT... [--package A,B] [--tests DIR] [--out DIR]`, `any-structure report-json ROOT...`, `any-structure catalog`
