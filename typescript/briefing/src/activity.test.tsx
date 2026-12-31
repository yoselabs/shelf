// @vitest-environment jsdom

import type { RunStatus, TranscriptEvent } from "@shelf/ui-contract";
import { Activity } from "@shelf/ui-work/Activity";
import { fold, kindOf, onlyFailures, stepTally, took } from "@shelf/ui-work/log";
import { Now, nowSaid } from "@shelf/ui-work/Now";
import { act } from "react";
import { createRoot, type Root } from "react-dom/client";
import { afterEach, beforeEach, expect, test } from "vitest";

Object.assign(globalThis, { IS_REACT_ACT_ENVIRONMENT: true });

const EVENTS: TranscriptEvent[] = [
  { type: "system", text: "leased slot-1", ts: 10 },
  { type: "assistant", text: "Reading the `retry` code", node: "implement", ts: 20 },
  { type: "tool", text: "rg -n max_retry src", id: "t1", ts: 21 },
  { type: "result", text: "src/a.py:3: max_retry = 2" },
  { type: "tool", text: "rg -n max_retry src", id: "t1", ok: true, ms: 320 },
  { type: "tool", text: "pytest -x", id: "t2", node: "gate", ts: 30 },
  { type: "error", text: "E assert 1 == 2" },
  { type: "tool", text: "pytest -x", id: "t2", ok: false, ms: 61_000, exit: 1 },
  { type: "subagent", text: "reviewer", id: "g1", status: "running" },
  { type: "subagent", text: "reviewer", id: "g1", status: "done", cost: 0.12 },
  { type: "error", text: "lost the connection", node: "gate", attempt: 2, ts: 40 },
  { type: "tool", text: "just check", id: "t3", ts: 41 },
  { type: "user", text: "keep going" },
];

test("events fold into steps, with outputs under their commands", () => {
  const steps = fold(EVENTS);
  expect(steps.map((s) => [s.node, s.attempt, s.entries.length])).toEqual([
    [null, 1, 1],
    ["implement", 1, 2],
    ["gate", 1, 2],
    ["gate", 2, 3],
  ]);
  const search = steps[1]?.entries[1];
  expect(search).toMatchObject({ is: "command", kind: "search", state: "ok", ms: 320, output: ["src/a.py:3: max_retry = 2"] });
  expect(steps[2]?.entries[0]).toMatchObject({ kind: "test", state: "failed", exit: 1 });
  expect(steps[2]?.entries[1]).toMatchObject({ is: "helper", status: "done", cost: 0.12 });
  expect(steps[3]?.entries[0]).toMatchObject({ is: "said", who: "problem" });
  expect(steps[3]?.at).toBe(41);
});

test("a step says how many commands it ran and how many failed", () => {
  const steps = fold(EVENTS);
  expect(steps.map((s) => stepTally(s).said)).toEqual(["1 note", "1 command", "1 command, 1 failed", "1 command, 1 running now"]);
  expect(onlyFailures(steps).map((s) => s.entries.length)).toEqual([1, 1]);
});

test("commands are named by what they do, and durations read plainly", () => {
  expect(["git status", "cat a", "curl https://x", "sed -i s/a/b/ f", "make"].map(kindOf)).toEqual(["git", "read", "web", "edit", "run"]);
  expect([took(320), took(2000), took(61_000)]).toEqual(["320ms", "2s", "1m 01s"]);
});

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

test("the latest step is open, failed output shows, and failures can be shown alone", () => {
  act(() => root.render(<Activity steps={fold(EVENTS)} names={{ gate: "Checks" }} since={35} />));
  expect(host.textContent).toContain("Checks, attempt 2");
  expect(host.textContent).toContain("New");
  expect(host.textContent).toContain("just check");
  expect(host.textContent).not.toContain("E assert 1 == 2");
  press("Checks1 command, 1 failed");
  expect(host.textContent).toContain("E assert 1 == 2");
  expect(host.textContent).toContain("Failed, exit 1");
  press("Only failures");
  expect(host.textContent).not.toContain("Implement");
  act(() => root.render(<Activity steps={[]} />));
  expect(host.textContent).toContain("Nothing has failed in this run.");
});

const STATUS: RunStatus = {
  harness: "claude-code",
  model: "sonnet-5.5",
  startedAt: 0,
  lastEventAt: 100,
  turns: { last: null, median: null },
  tokens: { input: null, output: null, cacheRead: null, cacheCreate: null },
  commands: { total: 4, failed: 1 },
  costUsd: 0.42,
  compactions: null,
  context: { used: 50, max: 200 },
};

test("the line under the header says what the agent is doing now", () => {
  expect(nowSaid(STATUS, 105, "working")).toBe("Waiting for the model for 5s");
  expect(nowSaid({ ...STATUS, running: { text: "just check", startedAt: 95 } }, 105, "working")).toBe("Running just check for 10s");
  expect(nowSaid(STATUS, 105, "blocked")).toBe("Waiting for your answer");
  expect(nowSaid(STATUS, 105, "done")).toBe("Finished after 1m 40s");
  act(() => root.render(<Now status={STATUS} now={1000} />));
  expect(host.textContent).toContain("No sign of life");
  act(() => root.render(<Now status={STATUS} now={105} blocked />));
  expect(host.textContent).toContain("Waiting for you");
});
