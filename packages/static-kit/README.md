# static-kit

**The browser half of a no-build dashboard page.** Plain ES modules with no imports from outside and no build step: a JSON
and event-stream client, a monotonic elapsed clock, a hash route, a cursor follower, a sticky log tail, accessibility helpers
for cards, tabs and modal dialogs, and a duration formatter that follows `timefmt`. They ship as files in this package.

Default view: `static_kit.kit_dir()` is the folder of modules, `static_kit.module_names()` their file names. Serve or copy
them byte for byte (`shelf-vendor` does that for a package's files) and import them from your page code:

```js
import { getJson } from "./kit/http.js";
import { liveStream } from "./kit/stream.js";
import { createElapsedClock } from "./kit/elapsed.js";
import { initHashRoute } from "./kit/hashroute.js";
import { fmtDur } from "./kit/fmt.js";

const board = await getJson("/api/board");                    // HttpError{status, word} on failure
const close = liveStream("/api/events", on, (up) => show(up)); // resync message on every open; close() ends it
const clock = createElapsedClock();                            // clock.receive(sample); clock.elapsed(key)
const route = initHashRoute({ decode, encode, apply });        // route.start(); route.changed(route, replace)
fmtDur(65000);                                                 // "1m05s", same as timefmt.fmt_dur
```

| module | gives |
|---|---|
| `http.js` | `getJson(path, {signal})`, `HttpError` |
| `stream.js` | `liveStream(url, on, connection)` returning `close()`; messages are JSON; each open sends `{kind: "resync"}` |
| `elapsed.js` | `createElapsedClock()`: `receive(sample)`, `elapsed(key)`, `quiet(key)`; sample `{execution, number, elapsed_ms, quiet_ms, frozen}` |
| `hashroute.js` | `initHashRoute({decode, encode, apply})`: `changed`, `start`, `stop`; an invalid hash is replaced by the canonical one |
| `follow.js` | `followCursor({fetchPage, current, onPage, onError, every, cursor})`: `{poll, stop}` |
| `tail.js` | `stickToEnd(box)`: `before()`, `after({dropped})` |
| `a11y.js` | `activateCard`, `initTabList`, `tabBar`, `tabPanel`, `tabState`, `initDialog`, `openDialog`, `closeDialog`, `preserveDialogFocus` |
| `fmt.js` | `fmtDur`, `fmtSpan`, `humanCount` |
| `dom.js`, `words.js` | `$`, `el`; `makeSay(table, families)`, `wordNode` |

The formatter passes `timefmt`'s golden table (`packages/timefmt/tests/golden/fmt_dur.json`) and the `fmt_span` and
`human_count` examples of its feature file: change a format there first, then here.

Opt-ins: a node run of the suites (`node --test packages/static-kit/tests`, also run by `just test` when `node` is installed);
`static-page-check` to lint the page that serves the kit.

## Notes

- `a11y.js` keeps one open dialog at a time (module state: the invoker and the inert background). It sets no classes: pass
  `barClass`, `tabClass` and `wrapClass`.
- The kit never builds markup from data: `el` sets `textContent`.
- Unverified: `a11y.js` dialog and tab-list behaviour in a real DOM (the node tests use fakes for `activateCard` and `tabState` only).
