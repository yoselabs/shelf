import type { HoldQuestion } from "@shelf/ui-contract";
import {
  burnRatio,
  type DayCounts,
  type Dot,
  fmtDur,
  fmtFresh,
  fmtUsd,
  type RunLine,
  rankWarnings,
  type StageUse,
  type Stop,
  trackDots,
  type Warning,
} from "@shelf/ui-contract/briefing";
import type { Day } from "./fixture";

type Tone = "neutral" | "info" | "ok" | "warn" | "bad";
type StepState = "done" | "now" | "waiting" | "failed" | "todo";
export interface Step {
  id: string;
  label: string;
  state: StepState;
  attempts?: number | undefined;
}

export interface RunStatus {
  tone: Tone;
  label: string;
}

const STATUS: Partial<Record<string, RunStatus>> = {
  queue: { tone: "neutral", label: "Queued" },
  setup: { tone: "neutral", label: "Setting up" },
  stage: { tone: "neutral", label: "Working" },
  answer: { tone: "bad", label: "Waiting for you" },
  quota: { tone: "neutral", label: "Waiting for quota" },
  look: { tone: "info", label: "Ready for your review" },
  landing: { tone: "neutral", label: "Landing" },
  landed: { tone: "ok", label: "Landed" },
  failed: { tone: "bad", label: "Failed" },
  stopped: { tone: "neutral", label: "Stopped" },
};

export function runStatus(run: RunLine, stuck: boolean): RunStatus {
  if (stuck && run.position.stop === "stage") {
    return { tone: "warn", label: "Silent" };
  }
  return STATUS[run.position.stop] ?? { tone: "neutral", label: String(run.position.stop) };
}

const stageLabel = (run: RunLine, id: string | undefined): string => run.workflow.stages.find((s) => s.id === id)?.label ?? id ?? "";

export function stepText(run: RunLine): string {
  const p = run.position;
  if (!p.stage) {
    return "";
  }
  const tries = p.attempt > 1 ? `, attempt ${p.attempt}${p.maxAttempts ? ` of ${p.maxAttempts}` : ""}` : "";
  return `${stageLabel(run, p.stage)}${tries}`;
}

const REVIEW_STEP = "after:review";
const LANDING_STEP = "after:landing";
const AFTER: Record<string, number> = { look: 1, landing: 2, landed: 3 };
const DOT_STATE: Record<string, StepState> = { done: "done", failed: "failed", todo: "todo" };

function dotState(d: Dot): StepState {
  if (d.mark === "now") {
    return d.wait ? "waiting" : "now";
  }
  return DOT_STATE[d.mark] ?? "todo";
}

function tail(id: string, label: string, at: number, mine: number): Step {
  let state: StepState = "todo";
  if (at > mine) {
    state = "done";
  } else if (at === mine) {
    state = mine === 1 ? "waiting" : "now";
  }
  return { id, label, state };
}

export function runSteps(run: RunLine, stuck: boolean): Step[] {
  const at = AFTER[run.position.stop] ?? 0;
  const stages = trackDots(run, stuck).map((d): Step => {
    return { id: d.id, label: stageLabel(run, d.id), state: dotState(d), attempts: d.attempt };
  });
  return [...stages, tail(REVIEW_STEP, "Your review", at, 1), tail(LANDING_STEP, "Landing", at, 2)];
}

export function currentStep(run: RunLine, steps: Step[]): string {
  if (stepText(run)) {
    return stepText(run);
  }
  if (steps.every((s) => s.state === "done")) {
    return "All steps done";
  }
  return "";
}

export interface StepRow {
  id: string;
  label: string;
  state: StepState;
  attempts: number;
  activeSec: number | null;
  freshTokens: number | null;
  usualSec?: number | undefined;
  usualTokens?: number | undefined;
  used: boolean;
}

const total = (us: StageUse[], key: "activeSec" | "freshTokens"): number | null =>
  us.reduce<number | null>((a, u) => (u[key] === null || a === null ? null : a + u[key]), 0);

export function stepRows(run: RunLine, stuck: boolean): StepRow[] {
  return runSteps(run, stuck).map((s) => {
    const us = (run.stagesUsed ?? []).filter((u) => u.stage === s.id);
    const usual = run.baseline?.stages[s.id];
    return {
      id: s.id,
      label: s.label,
      state: s.state,
      attempts: Math.max(s.attempts ?? 1, ...us.map((u) => u.attempt)),
      activeSec: us.length > 0 ? total(us, "activeSec") : null,
      freshTokens: us.length > 0 ? total(us, "freshTokens") : null,
      usualSec: usual?.activeSec?.p50,
      usualTokens: usual?.freshTokens?.p50,
      used: us.length > 0,
    };
  });
}

export function slotText(run: RunLine): string {
  if (!run.slot) {
    return "";
  }
  return run.pool ? `${run.pool} / ${run.slot}` : run.slot;
}

export function sharedSlotNames(runs: RunLine[]): Set<string> {
  const seen = new Map<string, number>();
  for (const r of runs) {
    const name = slotText(r);
    if (name) {
      seen.set(name, (seen.get(name) ?? 0) + 1);
    }
  }
  return new Set([...seen].filter(([, n]) => n > 1).map(([name]) => name));
}

const ACTIVE = new Set<Stop>(["stage", "answer", "setup"]);
const FIRST: Partial<Record<Stop, number>> = { failed: 3, answer: 2, look: 1 };
const OVER: Stop[] = ["landed", "stopped"];
const NEED_ORDER: Record<string, number> = { gate: 0, question: 2 };
const LATE_SEC = 30 * 60;

const hhmm = (t: number): string => new Date(t * 1000).toTimeString().slice(0, 5);

export function when(t: number, now: number): string {
  const at = new Date(t * 1000);
  if (at.toDateString() === new Date(now * 1000).toDateString()) {
    return hhmm(t);
  }
  return `${at.toLocaleDateString("en-GB", { day: "numeric", month: "short" })}, ${hhmm(t)}`;
}

export function openNeeds(needs: HoldQuestion[]): HoldQuestion[] {
  return needs
    .filter((q) => q.kind !== "stuck")
    .sort((a, b) => (NEED_ORDER[a.kind ?? "question"] ?? 2) - (NEED_ORDER[b.kind ?? "question"] ?? 2) || (a.since ?? 0) - (b.since ?? 0));
}

export const needIsLate = (q: HoldQuestion, now: number): boolean => q.since !== undefined && now - q.since > LATE_SEC;

export function movingRuns(day: Day): RunLine[] {
  const first = (r: RunLine) => FIRST[r.position.stop] ?? 0;
  return day.runs
    .filter((r) => !OVER.includes(r.position.stop))
    .sort((a, b) => first(b) - first(a) || (burnRatio(b) ?? -1) - (burnRatio(a) ?? -1));
}

export const reviewRuns = (day: Day): RunLine[] => day.runs.filter((r) => r.position.stop === "look");

export function runWarnings(day: Day, run: RunLine): Warning[] {
  return day.warnings.filter((w) => !w.dismissed && (w.run === run.id || w.runs?.includes(run.id)));
}

export function dayCounts(day: Day, needs: HoldQuestion[]): DayCounts {
  const waiting = day.runs.filter((r) => r.position.stop === "quota");
  const wake = waiting.map((r) => day.plans.find((p) => r.plan?.includes(p.name))?.resetsAt).filter((t): t is number => t !== undefined);
  return {
    running: day.runs.filter((r) => ACTIVE.has(r.position.stop)).length,
    needs: openNeeds(needs).filter((q) => q.answer === undefined).length,
    off: rankWarnings(day.warnings).length,
    waitingQuota: waiting.length,
    wakeAt: wake.length > 0 ? Math.min(...wake) : undefined,
    queued: day.queue.length,
    landed: day.landed.length,
    sentBack: day.sentBack.length,
    costUsd: day.today.costUsd,
    freshTokens: day.today.freshTokens,
  };
}

const plural = (n: number, one: string, many: string): string => `${n} ${n === 1 ? one : many}`;

const sentence = (parts: string[]): string => {
  if (parts.length < 3) {
    return parts.join(" and ");
  }
  return `${parts.slice(0, -1).join(", ")} and ${parts.at(-1)}`;
};

export function headline(c: DayCounts, reviews: number): string {
  const parts = [
    c.needs ? `${plural(c.needs, "question is", "questions are")} waiting for your answer` : "",
    reviews ? `${plural(reviews, "change is", "changes are")} ready for your review` : "",
    c.off ? `${plural(c.off, "thing looks", "things look")} off` : "",
  ].filter(Boolean);
  if (parts.length > 0) {
    return `${sentence(parts)}.`;
  }
  if (c.running === 0) {
    return "Nothing is running.";
  }
  return `All quiet. ${plural(c.running, "run is", "runs are")} working.`;
}

export interface Fact {
  id: string;
  label: string;
  value: string | null;
  note?: string | undefined;
}

export function dayFacts(c: DayCounts): Fact[] {
  return [
    { id: "spent", label: "Spent today", value: c.costUsd === null ? null : fmtUsd(c.costUsd), note: "where the plan reports a price" },
    { id: "fresh", label: "Fresh tokens today", value: c.freshTokens === null ? null : fmtFresh(c.freshTokens) },
  ];
}

export const mostlyKnown = (values: (number | null)[]): boolean =>
  values.filter((v) => v !== null).length * 2 >= Math.max(1, values.length);

const ACTION_SAID: Record<string, string> = {
  stop: "Stop the run",
  park: "Park the run",
  retry: "Retry the step",
  hold_queue: "Hold the queue",
  open_workflow: "Open the workflow",
};
export const actionLabel = (action: string): string => ACTION_SAID[action] ?? action;
export const actionNeedsConfirm = (action: string): boolean => action === "stop" || action === "hold_queue";

const UNIT: Record<string, (n: number) => string> = {
  tokens: fmtFresh,
  usd: fmtUsd,
  sec: fmtDur,
  pct: (n) => `${Math.round(n)}%`,
};
export const warningFormat = (w: Warning): ((n: number) => string) => UNIT[w.unit ?? ""] ?? ((n) => String(n));

const KIND_LABEL: Record<string, string> = {
  burn: "Token use",
  slow: "Slow",
  retry_loop: "Retrying",
  stuck: "Silent",
  quota: "Quota",
  same_failure: "Same failure",
  preflight: "Before start",
};
export const warningLabel = (w: Warning): string => KIND_LABEL[w.kind] ?? "Warning";
