// @vitest-environment jsdom

import { stage } from "@shelf/ui-kit/testing";
import { act } from "react";
import { expect, test, vi } from "vitest";
import { Features } from "./Features";
import { featuresOf } from "./model";
import { featureCards } from "./sample";

const dom = stage();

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
      { key: "F-20261231-e5f6/T6", title: "Show the wait", state: "parked" as const, serves: [] },
      { key: "T1", title: "Old", state: "merged" as const, serves: [] },
    ],
  };
  act(() => dom.root.render(<Features cards={featureCards} tasks={tasks} state="ready" onReview={onReview} />));
  expect(dom.host.textContent).toContain("Waiting for you");
  expect(dom.host.textContent).toContain("You merge");
  dom.press("Quota wait shown on the floor");
  expect([...dom.host.querySelectorAll("tbody tr")].map((r) => [...r.querySelectorAll("td")].map((c) => c.textContent))).toEqual([
    ["T6", "Show the wait", "Stuck"],
    ["T1", "Old", "Merged"],
  ]);
  expect([...dom.host.querySelectorAll("button")].filter((b) => b.textContent === "Review the feature")).toHaveLength(0);
  dom.press("Badge for unusually costly runs");
  dom.press("Review the feature");
  expect(onReview).toHaveBeenCalledWith("F-20261231-a1b2");
});

test("loading and failure say so instead of showing an empty list", () => {
  act(() => dom.root.render(<Features cards={[]} state="loading" onReview={vi.fn()} />));
  expect(dom.host.textContent).toContain("Loading features.");
  act(() => dom.root.render(<Features cards={[]} state="failed" onReview={vi.fn()} />));
  expect(dom.host.textContent).toContain("The factory did not send its features.");
});

test("a feature the factory cannot read is listed as broken, with the reason folded and nothing to press", () => {
  const broken = {
    id: "F-9",
    title: "",
    phase: "building" as const,
    tasks: { total: 0, merged: 0, running: 0, stuck: 0, waiting: 0 },
    cost: null,
  };
  const said = featuresOf([{ ...broken, broken: "spec.json: line 4 is not valid" }]);
  expect(said.headline).toBe("1 needs you.");
  expect(said.waiting[0]).toMatchObject({ title: "F-9", line: "Broken: the factory cannot read it", tone: "bad", path: [], review: false });
  act(() =>
    dom.root.render(
      <Features cards={[{ ...broken, title: "Map", broken: "spec.json: line 4 is not valid" }]} state="ready" onReview={vi.fn()} />,
    ),
  );
  expect(dom.host.querySelector(".k-path")).toBeNull();
  dom.press("Map");
  expect(dom.host.textContent).toContain("Why");
  expect([...dom.host.querySelectorAll("button")].some((b) => b.textContent?.includes("Review"))).toBe(false);
});
