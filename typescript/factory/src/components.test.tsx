// @vitest-environment jsdom

import { reviewFixture } from "@shelf/ui-review/sample";
import { act, useState } from "react";
import { createRoot, type Root } from "react-dom/client";
import { afterEach, beforeEach, expect, test, vi } from "vitest";
import { SampleBanner, Unreachable, useSnapshot } from "./connection";
import { type Features, FeaturesTab, keepingComments, untilApproved, useFeatures } from "./features";

Object.assign(globalThis, { IS_REACT_ACT_ENVIRONMENT: true });

let host: HTMLElement;
let root: Root;
beforeEach(() => {
  host = document.createElement("div");
  document.body.append(host);
  root = createRoot(host);
});
afterEach(() => {
  act(() => root.unmount());
  host.remove();
  vi.unstubAllGlobals();
});

const render = (node: React.ReactNode) => act(() => root.render(node));
const flush = () =>
  act(async () => {
    for (let tick = 0; tick < 20; tick++) {
      await Promise.resolve();
    }
  });

const json = (body: unknown) => Promise.resolve({ ok: true, status: 200, json: () => Promise.resolve(body) });
const failure = () => Promise.resolve({ ok: false, status: 500, json: () => Promise.resolve({}) });
const serve = (routes: Record<string, unknown>) =>
  vi.fn((...args: [string, RequestInit?]) => {
    const url = args[0];
    const hit = Object.entries(routes).find(([k]) => url.startsWith(k));
    return hit ? json(hit[1]) : failure();
  });

test("the unreachable notice says what happened, and how to ask for sample data", () => {
  render(<Unreachable conn="down" />);
  expect(host.textContent).toContain("cannot be reached");
  expect(host.textContent).toContain("?demo");
  render(<Unreachable conn="loading" />);
  expect(host.textContent).toContain("Connecting");
  expect(host.textContent).not.toContain("?demo");
});

test("the sample banner is visible", () => {
  render(<SampleBanner />);
  expect(host.textContent).toContain("Sample data");
});

function Probe({ onConn }: { onConn: (c: string) => void }) {
  const [, conn] = useSnapshot();
  onConn(conn);
  return null;
}

test("a server that does not answer leaves the connection down, never live", async () => {
  vi.stubGlobal("fetch", serve({}));
  const seen: string[] = [];
  render(<Probe onConn={(c) => seen.push(c)} />);
  await flush();
  expect(seen[0]).toBe("loading");
  expect(seen.at(-1)).toBe("down");
});

function Source({ demo }: { demo: "demo" | "factory" }) {
  const f = useFeatures(demo);
  return <p>{`${f.source}:${f.cards.length}`}</p>;
}

test("features: demo is sample, a failed server is down with no cards, a good one is live", async () => {
  render(<Source key="a" demo="demo" />);
  expect(host.textContent).toMatch(/^sample:\d+/);
  vi.stubGlobal("fetch", serve({}));
  render(<Source key="b" demo="factory" />);
  await flush();
  expect(host.textContent).toBe("down:0");
  vi.stubGlobal("fetch", serve({ "api/features": [reviewFixture] }));
  render(<Source key="c" demo="factory" />);
  await flush();
  expect(host.textContent).toBe("live:1");
});

const sample = (): Features => ({
  source: "sample",
  cards: [{ id: "F-1", title: "x", phase: "review", tasks: { total: 1, merged: 1, running: 0, stuck: 0, waiting: 0 }, cost: null }],
});
const click = (el: Element | null | undefined) => act(() => (el as HTMLElement).click());
const button = (text: string) => [...host.querySelectorAll("button")].find((b) => b.textContent?.startsWith(text));

test("the board opens the review page, and a waiver on the sample records nothing real", () => {
  const toasts: string[] = [];
  const goto = vi.fn();
  const tab = (view: "features" | "review") => (
    <FeaturesTab view={view} features={sample()} goto={(v) => goto(v)} notify={(t) => toasts.push(t)} />
  );
  render(tab("features"));
  click(host.querySelector(".yfb-card"));
  expect(goto).toHaveBeenCalledWith("review");
  render(tab("review"));
  expect(host.querySelector(".rv h1")?.textContent).toBe(reviewFixture.title);
  click(button("Waive this promise"));
  const ta = host.querySelector<HTMLTextAreaElement>(".rv-compose textarea");
  act(() => {
    if (ta) {
      ta.value = "checked by hand";
      ta.dispatchEvent(new Event("input", { bubbles: true }));
    }
  });
  click(button("Waive"));
  expect(toasts.at(-1)).toContain("Recorded");
  expect(host.textContent).toContain("You waived");
});

function Live({ notify }: { notify: (t: string) => void }) {
  const [view, setView] = useState<"features" | "review">("features");
  const card = {
    id: reviewFixture.id,
    title: "x",
    phase: "review" as const,
    tasks: { total: 1, merged: 1, running: 0, stuck: 0, waiting: 0 },
    cost: null,
  };
  return <FeaturesTab view={view} features={{ source: "live", cards: [card] }} goto={() => setView("review")} notify={notify} />;
}

test("a live feature loads from the server and a waiver is posted with the session token", async () => {
  const fetchMock = serve({ "api/features/": reviewFixture, "api/session": { token: "t0k" }, "api/intents": {} });
  vi.stubGlobal("fetch", fetchMock);
  const toasts: string[] = [];
  render(<Live notify={(t) => toasts.push(t)} />);
  click(host.querySelector(".yfb-card"));
  await flush();
  expect(host.querySelector(".rv h1")?.textContent).toBe(reviewFixture.title);
  click(button("Waive this promise"));
  const ta = host.querySelector<HTMLTextAreaElement>(".rv-compose textarea");
  act(() => {
    if (ta) {
      ta.value = "no history to test";
      ta.dispatchEvent(new Event("input", { bubbles: true }));
    }
  });
  click(button("Waive"));
  await flush();
  const post = fetchMock.mock.calls.find(([u]) => u === "api/intents")?.[1] as unknown as { body: string; headers: Record<string, string> };
  expect(JSON.parse(post.body)).toMatchObject({
    kind: "waive",
    feature: reviewFixture.id,
    tip: reviewFixture.tip,
    text: "no history to test",
  });
  expect(post.headers["X-Yose-Token"]).toBe("t0k");
  expect(toasts.at(-1)).toBe("Sent.");
});

test("a refused intent says so instead of pretending", async () => {
  const fetchMock = serve({ "api/features/": reviewFixture, "api/session": { token: "t" } });
  vi.stubGlobal("fetch", fetchMock);
  const toasts: string[] = [];
  render(<Live notify={(t) => toasts.push(t)} />);
  click(host.querySelector(".yfb-card"));
  await flush();
  click(button("Waive this promise"));
  const ta = host.querySelector<HTMLTextAreaElement>(".rv-compose textarea");
  act(() => {
    if (ta) {
      ta.value = "x";
      ta.dispatchEvent(new Event("input", { bubbles: true }));
    }
  });
  click(button("Waive"));
  await flush();
  expect(toasts.at(-1)).toContain("Not sent");
});

test("the notice for a missing feature list says nothing real is shown", () => {
  render(<FeaturesTab view="features" features={{ source: "down", cards: [] }} goto={() => undefined} notify={() => undefined} />);
  expect(host.textContent).toContain("nothing real");
  render(<FeaturesTab view="review" features={{ source: "loading", cards: [] }} goto={() => undefined} notify={() => undefined} />);
  expect(host.textContent).toContain("Loading");
});

test("a snapshot from the server makes the connection live and subscribes to updates", async () => {
  const close = vi.fn();
  class FakeSource {
    addEventListener = vi.fn();
    close = close;
  }
  vi.stubGlobal("EventSource", FakeSource);
  vi.stubGlobal("fetch", serve({ "api/state": { cards: [], slots: [] } }));
  const seen: string[] = [];
  render(<Probe onConn={(c) => seen.push(c)} />);
  await flush();
  expect(seen.at(-1)).toBe("live");
  act(() => root.unmount());
  expect(close).toHaveBeenCalled();
  root = createRoot(host);
});

test("send back posts the comments as one intent, and says when it was refused", async () => {
  const fetchMock = serve({ "api/features/": reviewFixture, "api/session": { token: "t" }, "api/intents": {} });
  vi.stubGlobal("fetch", fetchMock);
  const toasts: string[] = [];
  render(<Live notify={(t) => toasts.push(t)} />);
  click(host.querySelector(".yfb-card"));
  await flush();
  click([...host.querySelectorAll("button")].find((b) => b.textContent === "Comment"));
  const ta = host.querySelector<HTMLTextAreaElement>(".rv-compose textarea");
  act(() => {
    if (ta) {
      ta.value = "colour is wrong";
      ta.dispatchEvent(new Event("input", { bubbles: true }));
    }
  });
  click(button("Add comment"));
  click(button("Send back"));
  await flush();
  const sent = fetchMock.mock.calls
    .filter(([u]) => u === "api/intents")
    .map(([, i]) => JSON.parse((i as unknown as { body: string }).body));
  expect(sent).toEqual([
    {
      kind: "send_back",
      feature: reviewFixture.id,
      tip: reviewFixture.tip,
      comments: [{ type: "fix", text: "colour is wrong", layer: "1", ref: expect.any(String) }],
    },
  ]);
  expect(toasts.at(-1)).toBe("Sent back.");
});

test("a new toast function does not reload the page and lose a comment being typed", async () => {
  const fetchMock = serve({ "api/features/": reviewFixture });
  vi.stubGlobal("fetch", fetchMock);
  render(<Live notify={() => undefined} />);
  click(host.querySelector(".yfb-card"));
  await flush();
  click([...host.querySelectorAll("button")].find((b) => b.textContent === "Comment"));
  render(<Live notify={() => undefined} />);
  await flush();
  expect(host.querySelector(".rv-compose")).not.toBeNull();
  expect(fetchMock.mock.calls.filter(([u]) => u === `api/features/${reviewFixture.id}`)).toHaveLength(1);
});

test("after an accept the page asks again until the feature shows as approved", async () => {
  const open = structuredClone(reviewFixture);
  const done = { ...open, approved: true, merge_help: ["x", "  git push a"] };
  const views = [open, open, done];
  const load = vi.fn(() => Promise.resolve(views.shift() ?? done));
  const wait = vi.fn(() => Promise.resolve());
  expect((await untilApproved(load, wait)).approved).toBe(true);
  expect(load).toHaveBeenCalledTimes(3);
  expect(wait).toHaveBeenCalledTimes(2);
});

test("asking stops after the last try even if the feature never shows as approved", async () => {
  const load = vi.fn(() => Promise.resolve(structuredClone(reviewFixture)));
  const result = await untilApproved(load, () => Promise.resolve(), 3);
  expect(result.approved).toBeUndefined();
  expect(load).toHaveBeenCalledTimes(3);
});

test("a feature that changed since it was opened is said so, kept comments survive, and the new version loads", async () => {
  const later = { ...structuredClone(reviewFixture), tip: "later1" };
  let loads = 0;
  const refused = () => Promise.resolve({ ok: false, status: 409, json: () => Promise.resolve({ error: "the feature changed" }) });
  const fetchMock = vi.fn((...args: [string, RequestInit?]) => {
    if (args[0] === "api/session") {
      return json({ token: "t" });
    }
    if (args[0] === "api/intents") {
      return refused();
    }
    if (args[0].startsWith("api/features/")) {
      loads += 1;
      return json(loads === 1 ? reviewFixture : later);
    }
    return failure();
  });
  vi.stubGlobal("fetch", fetchMock);
  const toasts: string[] = [];
  render(<Live notify={(t) => toasts.push(t)} />);
  click(host.querySelector(".yfb-card"));
  await flush();
  click([...host.querySelectorAll("button")].find((b) => b.textContent === "Comment"));
  const ta = host.querySelector<HTMLTextAreaElement>(".rv-compose textarea");
  act(() => {
    if (ta) {
      ta.value = "colour is wrong";
      ta.dispatchEvent(new Event("input", { bubbles: true }));
    }
  });
  click(button("Add comment"));
  click(button("Send back"));
  await flush();
  expect(host.querySelector(".review-changed")?.textContent).toContain("This feature changed since you opened it");
  expect(toasts.some((t) => t.startsWith("Not sent"))).toBe(false);
  click(button("Load the new version"));
  await flush();
  expect(host.querySelector(".review-changed")).toBeNull();
  expect(host.textContent).toContain("colour is wrong");
  expect(loads).toBe(2);
});

test("a comment already on the server is not added twice when the new version loads", () => {
  const shown = structuredClone(reviewFixture);
  const fresh = structuredClone(reviewFixture);
  const c = { id: "c1", anchor: { layer: 1 as const, ref: "A1" }, type: "fix" as const, text: "t", at: 1 };
  shown.review = { comments: [c], waivers: [] };
  fresh.review = { comments: [c], waivers: [] };
  expect(keepingComments(fresh, shown).review?.comments).toHaveLength(1);
  expect(keepingComments(fresh, { ...shown, review: { comments: [{ ...c, id: "c2" }], waivers: [] } }).review?.comments).toHaveLength(2);
});
