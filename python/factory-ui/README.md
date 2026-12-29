# factory-ui

**Stop carrying a TypeScript code base to serve a web page.** The factory's page as one built file, plus the JSON schemas of what the page reads from the local server, so the server can check what it writes.

**Default view:** `page_dir()` is a folder holding the unpacked `index.html` (the package stores it gzipped); `snapshot_schema()` and `event_schema()` return the schemas as dicts.

**Opt-ins:** none; `snapshot_schema()` and `event_schema()` are the only other calls.

```python
from factory_ui import event_schema, page_dir, snapshot_schema

root = page_dir()
```

The page is built from `typescript/factory` with the `ui-*` cubes (`just ui` rebuilds it and fails when the checked-in page or schemas are stale). The schemas come from the TypeScript contract types, so a server that validates against them fails when the page's contract moves.
