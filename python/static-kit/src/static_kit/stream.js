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
