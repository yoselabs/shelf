// @vitest-environment jsdom

import { fullDay } from "@shelf/ui-briefing/fixture";
import type { HoldQuestion } from "@shelf/ui-contract";
import { gateFailed } from "@shelf/ui-contract/gateSample";
import { stage } from "@shelf/ui-kit/testing";
import { act } from "react";
import { expect, test, vi } from "vitest";
import { Floor, type FloorProps } from "./Floor";
import { floorOf } from "./model";

const NOW = 1_800_000_000;
const day = fullDay(NOW);
const asked = day.runs.find((r) => r.position.stop === "answer");
const needs: HoldQuestion[] = asked
  ? [
      {
        id: "q1",
        run: asked.id,
        prompt: "Status only, or status and label?",
        options: ["Status only", "Both"],
        kind: "question",
        since: NOW - 600,
      },
    ]
  : [];

const dom = stage();

const show = (over: Partial<FloorProps> = {}) => {
  const p: FloorProps = { day, needs, onOpen: vi.fn(), onWarning: vi.fn(() => undefined), onAnswer: vi.fn(() => undefined), ...over };
  act(() => dom.root.render(<Floor {...p} />));
  return p;
};

test("the floor says how many runs and idle slots there are, and what is marked", () => {
  const f = floorOf(day, needs);
  expect(f.headline).toBe("8 runs are in progress. 1 slot is idle.");
  expect(f.note).toBe("2 are worth a look and 3 wait for you. They are marked below.");
  expect(f.inUse).toBe("5 of 6 in use");
  expect(f.planNotes).toHaveLength(1);
  expect(f.planNotes[0]).toMatch(/^ChatGPT Pro: Used up until \d\d:\d\d\. 1 run waits for it\. Claude runs go on\.$/);
  expect(f.whole).toBeNull();
});

test("every slot has one place in a fixed order, and each run appears once", () => {
  const f = floorOf(day, needs);
  const names = f.slots.map((p) => p.name);
  expect(names).toEqual([...names].sort((a, b) => a.localeCompare(b, undefined, { numeric: true })));
  const runs = [...f.slots, ...f.sandboxes, ...f.loose].flatMap((p) => (p.run ? [p.run.id] : []));
  expect(new Set(runs).size).toBe(runs.length);
  expect(f.sandboxes.map((p) => p.name)).toEqual(["sbx-7f2", "sbx-a91"]);
  const idle = f.slots.find((p) => !p.run);
  expect(idle?.line).toBe("Next OGY-215 waits for Pro");
  expect(f.slots.find((p) => p.run?.position.stop === "look")?.line).toMatch(/^Finished\. Waits for your review for /);
  expect(f.sandboxes[1]?.line).toBe("Waits for ChatGPT Pro");
  expect(f.next.map((n) => n.line)).toEqual([
    "Waits for Pro quota",
    "Waits for a slot",
    "Waits for a slot. Has a warning before it starts",
  ]);
});

test("a row shows the named path, unfolds to the run, and an idle slot cannot be pressed", () => {
  const p = show();
  const text = dom.host.textContent ?? "";
  expect(text).toContain("Fresh sandboxes");
  expect(text).toContain("Fix, attempt 2");
  expect(text).toContain("Your review");
  expect(text).toContain("Taken by the factory, waiting to start");
  expect(text).toContain("4 merged since");
  expect([...dom.host.querySelectorAll(".k-item-plain")].some((x) => x.textContent?.includes("Idle"))).toBe(true);
  dom.press("put loses YAML comments");
  expect(dom.host.textContent).toContain("Leave it running");
  dom.press("Open the whole run");
  expect(p.onOpen).toHaveBeenCalledWith("ogy-207");
});

test("a run that waits for an answer can be answered on the floor", () => {
  const p = show();
  dom.press(asked?.ticket.title ?? "");
  expect(dom.host.textContent).toContain(needs[0]?.prompt ?? "no question");
  dom.press("Both");
  dom.press("Send answer");
  expect(p.onAnswer).toHaveBeenCalledWith(needs[0], "Both");
});

test("an empty factory says so, and a factory with nothing marked says that too", () => {
  const none = { ...day, runs: [], slots: [], queue: [], warnings: [], landed: [], sentBack: [], plans: [] };
  show({ day: none, needs: [] });
  expect(dom.host.textContent).toContain("No slots and no runs yet.");
  const calm = {
    ...day,
    runs: day.runs.filter((r) => r.position.stop === "stage").slice(0, 1),
    warnings: [],
    queue: [],
    slots: [{ id: "s", name: "free-1", mode: "pool" as const }],
  };
  expect(floorOf(calm, []).note).toBe("Nothing here needs you.");
  expect(floorOf(calm, []).slots.find((x) => !x.run)?.line).toBe("Nothing is queued for it");
});

test("an unfolded row adds to what the row says and repeats none of it", () => {
  show();
  dom.press("put loses YAML comments");
  const row = [...dom.host.querySelectorAll(".k-item")].find((x) => x.textContent?.includes("put loses YAML comments"));
  const text = row?.textContent ?? "";
  expect(text.split("where about 1m is usual")).toHaveLength(2);
  expect(text).not.toContain("Not started");
  expect(text).not.toContain("Waiting");
  expect(row?.querySelectorAll(".k-steps")).toHaveLength(0);
  expect(text).toContain("In progress · 2 attempts");
  expect(text).toContain("This run is still going and will wait if it needs the plan before then.");
});

test("a run whose check is known shows the check where the run unfolds", () => {
  show({ gates: { "ogy-207": gateFailed } });
  dom.press("put loses YAML comments");
  expect(dom.host.textContent).toContain("Failed at typescript::lint");
});

test("a failed run says which step failed and how often, offers to run it again, and asks no question", () => {
  const failed = day.runs.find((r) => r.id === "ogy-207");
  const real = failed
    ? {
        ...day,
        warnings: [],
        plans: [{ id: "claude", name: "claude", icon: "claude", pct: null, weekPct: null }],
        runs: [{ ...failed, plan: "claude", position: { ...failed.position, stop: "failed" as const, attempt: 3 } }],
      }
    : day;
  const gate: HoldQuestion = {
    id: "gate-ogy-207",
    run: "ogy-207",
    kind: "gate",
    options: ["Open", "Retry"],
    step: "fix",
    prompt: "The fix step failed.",
  };
  const onRetry = vi.fn(() => undefined);
  show({ day: real, needs: [gate], onRetry });
  const names = [...dom.host.querySelectorAll(".k-path-name")].map((n) => n.textContent);
  expect(names).toContain("Fix, attempt 3");
  expect(names.filter((n) => n?.includes("attempt"))).toHaveLength(1);
  dom.press("put loses YAML comments");
  expect(dom.host.textContent).toContain("Fix failed 3 times, and the run will not continue by itself.");
  expect(dom.host.querySelectorAll("[role=radio]")).toHaveLength(0);
  expect(dom.host.textContent).toContain("Run it again asks the factory to start the task over as a new run.");
  expect(dom.host.textContent).toContain("Claude");
  dom.press("Run it again");
  expect(onRetry).toHaveBeenCalledWith("ogy-207");
});

test("a replaced run is not shown, a parked run and a leftover slot are counted apart from runs in progress", () => {
  const [a, b] = day.runs;
  const real =
    a && b
      ? {
          ...day,
          warnings: [],
          slots: [
            ...day.slots,
            { id: "feature/x", name: "feature/x", mode: "pool" as const, idleWhy: "leftovers from T-9: a.py, b.py", look: true },
          ],
          runs: [{ ...a, position: { ...a.position, stop: "parked" as const } }, ...day.runs.slice(2)],
        }
      : day;
  const said = floorOf(real, []);
  expect(said.headline).toMatch(
    /^\d+ runs are in progress\. 1 run has failed or stopped\. \d+ slots? (is|are) idle\. 1 slot needs a look\.$/,
  );
  show({ day: real, needs: [] });
  expect(dom.host.textContent).toContain("Needs a look");
  expect(dom.host.textContent).toContain("Leftovers from T-9: a.py, b.py");
  expect(dom.host.textContent).toContain("Failed and set aside. Its work is saved");
});
