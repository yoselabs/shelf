// Two-way sync between `location.hash` and a page's route. The page owns the route shape: `decode(hash) -> route` and
// `encode(route) -> hash`. `changed(route, replace)` writes the hash (push, or replace); the browser's own hash and history
// moves call `apply(route)`. A hash that decodes to a route encoding differently (an invalid one) is replaced by the canonical one.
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
