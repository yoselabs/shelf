import { expect, test } from "vitest";
import { cardOf, featureNeeds, progressText } from "./feature";
import type { FeatureView } from "./review";

const base: FeatureView = {
  id: "F-1",
  title: "Badge",
  state: "building",
  tip: "current",
  base: "base",
  spec: { revision: 1, points: [] },
  tasks: [],
  merges: [],
  evidence: { tip: "current", items: [] },
  findings: [],
};

test.each([
  { stuck: 0, running: 0, waiting: 0, text: "2 of 5 merged" },
  { stuck: 1, running: 1, waiting: 1, text: "2 of 5 merged · 1 stuck · 1 running · 1 waiting" },
  { stuck: 0, running: 2, waiting: 0, text: "2 of 5 merged · 2 running" },
])("progress reports active work without empty clauses: $text", ({ stuck, running, waiting, text }) => {
  expect(progressText({ total: 5, merged: 2, stuck, running, waiting })).toBe(text);
});

test.each([
  ["shaping", "shaping"],
  ["planning", "shaping"],
  ["building", "building"],
  ["checking", "checking"],
  ["proving", "checking"],
  ["ready_for_review", "review"],
  ["merged", "merged"],
  ["broken", "building"],
])("a %s feature appears in the %s phase", (state, phase) => {
  expect(cardOf({ ...base, state }).phase).toBe(phase);
});

test("a card counts deferred work as merged and totals known costs, including zero", () => {
  const states = ["merged", "deferred", "running", "parked", "waiting", "ready", "built"] as const;
  expect(
    cardOf({
      ...base,
      tasks: states.map((state, i) => ({ key: `T-${i}`, title: state, state, serves: [], cost: [null, 0, 1.5, 2][i] })),
    }),
  ).toEqual({
    id: "F-1",
    title: "Badge",
    phase: "building",
    tasks: { total: 7, merged: 2, running: 1, stuck: 1, waiting: 2 },
    cost: 3.5,
  });
});

test.each([
  { costs: [], expected: null },
  { costs: [undefined, null], expected: null },
  { costs: [null, 0], expected: 0 },
])("unknown costs stay distinct from free work: $costs", ({ costs, expected }) => {
  expect(
    cardOf({ ...base, tasks: costs.map((cost, i) => ({ key: `T-${i}`, title: "Task", state: "waiting", serves: [], cost })) }).cost,
  ).toBe(expected);
});

test.each([
  { broken: "The build receipt is missing", expected: "The build receipt is missing" },
  { broken: null, expected: "" },
  { broken: undefined, expected: "" },
])("a broken feature keeps its diagnostic on the card: $broken", ({ broken, expected }) => {
  expect(cardOf({ ...base, state: "broken", broken })).toMatchObject({ phase: "building", broken: expected });
  expect(cardOf({ ...base, broken })).not.toHaveProperty("broken");
});

test("questions survive approval and still ask the owner for an answer", () => {
  const card = cardOf({ ...base, approved: true, questions: [{ id: "Q-1", text: "Which colour?" }] });
  expect(card).toMatchObject({ approved: true, asks: ["Which colour?"] });
  expect(featureNeeds([card])).toEqual([
    { id: "F-1", title: "Badge", line: "The factory asks before it goes on: Which colour?", press: "Open the feature" },
  ]);
  const unanswered = cardOf({ ...base, approved: false, questions: [] });
  expect(unanswered).not.toHaveProperty("approved");
  expect(unanswered).not.toHaveProperty("asks");
});

test.each([
  { count: 0, needs: undefined },
  { count: 1, needs: "1 promise not proven" },
  { count: 2, needs: "2 promises not proven" },
])("review cards describe outstanding promises: $count", ({ count, needs }) => {
  const spec = {
    revision: 1,
    points: Array.from({ length: count }, (_, i) => ({
      id: `P-${i}`,
      text: "Badge is visible",
      proof_kind: "test" as const,
      status: "unproven" as const,
      evidence: [],
    })),
  };
  const review = cardOf({ ...base, spec, state: "ready_for_review" });
  expect(review.proven).toEqual({ done: 0, total: count });
  expect(review.needs).toBe(needs);
  const merged = cardOf({ ...base, spec, state: "merged" });
  expect(merged.proven).toEqual({ done: 0, total: count });
  expect(merged).not.toHaveProperty("needs");
});

test("an owner look settles a promise on the review card", () => {
  const point = { id: "P-1", text: "Badge is visible", proof_kind: "look" as const, status: "needs_look" as const, evidence: [] };
  const card = cardOf({
    ...base,
    state: "ready_for_review",
    spec: { revision: 1, points: [point] },
    review: { comments: [], waivers: [{ point: "P-1", kind: "looked", text: "Visible on mobile", at: 1 }] },
  });
  expect(card.proven).toEqual({ done: 1, total: 1 });
  expect(card).not.toHaveProperty("needs");
});
