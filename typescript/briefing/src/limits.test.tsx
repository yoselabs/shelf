// @vitest-environment jsdom

import type { RunLine } from "@shelf/ui-contract/briefing";
import { Limits, WholeLimit } from "@shelf/ui-work/Limits";
import { limitsSaid, type Plan, runLimit, samePlan } from "@shelf/ui-work/limits";
import { act } from "react";
import { createRoot } from "react-dom/client";
import { expect, test } from "vitest";
import { fullDay } from "./fixture";

Object.assign(globalThis, { IS_REACT_ACT_ENVIRONMENT: true });

const NOW = 1_800_000_000;
const day = fullDay(NOW);
const CLAUDE: Plan = { id: "max", name: "Claude Max", harness: "claude", pct: null };
const CODEX: Plan = {
  id: "pro",
  name: "ChatGPT Pro",
  harness: "codex",
  pct: null,
  windows: [{ scope: "plan", label: "5-hour window", resetsAt: NOW + 1500 }],
};
const waiting = day.runs.filter((r) => r.position.stop === "quota");

function text(node: React.ReactNode): string {
  const host = document.createElement("div");
  const root = createRoot(host);
  act(() => root.render(node));
  const said = host.textContent ?? "";
  act(() => root.unmount());
  return said;
}

test("two contexts keep their own limits, and a used-up one says what it means", () => {
  const said = limitsSaid([CLAUDE, CODEX], day.runs, NOW);
  expect(said.grouped).toBe(true);
  expect(said.whole).toBeNull();
  expect(said.groups.map((g) => g.label)).toEqual(["Claude", "Codex"]);
  const codex = said.groups[1]?.plans[0];
  expect(codex?.state).toBe("closed");
  expect(codex?.sentence).toMatch(/^Used up until \d\d:\d\d\.$/);
  expect(codex?.effect).toBe(`${waiting.length} run${waiting.length === 1 ? " waits" : "s wait"} for it. Claude runs go on.`);
  expect(said.groups[0]?.plans[0]?.sentence).toBe("It does not report how much is used.");
  const shown = text(<Limits plans={[CLAUDE, CODEX]} runs={day.runs} now={NOW} />);
  expect(shown).toContain("They are not added up.");
  expect(shown).toContain("Codex");
  const note = {
    id: "w",
    kind: "quota",
    scope: "plan" as const,
    plan: "ChatGPT Pro",
    severity: "warn" as const,
    text: "runs out soon",
    actions: [],
  };
  const withNote = text(<Limits plans={[CLAUDE, CODEX]} runs={[]} now={NOW} warnings={[note as never]} />);
  expect(withNote).toContain("runs out soon");
});

test("a single plan has no extra level", () => {
  const said = limitsSaid([CLAUDE], [], NOW);
  expect(said.grouped).toBe(false);
  const shown = text(<Limits plans={[CLAUDE]} runs={[]} now={NOW} />);
  expect(shown.startsWith("Limit")).toBe(true);
  expect(shown).not.toContain("Limits");
  expect(shown).not.toContain("added up");
  expect(text(<Limits plans={[]} runs={[]} now={NOW} />)).toBe("");
});

test("it reaches the whole factory only when every plan is used up", () => {
  const closed: Plan = { ...CLAUDE, locked: true, resetsAt: NOW + 600 };
  const said = limitsSaid([closed, CODEX], [], NOW);
  expect(said.whole).toMatch(/^Every plan is used up\. Nothing new can start until \d\d:\d\d\.$/);
  expect(said.groups[1]?.plans[0]?.effect).toBe("No run is waiting for it.");
  expect(text(<WholeLimit said={said} />)).toContain("Every plan is used up.");
  expect(text(<WholeLimit said={limitsSaid([CLAUDE, CODEX], [], NOW)} />)).toBe("");
  expect(limitsSaid([{ ...CLAUDE, locked: true }], [], NOW).whole).toBe("The plan is used up. Nothing new can start.");
});

test("a model limit does not close the plan, and reported use is said with its time", () => {
  const partly: Plan = { ...CLAUDE, windows: [{ scope: "model", model: "Opus", label: "weekly", resetsAt: NOW + 900 }] };
  const p = limitsSaid([partly], [], NOW).groups[0]?.plans[0];
  expect(p?.state).toBe("limited");
  expect(p?.sentence).toMatch(/^Opus is limited until \d\d:\d\d\.$/);
  const metered: Plan = { ...CLAUDE, meters: [{ window: "5-hour window", usedPct: 62, at: NOW - 60 }] };
  expect(limitsSaid([metered], [], NOW).groups[0]?.plans[0]?.sentence).toMatch(/^62% of the 5-hour window was used at \d\d:\d\d\.$/);
});

test("a run shows only the limit it depends on", () => {
  const run = (plan: string | undefined, stop: RunLine["position"]["stop"]): RunLine => {
    const base = day.runs[0];
    if (!base) {
      throw new Error("no sample run");
    }
    return { ...base, plan, position: { ...base.position, stop } };
  };
  expect(runLimit(run(undefined, "stage"), [CLAUDE, CODEX], NOW)).toBeNull();
  expect(runLimit(run("Claude Max", "stage"), [CLAUDE, CODEX], NOW)).toEqual({ text: "Claude Max", tone: "neutral" });
  expect(runLimit(run("Pro", "quota"), [CLAUDE, CODEX], NOW)?.text).toMatch(
    /^ChatGPT Pro is used up until \d\d:\d\d\. This run waits for it\.$/,
  );
  expect(runLimit(run("Team", "stage"), [CLAUDE], NOW)).toEqual({ text: "Team", tone: "neutral" });
  expect(samePlan("max", CLAUDE)).toBe(true);
  expect(samePlan("Pro", CLAUDE)).toBe(false);
});

test("a plan that was never used or cannot be used says so, and neither counts as used up", () => {
  const said = limitsSaid(
    [
      { ...CLAUDE, name: "claude" },
      { id: "codex", name: "codex", harness: "codex", pct: null, unused: true, unavailable: "the codex program is missing" },
      { id: "pi", name: "pi", harness: "pi", pct: null, unused: true },
    ],
    day.runs,
    NOW,
  );
  const plans = said.groups.flatMap((g) => g.plans);
  expect(plans.map((p) => [p.name, p.label])).toEqual([
    ["Claude", "Open"],
    ["Codex", "Not available"],
    ["Pi", "Not used yet"],
  ]);
  expect(plans[1]?.sentence).toBe("It cannot be used here: the codex program is missing.");
  expect(said.whole).toBeNull();
});
