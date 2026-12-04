// Poll a cursor-paged source. One request is in flight at a time; `current()` says whether the page still wants this follower, so
// a stale one never updates another selection; the cursor moves to `page.cursor` when the page has one. `fetchPage(cursor)`
// resolves to a page, `onPage(page)` takes it, `onError(error)` hears a failed poll. `every` is the interval in ms (0: poll only
// when asked). Returns `{poll, stop}`: `poll()` retries now, `stop()` ends the follower for good.
export function followCursor({ fetchPage, current, onPage, onError, every = 0, cursor }) {
  let active = true;
  let busy = false;
  const wanted = () => active && current();
  async function poll() {
    if (busy || !wanted()) return;
    busy = true;
    try {
      const page = await fetchPage(cursor);
      if (!wanted()) return;
      cursor = page.cursor ?? cursor;
      onPage(page);
    } catch (error) {
      if (wanted()) onError(error);
    } finally {
      busy = false;
    }
  }
  const timer = every > 0 ? setInterval(poll, every) : null;
  return {
    poll,
    stop() {
      active = false;
      clearInterval(timer);
    },
  };
}
