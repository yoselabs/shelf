// @vitest-environment jsdom

import type { RunStatus, TranscriptEvent } from "@shelf/ui-contract";
import { stage } from "@shelf/ui-kit/testing";
import { Activity } from "@shelf/ui-work/Activity";
import { fold, kindOf, onlyFailures, stepTally, took } from "@shelf/ui-work/log";
import { Now, nowSaid } from "@shelf/ui-work/Now";
import { doneSaid, TicketBody } from "@shelf/ui-work/TicketBody";
import { act } from "react";
import { expect, test } from "vitest";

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

const dom = stage();

test("the latest step is open, failed output shows, and failures can be shown alone", () => {
  act(() => dom.root.render(<Activity steps={fold(EVENTS)} names={{ gate: "Checks" }} since={35} />));
  expect(dom.host.textContent).toContain("Checks, attempt 2");
  expect(dom.host.textContent).toContain("New");
  expect(dom.host.textContent).toContain("just check");
  expect(dom.host.textContent).not.toContain("E assert 1 == 2");
  dom.press("Checks1 command, 1 failed");
  expect(dom.host.textContent).toContain("E assert 1 == 2");
  expect(dom.host.textContent).toContain("Failed, exit 1");
  dom.press("Only failures");
  expect(dom.host.textContent).not.toContain("Implement");
  act(() => dom.root.render(<Activity steps={[]} />));
  expect(dom.host.textContent).toContain("Nothing has failed in this run.");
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
  act(() => dom.root.render(<Now status={STATUS} now={1000} />));
  expect(dom.host.textContent).toContain("No sign of life");
  act(() => dom.root.render(<Now status={STATUS} now={105} blocked />));
  expect(dom.host.textContent).not.toContain("Waiting for you");
});

test("a token note about a finished command does not reopen it, and a command left open in an earlier step is not called running", () => {
  const steps = fold([
    { type: "tool", text: "implement (attempt 1)", node: "implement", attempt: 1, kind: "run", ts: 1 },
    { type: "tool", text: "git status", id: "a", node: "implement", attempt: 1, ts: 1 },
    { type: "tool", text: "git status", id: "a", node: "implement", attempt: 1, ok: true, ts: 2 },
    { type: "tool", text: "git status", id: "a", ts: 3, tok: { in: 10, cached: 5, out: 2 } },
    { type: "tool", text: "sleep 9", id: "b", node: "implement", attempt: 1, ts: 4 },
    { type: "tool", text: "scope.sh", id: "c", node: "scope", attempt: 1, ok: false, ms: 772, exit: 1, ts: 5 },
  ]);
  const states = steps.flatMap((s) => s.entries).map((e) => (e.is === "command" ? e.state : ""));
  expect(states).toEqual(["ok", "lost", "failed"]);
  expect(stepTally(steps[0] as (typeof steps)[number]).said).toBe("2 commands");
  dom.render(<Activity steps={steps} names={{}} />);
  dom.press("Implement");
  expect(dom.host.textContent).toContain("No result recorded");
  expect(dom.host.textContent).not.toContain("Running");
});

test("words the agent marked as strong or as code are shown that way, not as marks", () => {
  dom.render(
    <Activity steps={fold([{ type: "assistant", text: "**Blocked:** base `e7a` holds the work", node: "implement" }])} names={{}} />,
  );
  expect(dom.host.querySelector("strong")?.textContent).toBe("Blocked:");
  expect(dom.host.querySelector("code")?.textContent).toBe("e7a");
  expect(dom.host.textContent).not.toContain("**");
});

test("the ticket says what is done and what is open in words, and a question can be answered in the run panel", () => {
  const ticket = {
    id: "T-1",
    title: "Cap retries",
    status: "open",
    description: "First part.\n\nSecond part with `code`.",
    acceptance: [
      { text: "default of 5", done: true },
      { text: "gate passes", done: false },
    ],
    labels: ["bug"],
    blockedBy: ["T-0"],
    links: [{ title: "PR 1", url: "https://example.com/1" }],
  };
  dom.render(<TicketBody ticket={ticket} />);
  const text = dom.host.textContent ?? "";
  expect(text).toContain("T-1 · bug");
  expect(text).toContain("Blocked by T-0");
  expect(text).toContain("1 of 2 points are done.");
  expect(text).toContain("Done: default of 5");
  expect(text).toContain("Open: gate passes");
  expect(dom.host.querySelectorAll("p.k-pre")).toHaveLength(2);
  expect(dom.host.querySelector("a")?.getAttribute("href")).toBe("https://example.com/1");
  expect(doneSaid({ ...ticket, acceptance: [] })).toBe("The ticket lists nothing to tick off.");
  expect(doneSaid({ ...ticket, acceptance: [{ text: "x", done: true }] })).toBe("All 1 points are done.");
  dom.render(<TicketBody ticket={{ id: "T-2", title: "Bare", status: "open", description: "", acceptance: [] }} />);
  expect(dom.host.querySelector("a")).toBeNull();
});

test("a step with nothing in it says so", () => {
  const steps = fold([{ type: "tool", text: "install (attempt 1)", node: "install", attempt: 1, kind: "run" }]);
  expect(stepTally(steps[0] as (typeof steps)[number]).said).toBe("Nothing recorded");
});
