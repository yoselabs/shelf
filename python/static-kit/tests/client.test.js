import assert from "node:assert/strict";
import test from "node:test";
import { followCursor } from "../src/static_kit/follow.js";
import { initHashRoute } from "../src/static_kit/hashroute.js";
import { getJson, HttpError } from "../src/static_kit/http.js";
import { liveStream } from "../src/static_kit/stream.js";
import { stickToEnd } from "../src/static_kit/tail.js";
import { makeSay } from "../src/static_kit/words.js";

const reply = (status, body) => async () => ({ ok: status < 400, status, json: async () => body });

test("getJson returns the body, or throws an HttpError with status and the server's word", async () => {
  assert.deepEqual(await getJson("/a", { fetchImpl: reply(200, { x: 1 }) }), { x: 1 });
  await assert.rejects(
    getJson("/a", { fetchImpl: reply(503, { error: "unavailable" }) }),
    (e) => e instanceof HttpError && e.status === 503 && e.word === "unavailable",
  );
  await assert.rejects(
    getJson("/a", {
      fetchImpl: async () => ({
        ok: false,
        status: 500,
        json: async () => {
          throw new Error("no json");
        },
      }),
    }),
    (e) => e.message === "/a: 500" && e.word === undefined,
  );
});

test("liveStream resyncs on every open, reports the connection, parses messages and closes", () => {
  const listeners = {};
  let closed = false;
  const fake = {
    addEventListener: (name, fn) => {
      listeners[name] = fn;
    },
    close: () => {
      closed = true;
    },
  };
  const seen = [];
  const state = [];
  const close = liveStream(
    "/events",
    (m) => seen.push(m),
    (up) => state.push(up),
    { open: () => fake },
  );
  listeners.open();
  listeners.message({ data: '{"kind":"task","id":"t1"}' });
  listeners.error();
  listeners.open();
  assert.deepEqual(seen, [{ kind: "resync" }, { kind: "task", id: "t1" }, { kind: "resync" }]);
  assert.deepEqual(state, [true, false, true]);
  close();
  assert.equal(closed, true);
});

test("followCursor keeps one request in flight, moves the cursor and drops a stale follower's page", async () => {
  const asked = [];
  const pages = [];
  const errors = [];
  let wanted = true;
  let release;
  const follower = followCursor({
    cursor: "0:0",
    current: () => wanted,
    fetchPage: (cursor) => {
      asked.push(cursor);
      return new Promise((resolve) => {
        release = resolve;
      });
    },
    onPage: (p) => pages.push(p),
    onError: (e) => errors.push(e),
  });
  const first = follower.poll();
  await follower.poll();
  assert.deepEqual(asked, ["0:0"]);
  release({ cursor: "1:2", events: [1] });
  await first;
  assert.deepEqual(pages, [{ cursor: "1:2", events: [1] }]);
  const second = follower.poll();
  wanted = false;
  release({ cursor: "9:9" });
  await second;
  assert.equal(pages.length, 1);
  wanted = true;
  const third = follower.poll();
  assert.deepEqual(asked, ["0:0", "1:2", "1:2"]);
  release({ events: [] });
  await third;
  follower.stop();
  await follower.poll();
  assert.equal(asked.length, 3);
  const failing = followCursor({
    current: () => true,
    fetchPage: async () => {
      throw new Error("down");
    },
    onPage() {},
    onError: (e) => errors.push(e.message),
  });
  await failing.poll();
  assert.deepEqual(errors, ["down"]);
});

test("hash route pushes, replaces an invalid hash and ignores its own writes", () => {
  const listeners = {};
  const calls = [];
  const browser = {
    location: { hash: "#bogus", pathname: "/p", search: "?q=1" },
    history: {
      pushState: (...a) => {
        calls.push(["push", a[2]]);
        browser.location.hash = a[2].split("#")[1] ? `#${a[2].split("#")[1]}` : "";
      },
      replaceState: (...a) => {
        calls.push(["replace", a[2]]);
        browser.location.hash = a[2].split("#")[1] ? `#${a[2].split("#")[1]}` : "";
      },
    },
    addEventListener: (name, fn) => {
      listeners[name] = fn;
    },
    removeEventListener: (name) => {
      delete listeners[name];
    },
  };
  const applied = [];
  const route = initHashRoute({
    browser,
    decode: (hash) => (hash === "#a" ? { id: "a" } : { id: null }),
    encode: (r) => (r.id ? `#${r.id}` : ""),
    apply: (r) => applied.push(r),
  });
  route.start();
  assert.deepEqual(applied, [{ id: null }]);
  assert.deepEqual(calls, [["replace", "/p?q=1"]]);
  route.changed({ id: "a" });
  assert.deepEqual(calls.at(-1), ["push", "/p?q=1#a"]);
  listeners.hashchange();
  assert.equal(applied.length, 1);
  route.stop();
  assert.deepEqual(listeners, {});
});

test("stickToEnd follows only a reader at the end, and keeps the view when the top drops", () => {
  const box = { scrollHeight: 100, scrollTop: 60, clientHeight: 40 };
  const tail = stickToEnd(box);
  tail.before();
  box.scrollHeight = 120;
  tail.after();
  assert.equal(box.scrollTop, 120);
  box.scrollTop = 10;
  tail.before();
  box.scrollHeight = 110;
  tail.after({ dropped: true });
  assert.equal(box.scrollTop, 0);
});

test("makeSay gives words, family words, or the code itself", () => {
  const say = makeSay({ held: "On hold" }, [["hold_", "On hold: "]]);
  assert.equal(say("held"), "On hold");
  assert.equal(say("hold_review"), "On hold: review");
  assert.equal(say("hold_"), "hold_");
  assert.equal(say("unknown"), "unknown");
  assert.equal(say(7), 7);
});
