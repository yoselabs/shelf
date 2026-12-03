# mcp-app — changelog

- unreleased: breaking (types only)  ⇒  `ledger()`, `Resource.registration()/tool_meta()/read()`, `tool_result()` `dict[str, Any]` ⇒ `dict[str, object]`
- 0.1.0: new. `supports(surface, capability)` over `ledger.json`; `Resource`, `tool_result`, `csp`, `guard_context`, `guard_payload`; `panel_runtime()` (window.mcpApp: message, updateContext, openLink, saveState, loadState); `probe/` the host-matrix probe (python3 -B probe/server.py).
