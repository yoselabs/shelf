// One server-sent-events stream. Every open (the first and each reconnect) reports `connection(true)` and delivers a synthetic
// {kind: "resync"} message, so the page reloads what it may have missed; an error reports `connection(false)`. Messages are
// JSON. Returns `close()`.
export function liveStream(url, on, connection, { open = (path) => new EventSource(path) } = {}) {
  const stream = open(url);
  stream.addEventListener("open", () => {
    connection(true);
    on({ kind: "resync" });
  });
  stream.addEventListener("error", () => connection(false));
  stream.addEventListener("message", (event) => on(JSON.parse(event.data)));
  return () => stream.close();
}
