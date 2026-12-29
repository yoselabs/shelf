# mcp-app

Build MCP Apps (spec 2026-01-26, `ui://`, `text/html;profile=mcp-app`) knowing what each host really allows. Facts are data in `src/mcp_app/ledger.json`; `supports(surface, capability)` reads them (True, False, None = never measured).

## Claude Desktop, Code tab (measured 2026-11-22, Claude 5.11492.5)

| Do | Because |
|---|---|
| Paint from tool-result `_meta` (`tool_result`) | The model sees only `content`; the panel is a repainted snapshot that remounts with state restored |
| Refresh by a new tool call | No panel to server channel: `python/tools/call` fails (IPC not available), `resources/read` fails, fetch, WebSocket, iframe blocked |
| Put local links in chat text | Enforced CSP drops http loopback; `typescript/open-link` to loopback errors, https opens |
| Keep `typescript/update-model-context` under 16000 tokens (`guard_context`) | Hard cap, rejected above |
| `typescript/message` takes `content: [{type:"text",text}]` | A bare string fails |
| Persist state in localStorage | localStorage, sessionStorage, IndexedDB, cookies, BroadcastChannel work; blob workers work |
| Do not use | data workers, forms, `window.open`, clipboard write |

Default view: the Claude Desktop Code tab ledger (`supports`, `Resource`, `tool_result`, `panel_runtime`).
Opt-ins: `csp()` loopback warning is a warning only.

Chat tab: unmeasured. Terminal Claude Code: no apps. Add a surface: measure it there with a hand-run probe (kept in the delegate repo history, bead delegate-vdi), record results in `ledger.json` with host version and date.

## Use

```python
from mcp_app import Resource, tool_result, panel_runtime
res = Resource("ui://app/panel.html", "panel", "<div id=wrapper><div id=root></div></div><script>" + panel_runtime() + "</script>")
# python/tools/list: _meta = res.tool_meta(); resources/list: res.registration(); resources/read: res.read()
# python/tools/call: return tool_result("short text for the model", "<p>first paint</p>")
```

## Probe

