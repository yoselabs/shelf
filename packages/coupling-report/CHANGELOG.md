# coupling-report — changelog

AI-facing only: one line per contract-shape change, arrow notation. No prose, no rationale
(see the ledger for why). Read this before source/README when reconciling a pin
(agent-loop.md WORKFLOW: RECEIVE).

- unreleased: breaking (types only)  ⇒  `build_report()` `dict[str, Any]` ⇒ `Report`; `ANTIPATTERNS` `tuple[dict[str, Any], ...]` ⇒ `tuple[Antipattern, ...]`; `render_markdown(report: dict[str, Any])` ⇒ `(report: Report)`
- 0.1.0: new. `build_report(roots, packages=None, tests=None) -> dict` (schema_version 1: totals, module_cycles, folder_cycles, hubs, prefix_groups, composition_roots, contracts; every section `basis: "static"`); `render_markdown(report) -> str`; `ANTIPATTERNS` (id, detector, threshold, remedy, seen_in); `THRESHOLDS`; CLI `coupling-report report ROOT... [--package A,B] [--tests DIR] [--out DIR]`, `coupling-report report-json ROOT...`, `coupling-report catalog`
