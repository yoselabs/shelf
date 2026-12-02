# mcp-arg-errors — changelog

AI-facing only: one line per contract-shape change, arrow notation.

## 0.3.0

- code moved to `verbs` (`verbs._wire`, `verbs._arg_errors`); this package re-exports `ArgumentErrorMiddleware`, `ArgumentFault`, `argument_fault`, `STALE_TOOL_LIST_HINT`, `ErrorWire`, `TypedError`, `DETAILS_CHARS`, `envelope_text` unchanged; depends on `verbs` instead of `fastmcp` and `pydantic`; deprecate when a2kay and a2web adopt `verbs`
