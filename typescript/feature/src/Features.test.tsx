// @vitest-environment jsdom

import { act } from "react";
import { createRoot, type Root } from "react-dom/client";
import { afterEach, beforeEach, expect, test, vi } from "vitest";
import { Features } from "./Features";
import { featuresOf } from "./model";
import { featureCards } from "./sample";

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
});

const press = (label: string) => {
  const found = [...host.querySelectorAll("button")].find((b) => b.textContent?.includes(label));
  if (!found) {
    throw new Error(`no button ${label}`);
  }
  act(() => found.click());
};

test("features are grouped by whether they wait for the owner, review first", () => {
  const said = featuresOf(featureCards);
  expect(said.headline).toBe("1 feature is ready for your review. 2 more need you.");
  expect(said.waiting.map((r) => r.title)).toEqual([
    "Badge for unusually costly runs",
    "Ask-and-wait for stuck runs",
    "Quota wait shown on the floor",
  ]);
  expect(said.waiting[0]?.line).toMatch(/^Ready for your review\./);
  expect(said.waiting[2]).toMatchObject({ tone: "bad", line: "T6 stuck: same gate failure twice", aside: "5 of 8 subtasks merged" });
  expect(said.waiting[1]?.aside).toBe("Not split into subtasks yet");
  expect(said.going.map((r) => r.line)).toEqual([
    "1 subtask is running, 3 waiting",
    "All subtasks are merged. The whole feature is being checked",
  ]);
  expect(said.waiting[0]?.path.map((s) => s.state)).toEqual(["done", "done", "done", "waiting", "todo"]);
  expect(said.merged.every((r) => r.path.every((s) => s.state === "done"))).toBe(true);
  expect(said.waiting[2]?.facts.find((f) => f.id === "cost")?.value).toBe("$6.40 of a $8.00 limit");
});

test("the headline is honest when nothing waits or nothing exists", () => {
  expect(featuresOf([]).headline).toBe("No features yet.");
  const calm = featureCards.filter((c) => c.phase === "checking");
  expect(featuresOf(calm).headline).toBe("No feature needs you.");
  const one = featureCards.filter((c) => c.phase === "shaping");
  expect(featuresOf(one).headline).toBe("1 needs you.");
});

test("a feature unfolds to its subtasks and facts, and only a ready one offers the review", () => {
  const onReview = vi.fn();
  const tasks = {
    "F-20261231-e5f6": [
      { key: "T6", title: "Show the wait", state: "parked" as const, serves: [] },
      { key: "T1", title: "Old", state: "merged" as const, serves: [] },
    ],
  };
  act(() => root.render(<Features cards={featureCards} tasks={tasks} state="ready" onReview={onReview} />));
  expect(host.textContent).toContain("Waiting for you");
  expect(host.textContent).toContain("You merge");
  press("Quota wait shown on the floor");
  expect(host.textContent).toContain("Show the wait: Stuck");
  expect(host.textContent).not.toContain("Old: ");
  expect([...host.querySelectorAll("button")].filter((b) => b.textContent === "Review the feature")).toHaveLength(0);
  press("Badge for unusually costly runs");
  press("Review the feature");
  expect(onReview).toHaveBeenCalledWith("F-20261231-a1b2");
});

test("loading and failure say so instead of showing an empty list", () => {
  act(() => root.render(<Features cards={[]} state="loading" onReview={vi.fn()} />));
  expect(host.textContent).toContain("Loading features.");
  act(() => root.render(<Features cards={[]} state="failed" onReview={vi.fn()} />));
  expect(host.textContent).toContain("The factory did not send its features.");
});
