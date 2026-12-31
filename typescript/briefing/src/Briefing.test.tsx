// @vitest-environment jsdom

import type { HoldQuestion } from "@shelf/ui-contract";
import { act } from "react";
import { createRoot, type Root } from "react-dom/client";
import { afterEach, beforeEach, expect, test, vi } from "vitest";
import { Briefing, type BriefingProps } from "./Briefing";
import { type Day, fullDay } from "./fixture";
import {
  currentStep,
  dayCounts,
  dayFacts,
  headline,
  movingRuns,
  runStatus,
  runSteps,
  sharedSlotNames,
  slotText,
  stepRows,
  warningFormat,
  warningLabel,
} from "./model";

Object.assign(globalThis, { IS_REACT_ACT_ENVIRONMENT: true });

const NOW = 1_800_000_000;
const needs: HoldQuestion[] = [
  {
    id: "q1",
    run: "shf-641",
    prompt: "Use base `e7a82b8` or restart?",
    options: ["Restart", "Skip"],
    kind: "question",
    since: NOW - 42 * 60,
  },
  { id: "s1", run: "ogy-207", prompt: "may be stuck", options: ["Open"], kind: "stuck", since: NOW - 600 },
];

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

function mount(day: Day = fullDay(NOW), n: HoldQuestion[] = needs, more: Partial<BriefingProps> = {}) {
  const o = { onOpen: vi.fn(), onWarning: vi.fn(), onAnswer: vi.fn(), onUndo: vi.fn(), onFloor: vi.fn(), onTrials: vi.fn() };
  act(() => root.render(<Briefing day={day} needs={n} sinceLabel="23:40" {...o} {...more} />));
  return o;
}
const all = (s: string) => [...host.querySelectorAll<HTMLElement>(s)];
const button = (text: string) => {
  const b = all("button").find((x) => x.textContent === text);
  if (!b) {
    throw new Error(`no button ${text}`);
  }
  return b;
};
const run = (day: Day, id: string) => {
  const r = day.runs.find((x) => x.id === id);
  if (!r) {
    throw new Error(`no run ${id}`);
  }
  return r;
};

test("the screen opens with one sentence in words, then labelled numbers", () => {
  mount();
  expect(host.querySelector("h1")?.textContent).toBe("1 run is waiting for your answer, and 4 things look off.");
  const facts = all(".k-fact").map((f) => f.textContent);
  expect(facts).toContain("Queued3");
  expect(facts).toContain("Landed since 23:4041 sent back");
  expect(facts.some((f) => f?.startsWith("Fresh tokens today"))).toBe(true);
});

test("rendering twice shows everything once", () => {
  const day = fullDay(NOW);
  mount(day);
  mount({ ...day });
  expect(all("h1")).toHaveLength(1);
  expect(all(".k-section-title").filter((h) => h.textContent?.startsWith("Runs"))).toHaveLength(1);
});

test("a question shows its run by name, how long it has waited, its options, and code as code", () => {
  const o = mount();
  const card = all(".k-card")[0];
  expect(card?.dataset.tone).toBe("bad");
  expect(card?.textContent).toContain("filter for the beads adapter list");
  expect(card?.textContent).toContain("waiting 42m");
  expect(card?.querySelector("code")?.textContent).toBe("e7a82b8");
  expect(host.textContent).not.toContain("may be stuck");
  act(() => button("Restart").click());
  expect(o.onAnswer).toHaveBeenCalledWith(needs[0], "Restart");
  act(() => button("Open the run").click());
  expect(o.onOpen).toHaveBeenCalledWith("shf-641");
});

test("an answered question shows the answer and no buttons", () => {
  mount(fullDay(NOW), [{ ...needs[0], answer: "Skip" } as HoldQuestion]);
  expect(all(".k-card")[0]?.textContent).toContain("You answered: Skip");
  expect(all("button").some((b) => b.textContent === "Restart")).toBe(false);
});

test("runs sit in a real table with named columns; waiting runs come first", () => {
  mount();
  const table = all("table").find((t) => t.querySelector("caption")?.textContent === "Runs in progress");
  expect([...(table?.querySelectorAll("th") ?? [])].map((h) => h.textContent)).toEqual([
    "Run",
    "Where it is",
    "Slot",
    "Active time",
    "Fresh tokens",
    "Cost",
    "Workflow",
  ]);
  const first = table?.querySelector("tbody tr");
  expect(first?.textContent).toContain("Waiting for you");
  expect(table?.textContent).toContain("features / slot-1");
  expect(table?.textContent).toContain("tickets / slot-1");
  expect(table?.textContent).not.toContain("?");
  expect(table?.querySelectorAll(".k-dot[data-tone=ok]")).toHaveLength(0);
});

test("a row opens its run; a warning row offers the evidence and both verdicts", () => {
  const o = mount();
  const row = all("tbody tr").find((r) => r.textContent?.includes("OGY-212"));
  act(() => row?.querySelector<HTMLElement>("td:last-child")?.click());
  expect(o.onOpen).toHaveBeenCalledWith("ogy-212");
  act(() => button("Keep waiting").click());
  expect(o.onWarning.mock.calls[0]?.[1]).toBe("expected");
  act(() => button("Stop").click());
  expect(o.onWarning.mock.calls[1]?.slice(1)).toEqual(["real", "stop"]);
  act(() => button("Evidence").click());
  expect(o.onOpen.mock.calls[1]?.[0]).toBe("ogy-207");
  act(() => button("Show 1 more quieter").click());
  expect(button("Show fewer")).toBeTruthy();
});

test("landed work can be undone, the trial opens trials, plans show labelled gauges", () => {
  const o = mount();
  act(() =>
    all("button")
      .find((b) => b.getAttribute("aria-label") === "Undo OGY-201")
      ?.click(),
  );
  expect(o.onUndo).toHaveBeenCalled();
  act(() => button("Open trials").click());
  expect(o.onTrials).toHaveBeenCalled();
  expect(all(".k-gauge-label").map((g) => g.textContent)).toContain("5-hour window");
});

test("a column nobody has a value for is not drawn", () => {
  const day = fullDay(NOW);
  const runs = day.runs.map((r) => ({ ...r, costUsd: null, workflow: { ...r.workflow, isDefault: true } }));
  mount({ ...day, runs });
  const heads = all("th").map((h) => h.textContent);
  expect(heads).not.toContain("Cost");
  expect(heads).not.toContain("Workflow");
});

test("an empty day says nothing is running and shows no empty sections", () => {
  const day: Day = { ...fullDay(NOW), runs: [], warnings: [], queue: [], landed: [], sentBack: [], experiment: undefined, plans: [] };
  mount(day, []);
  expect(host.querySelector("h1")?.textContent).toBe("Nothing is running.");
  expect(all(".k-section-title").map((h) => h.textContent)).toEqual(["Runs0"]);
  expect(host.textContent).toContain("No runs in progress.");
});

test("two runs showing the same slot name are flagged", () => {
  const day = fullDay(NOW);
  const runs = day.runs.map((r) => ({ ...r, pool: undefined }));
  expect([...sharedSlotNames(runs)]).toEqual(["slot-1"]);
  mount({ ...day, runs });
  expect(all(".k-badge").filter((b) => b.textContent === "name used twice")).toHaveLength(2);
  expect(sharedSlotNames(day.runs).size).toBe(0);
});

test("the model: status, steps and facts in plain words", () => {
  const day = fullDay(NOW);
  expect(runStatus(run(day, "ogy-207"), true)).toEqual({ tone: "warn", label: "Silent" });
  expect(runStatus(run(day, "ogy-212"), false).label).toBe("Ready for your review");
  const review = runSteps(run(day, "ogy-212"), false);
  expect(review.at(-2)).toEqual({ id: "look", label: "Your review", state: "waiting" });
  expect(currentStep(run(day, "ogy-212"), review)).toBe("Your review");
  expect(currentStep(run(day, "ogy-207"), runSteps(run(day, "ogy-207"), false))).toBe("Fix, attempt 2");
  const landed = { ...run(day, "ogy-212"), position: { stop: "landed" as const, attempt: 1, since: NOW } };
  expect(runSteps(landed, false).every((s) => s.state === "done")).toBe(true);
  expect(currentStep(landed, runSteps(landed, false))).toBe("All steps done");
  const queued = { ...run(day, "shf-644"), position: { stop: "queue" as const, attempt: 1, since: NOW } };
  expect(currentStep(queued, runSteps(queued, false))).toBe("Not started");
  expect(slotText({ ...queued, slot: undefined })).toBe("");
  const rows = stepRows(run(day, "F-20261231-c21c-T1-1"), false);
  expect(rows.map((r) => r.label)).toEqual(["Install", "Seal", "Implement", "Scope", "Checks", "Findings"]);
  expect(rows[2]).toMatchObject({ state: "waiting", attempts: 2, activeSec: 120, used: true });
  expect(rows[3]).toMatchObject({ used: false, activeSec: null });
  expect(movingRuns(day)[0]?.position.stop).toBe("answer");
  const counts = dayCounts(day, needs);
  expect(headline({ ...counts, needs: 0 })).toEqual({ tone: "warn", text: "4 things look off." });
  expect(headline({ ...counts, needs: 0, off: 0 })).toEqual({ tone: "ok", text: "All quiet. 6 runs are working." });
  expect(headline({ ...counts, needs: 2, off: 1 }).text).toBe("2 runs are waiting for your answer, and 1 thing looks off.");
  expect(dayFacts({ ...counts, costUsd: null, waitingQuota: 0, sentBack: 0 }, undefined).map((f) => [f.label, f.value])).toContainEqual([
    "Spent today",
    null,
  ]);
  const w = day.warnings[0];
  if (!w) {
    throw new Error("no warning");
  }
  expect(warningFormat({ ...w, unit: "pct" })(91.2)).toBe("91%");
  expect(warningFormat({ ...w, unit: undefined })(3)).toBe("3");
  expect(warningLabel({ ...w, kind: "new_kind" })).toBe("Warning");
});
