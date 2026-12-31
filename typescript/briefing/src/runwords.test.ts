import { fmtFresh } from "@shelf/ui-contract/briefing";
import {
  actionLabel,
  actionNeedsConfirm,
  concernSaid,
  currentStep,
  progressSaid,
  runStatus,
  runSteps,
  sharedSlotNames,
  slotText,
  stepRows,
  stepText,
  TERMS,
  timeSaid,
  usageSaid,
  warningFormat,
  warningLabel,
  when,
} from "@shelf/ui-work/words";
import { expect, test } from "vitest";
import { fullDay } from "./fixture";

const NOW = 1_800_000_000;
const day = fullDay(NOW);
const run = (id: string) => {
  const r = day.runs.find((x) => x.id === id);
  if (!r) {
    throw new Error(`no run ${id}`);
  }
  return r;
};

test("a run's state and place are said in words", () => {
  expect(runStatus(run("ogy-207"), true).tone).toBe("warn");
  expect(runStatus(run("ogy-212"), false).label).toBe("Ready for your review");
  expect(runStatus({ ...run("ogy-212"), position: { stop: "paused" as never, attempt: 1, since: NOW } }, false).label).toBe("paused");
  expect(progressSaid(run("ogy-207"), false)).toBe("Fix, step 2 of 6, attempt 2");
  expect(progressSaid(run("ogy-212"), false)).toBe("Your review, step 5 of 6");
  const landed = { ...run("ogy-212"), position: { stop: "landed" as const, attempt: 1, since: NOW } };
  expect(progressSaid(landed, false)).toBe("All steps done");
  expect(currentStep(landed, runSteps(landed, false))).toBe("All steps done");
  const queued = { ...run("shf-644"), position: { stop: "queue" as const, attempt: 1, since: NOW } };
  expect(progressSaid(queued, false)).toBe("Not started");
  expect(currentStep(queued, runSteps(queued, false))).toBe("");
  expect(stepText(run("ogy-207"))).toBe("Fix, attempt 2");
  expect(timeSaid(run("ogy-207"))).toBe("41m of about 25m");
  expect(timeSaid({ ...run("ogy-207"), activeSec: null })).toBe("");
  expect(timeSaid({ ...run("ogy-207"), baseline: undefined })).toBe("41m");
});

test("steps list every step with what was used, and slots carry their pool", () => {
  const rows = stepRows(run("F-20261231-c21c-T1-1"), false);
  expect(rows.map((r) => r.label)).toEqual(["Install", "Seal", "Implement", "Scope", "Checks", "Findings", "Your review", "Landing"]);
  expect(rows[2]).toMatchObject({ state: "waiting", attempts: 2, activeSec: 120, used: true });
  expect(rows[3]).toMatchObject({ used: false, activeSec: null });
  expect(slotText(run("t-1-1"))).toBe("tickets / slot-1");
  expect(slotText({ ...run("t-1-1"), slot: undefined })).toBe("");
  expect([...sharedSlotNames(day.runs.map((r) => ({ ...r, pool: undefined })))]).toEqual(["slot-1"]);
  expect(sharedSlotNames(day.runs).size).toBe(0);
});

test("a number is never bare: it says the ratio, or that there is nothing to compare with, or that it is missing", () => {
  expect(usageSaid(300_000, 100_000, fmtFresh, "new tokens")).toMatchObject({
    heat: "hot",
    text: "3.0× usual new tokens (300k of about 100k)",
  });
  expect(usageSaid(160_000, 100_000, fmtFresh, "new tokens").heat).toBe("warm");
  expect(usageSaid(90_000, 100_000, fmtFresh, "new tokens").heat).toBe("calm");
  expect(usageSaid(90_000, undefined, fmtFresh, "new tokens").text).toBe("90k new tokens, nothing to compare with yet");
  expect(usageSaid(null, 100_000, fmtFresh, "new tokens").text).toBe("new tokens not reported");
});

test("all warnings of a run become one concern, worst first", () => {
  const mine = day.warnings.filter((w) => w.run === "tdp-58");
  const c = concernSaid(mine);
  expect(c?.tone).toBe("bad");
  expect(c?.more).toHaveLength(mine.length - 1);
  expect(c?.ids).toHaveLength(mine.length);
  expect(c?.canStop).toBe(true);
  expect(c?.evidence.length).toBeGreaterThan(0);
  expect(concernSaid([])).toBeNull();
});

test("small words: times, actions, units, kinds, terms", () => {
  expect(when(NOW, NOW)).toMatch(/^\d\d:\d\d$/);
  expect(when(NOW - 3 * 86_400, NOW)).toMatch(/^\d+ \w+, \d\d:\d\d$/);
  expect([actionLabel("hold_queue"), actionLabel("new_action")]).toEqual(["Hold the queue", "new_action"]);
  expect([actionNeedsConfirm("stop"), actionNeedsConfirm("retry")]).toEqual([true, false]);
  const w = day.warnings[0];
  if (!w) {
    throw new Error("no warning");
  }
  expect(warningFormat({ ...w, unit: "pct" })(91.2)).toBe("91%");
  expect(warningFormat({ ...w, unit: undefined })(3)).toBe("3");
  expect(warningLabel({ ...w, kind: "new_kind" as never })).toBe("Warning");
  expect(Object.keys(TERMS)).toContain("new tokens");
});
