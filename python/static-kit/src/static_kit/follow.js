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
