// @vitest-environment jsdom

import { stage } from "@shelf/ui-kit/testing";
import { reviewFixture } from "@shelf/ui-review/sample";
import { act, useState } from "react";
import { afterEach, expect, test, vi } from "vitest";
import { SampleBanner, Unreachable, useSnapshot } from "./connection";
import { type Features, FeaturesTab, untilApproved, useFeatures } from "./features";
import { featureList, sendIntent, sendNewTask } from "./live";

const dom = stage();
afterEach(() => vi.unstubAllGlobals());

const render = (node: React.ReactNode) => act(() => dom.root.render(node));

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
  expect(dom.host.textContent).toContain("cannot be reached");
  expect(dom.host.textContent).toContain("?demo");
  render(<Unreachable conn="loading" />);
  expect(dom.host.textContent).toContain("Connecting");
  expect(dom.host.textContent).not.toContain("?demo");
});

test("the sample banner is visible", () => {
  render(<SampleBanner />);
  expect(dom.host.textContent).toContain("Sample data");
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
  await dom.settle();
  expect(seen[0]).toBe("loading");
  expect(seen.at(-1)).toBe("down");
});

function Source({ demo }: { demo: "demo" | "factory" }) {
  const f = useFeatures(demo);
  return <p>{`${f.source}:${f.cards.length}`}</p>;
}

test("features: demo is sample, a failed server is down with no cards, a good one is live", async () => {
  render(<Source key="a" demo="demo" />);
  expect(dom.host.textContent).toMatch(/^sample:\d+/);
  vi.stubGlobal("fetch", serve({}));
  render(<Source key="b" demo="factory" />);
  await dom.settle();
  expect(dom.host.textContent).toBe("down:0");
  vi.stubGlobal("fetch", serve({ "api/features": [reviewFixture] }));
  render(<Source key="c" demo="factory" />);
  await dom.settle();
  expect(dom.host.textContent).toBe("live:1");
});

const sample = (): Features => ({
  source: "sample",
  cards: [{ id: "F-1", title: "x", phase: "review", tasks: { total: 1, merged: 1, running: 0, stuck: 0, waiting: 0 }, cost: null }],
});
const click = (el: Element | null | undefined) => act(() => (el as HTMLElement).click());
const button = (text: string) => [...dom.host.querySelectorAll("button")].find((b) => b.textContent?.startsWith(text));
const openReview = () => {
  click(dom.host.querySelector(".k-item-head"));
  click(button("Review the feature"));
};

test("the notice for a missing feature list says nothing real is shown", () => {
  render(
    <FeaturesTab
      view="features"
      features={{ source: "down", cards: [] }}
      id={undefined}
      onOpen={() => undefined}
      onBack={() => undefined}
    />,
  );
  expect(dom.host.textContent).toContain("Nothing real");
  render(
    <FeaturesTab view="review" features={{ source: "loading", cards: [] }} id="F-1" onOpen={() => undefined} onBack={() => undefined} />,
  );
  expect(dom.host.textContent).toContain("Loading the feature");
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
  await dom.settle();
  expect(seen.at(-1)).toBe("live");
  dom.render(null);
  expect(close).toHaveBeenCalled();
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

function Live() {
  const [view, setView] = useState<"features" | "review">("features");
  const card = {
    id: reviewFixture.id,
    title: "x",
    phase: "review" as const,
    tasks: { total: 1, merged: 1, running: 0, stuck: 0, waiting: 0 },
    cost: null,
  };
  return (
    <FeaturesTab
      view={view}
      features={{ source: "live", cards: [card] }}
      id={view === "review" ? card.id : undefined}
      onOpen={() => setView("review")}
      onBack={() => setView("features")}
    />
  );
}

const UNPROVEN = "A run with fewer than five runs of history never gets a badge.";
const waive = (why: string) => {
  dom.press(UNPROVEN);
  dom.press("Accept it without proof");
  dom.write(why);
  dom.press("Continue");
  dom.press("Accept without proof");
};
const comment = (text: string) => {
  dom.press(UNPROVEN);
  dom.press("Comment");
  dom.write(text);
  dom.press("Keep this comment");
};
const posted = (fetchMock: ReturnType<typeof serve>) =>
  fetchMock.mock.calls
    .filter(([u]) => u === "api/intents")
    .map(([, i]) => i as unknown as { body: string; headers: Record<string, string> });

test("the list opens the review, and a waiver on the sample changes the page and says nothing was sent", async () => {
  const goto = vi.fn();
  const tab = (view: "features" | "review") => (
    <FeaturesTab view={view} features={sample()} id={undefined} onOpen={() => goto("review")} onBack={() => goto("features")} />
  );
  render(tab("features"));
  openReview();
  expect(goto).toHaveBeenCalledWith("review");
  render(tab("review"));
  expect(dom.host.querySelector("h1")?.textContent).toContain("You cannot accept this feature yet.");
  waive("checked by hand");
  await dom.settle();
  expect(dom.host.textContent).toContain("You accepted it without proof: checked by hand");
  expect(dom.host.querySelector("h1")?.textContent).toContain("The proof of 1 promise is older than the code.");
  dom.press("All features");
  expect(goto).toHaveBeenLastCalledWith("features");
});

test("a live waiver is posted with the session token and the page is read again", async () => {
  const fetchMock = serve({ "api/features/": reviewFixture, "api/session": { token: "t0k" }, "api/intents": {} });
  vi.stubGlobal("fetch", fetchMock);
  render(<Live />);
  openReview();
  await dom.settle();
  waive("no history to test");
  await dom.settle();
  const post = posted(fetchMock)[0];
  expect(JSON.parse(post?.body ?? "{}")).toEqual({
    kind: "waive",
    feature: reviewFixture.id,
    tip: reviewFixture.tip,
    point: "A4",
    text: "no history to test",
  });
  expect(post?.headers["X-Yose-Token"]).toBe("t0k");
  expect(dom.host.textContent).toContain("Sent to the factory: your decision");
  expect(fetchMock.mock.calls.filter(([u]) => u === `api/features/${reviewFixture.id}`)).toHaveLength(2);
});

test("a refused intent says so beside the button instead of pretending", async () => {
  vi.stubGlobal("fetch", serve({ "api/features/": reviewFixture, "api/session": { token: "t" } }));
  render(<Live />);
  openReview();
  await dom.settle();
  waive("x");
  await dom.settle();
  expect(dom.host.textContent).toContain("Not sent: your decision");
});

test("a page the factory will not take requests from shows the factory's own words", async () => {
  const refuse = () =>
    Promise.resolve({ ok: false, status: 403, text: () => Promise.resolve("Open this page on localhost or over https.") });
  const routes = serve({ "api/features/": reviewFixture });
  vi.stubGlobal(
    "fetch",
    vi.fn((url: string, init?: RequestInit) => (url === "api/session" ? refuse() : routes(url, init))),
  );
  render(<Live />);
  openReview();
  await dom.settle();
  waive("x");
  await dom.settle();
  expect(dom.host.textContent).toContain("Open this page on localhost or over https.");
  expect(await sendIntent({ run: "r", kind: "stop" })).toBe("Open this page on localhost or over https.");
  expect((await sendNewTask("x")).note).toBe("Open this page on localhost or over https.");
});

test("send back posts the kept comments as one intent with words an agent can read", async () => {
  const fetchMock = serve({ "api/features/": reviewFixture, "api/session": { token: "t" }, "api/intents": {} });
  vi.stubGlobal("fetch", fetchMock);
  render(<Live />);
  openReview();
  await dom.settle();
  comment("colour is wrong");
  expect(dom.host.textContent).toContain(`About: ${UNPROVEN}`);
  dom.press("Send back with 1 comment");
  dom.press("Send it back");
  await dom.settle();
  expect(posted(fetchMock).map((p) => JSON.parse(p.body))).toEqual([
    {
      kind: "send_back",
      feature: reviewFixture.id,
      tip: reviewFixture.tip,
      comments: [{ type: "change", text: "colour is wrong", layer: "1", ref: "A4" }],
    },
  ]);
  expect(dom.host.querySelector("h1")?.textContent).toContain("You sent this feature back with 1 comment.");
});

test("a feature that changed since it was opened says so, keeps the comment, and loads the new version", async () => {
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
  render(<Live />);
  openReview();
  await dom.settle();
  comment("colour is wrong");
  dom.press("Send back with 1 comment");
  dom.press("Send it back");
  await dom.settle();
  expect(dom.host.textContent).toContain("This feature changed since you opened it.");
  expect(dom.host.textContent).toContain("The feature changed. Nothing was applied.");
  dom.press("Load the new version");
  await dom.settle();
  expect(dom.host.textContent).not.toContain("This feature changed since you opened it.");
  expect(dom.host.textContent).toContain("colour is wrong");
  expect(loads).toBe(3);
});

test("a feature that cannot be loaded says so", async () => {
  vi.stubGlobal("fetch", serve({}));
  render(<Live />);
  openReview();
  await dom.settle();
  expect(dom.host.textContent).toContain("That feature could not be loaded.");
});

test("the feature list is read as a bare list or with a refreshing mark, and anything else is refused", () => {
  expect(featureList([reviewFixture])).toEqual({ features: [reviewFixture], refreshing: false });
  expect(featureList({ features: [reviewFixture], refreshing: true })).toEqual({ features: [reviewFixture], refreshing: true });
  expect(featureList({ features: [] })).toEqual({ features: [], refreshing: false });
  expect(() => featureList({ nothing: 1 })).toThrow("not a list");
  expect(() => featureList(null)).toThrow("not a list");
});
