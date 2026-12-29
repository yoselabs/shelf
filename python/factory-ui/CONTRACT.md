# factory-ui

Status: **candidate**. Shape: flexible. Protection is not yet earned by a live consumer.

`page_dir()` returns a `Path` to a folder (unpacked once into the temp folder from the gzipped build) whose `index.html` is self-contained (no external script or style). `snapshot_schema()` is the JSON Schema (draft 7) of the server snapshot the page polls; `event_schema()` is that of one line of an agent's event file. Both are generated from the `Snapshot` and `EventLine` types of the UI contract; unknown values are null, never 0.
