export function initHashRoute({ decode, encode, apply, browser = window }) {
  let seen;
  const changed = (route, replace = false) => {
    const hash = encode(route);
    if (browser.location.hash !== hash) {
      browser.history[replace ? "replaceState" : "pushState"](null, "", `${browser.location.pathname}${browser.location.search}${hash}`);
    }
    seen = browser.location.hash;
  };
  const restore = () => {
    if (seen === browser.location.hash) return;
    seen = browser.location.hash;
    const route = decode(seen);
    apply(route);
    if (encode(route) !== seen) changed(route, true);
  };
  return {
    changed,
    start() {
      browser.addEventListener("hashchange", restore);
      browser.addEventListener("popstate", restore);
      restore();
    },
    stop() {
      browser.removeEventListener("hashchange", restore);
      browser.removeEventListener("popstate", restore);
    },
  };
}
