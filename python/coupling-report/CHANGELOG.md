# coupling-report — changelog

AI-facing only: one line per contract-shape change, arrow notation. No prose, no rationale
(see the ledger for why). Read this before source/README when reconciling a pin
(agent-loop.md WORKFLOW: RECEIVE).

- Unreleased: typing declarations ⇒ Python 3.12 annotations; generic subscriptions, call arguments and results unchanged.

- 0.3.0: additive  ⇒  `slice_contracts(root, package, config_text, *, source="src", max_depth=2) -> str` (one `protected` contract per folder in a managed region; keeps existing `ignore_imports`); `exception_lists(config_text)`, `check_ceiling(config_text, approved)`, `check_strict(config_text)` (exceptions only shrink, unmatched-ignore = error); depends on `managed-region>=0.2,<1`
- 0.2.0: breaking (types only)  ⇒  `build_report()` `dict[str, Any]` ⇒ `Report`; `ANTIPATTERNS` `tuple[dict[str, Any], ...]` ⇒ `tuple[Antipattern, ...]`; `render_markdown(report: dict[str, Any])` ⇒ `(report: Report)`
- 0.1.0: new. `build_report(roots, packages=None, tests=None) -> dict` (schema_version 1: totals, module_cycles, folder_cycles, hubs, prefix_groups, composition_roots, contracts; every section `basis: "static"`); `render_markdown(report) -> str`; `ANTIPATTERNS` (id, detector, threshold, remedy, seen_in); `THRESHOLDS`; CLI `coupling-report report ROOT... [--package A,B] [--tests DIR] [--out DIR]`, `coupling-report report-json ROOT...`, `coupling-report catalog`
