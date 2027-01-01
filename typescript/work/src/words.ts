import type { HoldQuestion } from "@shelf/ui-contract";
import { type Dot, fmtDur, fmtFresh, fmtUsd, type RunLine, type StageUse, trackDots, type Warning } from "@shelf/ui-contract/briefing";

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
  replaced: { tone: "neutral", label: "Replaced by a later attempt" },
  parked: { tone: "bad", label: "Failed and set aside" },
};

export function runStatus(run: RunLine): RunStatus {
  return STATUS[run.position.stop] ?? { tone: "neutral", label: String(run.position.stop) };
}

export function silentStatus(run: RunLine): RunStatus {
  return run.position.stop === "stage" ? { tone: "warn", label: "Silent" } : runStatus(run);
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

export const isGateFail = (q: HoldQuestion): boolean => q.id.startsWith("gate-");

export const RETRY_SAID =
  "Run it again asks the factory to start the task over as a new run. It starts when the factory is free to launch. Opening the run only shows what happened and changes nothing.";

const often = (n: number): string => (n > 1 ? ` ${n} times` : "");

export function failedSaid(q: HoldQuestion, run: RunLine | undefined): string {
  if (run && (run.position.stop === "failed" || run.position.stop === "parked") && run.position.stage) {
    return `${stageLabel(run, run.position.stage)} failed${often(run.position.attempt)}, and the run will not continue by itself.`;
  }
  return q.step ? `The ${q.step} step failed, and the run will not continue by itself.` : q.prompt;
}

const REVIEW_STEP = "after:review";
const LANDING_STEP = "after:landing";
const AFTER: Record<string, number> = { look: 1, landing: 2, landed: 3 };
const DOT_STATE: Record<string, StepState> = { done: "done", failed: "failed", todo: "todo" };

function dotState(d: Dot): StepState {
  if (d.mark === "now") {
    return d.wait && d.wait !== "stuck" ? "waiting" : "now";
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
  again: "failed" | "ran" | null;
}

const total = (us: StageUse[], key: "activeSec" | "freshTokens"): number | null =>
  us.reduce<number | null>((a, u) => (u[key] === null || a === null ? null : a + u[key]), 0);

function againOf(state: StepState, us: StageUse[]): StepRow["again"] {
  if (state !== "todo" || us.length === 0) {
    return null;
  }
  return us.some((u) => u.state === "failed") ? "failed" : "ran";
}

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
      again: againOf(s.state, us),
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

const hhmm = (t: number): string => new Date(t * 1000).toTimeString().slice(0, 5);

export function when(t: number, now: number): string {
  const at = new Date(t * 1000);
  if (at.toDateString() === new Date(now * 1000).toDateString()) {
    return hhmm(t);
  }
  return `${at.toLocaleDateString("en-GB", { day: "numeric", month: "short" })}, ${hhmm(t)}`;
}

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

const ratioOf = (value: number | null, usual: number | undefined): number | null =>
  value !== null && usual && usual > 0 ? value / usual : null;

export interface UsageSaid {
  ratio: number | null;
  heat: "calm" | "warm" | "hot";
  text: string;
}

export function usageSaid(value: number | null, usual: number | undefined, format: (n: number) => string, what: string): UsageSaid {
  if (value === null) {
    return { ratio: null, heat: "calm", text: `${what} not reported` };
  }
  const ratio = ratioOf(value, usual);
  if (ratio === null || usual === undefined) {
    return { ratio: null, heat: "calm", text: `${format(value)} ${what}, nothing to compare with yet` };
  }
  let heat: UsageSaid["heat"] = "calm";
  if (ratio >= 2) {
    heat = "hot";
  } else if (ratio >= 1.5) {
    heat = "warm";
  }
  return { ratio, heat, text: `${ratio.toFixed(1)}× usual ${what} (${format(value)} of about ${format(usual)})` };
}

export function progressSaid(run: RunLine, stuck: boolean): string {
  const steps = runSteps(run, stuck);
  const at = steps.findIndex((s) => s.state === "now" || s.state === "waiting" || s.state === "failed");
  if (at < 0) {
    return steps.every((s) => s.state === "done") ? "All steps done" : "Not started";
  }
  const tries = run.position.attempt > 1 && steps[at]?.id === run.position.stage ? `, attempt ${run.position.attempt}` : "";
  return `${steps[at]?.label ?? ""}, step ${at + 1} of ${steps.length}${tries}`;
}

export function timeSaid(run: RunLine): string {
  if (run.activeSec === null) {
    return "";
  }
  const usual = run.baseline?.run.activeSec?.p50;
  return usual ? `${fmtDur(run.activeSec)} of about ${fmtDur(usual)}` : fmtDur(run.activeSec);
}

export interface ConcernSaid {
  tone: "warn" | "bad";
  sentence: string;
  evidence: string[];
  more: string[];
  canStop: boolean;
  ids: string[];
}

const times = (w: Warning): string => (w.value !== undefined && w.usual ? `${(w.value / w.usual).toFixed(1)}×` : "");
const inStep = (w: Warning, run: RunLine | undefined): string => {
  const label = run?.workflow.stages.find((s) => s.id === w.stage)?.label ?? w.stage;
  return label ? ` in ${label}` : "";
};
const SAY: Record<string, (w: Warning, at: string) => string> = {
  burn: (w, at) => `Uses ${times(w)} the usual new tokens${at} (${fmtFresh(w.value ?? 0)} of about ${fmtFresh(w.usual ?? 0)})`,
  slow: (w, at) => `Takes ${times(w)} the usual time${at} (${fmtDur(w.value ?? 0)} of about ${fmtDur(w.usual ?? 0)})`,
  stuck: (w, at) => `No output for ${fmtDur(w.value ?? 0)}${at}, where about ${fmtDur(w.usual ?? 0)} is usual`,
  retry_loop: (w, at) => `On attempt ${w.value}${at}`,
};

export function warningSaid(w: Warning, run?: RunLine): string {
  const say = SAY[w.kind];
  if (say && w.value !== undefined && (w.usual || w.kind === "retry_loop")) {
    return say(w, inStep(w, run));
  }
  const plain = w.text.replace(/^[A-Za-z]+-\d+\s+/, "").replace(/fresh tokens/g, "new tokens");
  return plain.charAt(0).toUpperCase() + plain.slice(1);
}

export function concernSaid(warnings: Warning[], run?: RunLine): ConcernSaid | null {
  const ws = [...warnings].sort((a, b) => b.score - a.score);
  const first = ws[0];
  if (!first) {
    return null;
  }
  return {
    tone: ws.some((w) => w.severity === "bad") ? "bad" : "warn",
    sentence: warningSaid(first, run),
    evidence: [...new Set(ws.flatMap((w) => w.evidence.map((e) => e.label)))],
    more: ws.slice(1).map((w) => warningSaid(w, run)),
    canStop: run?.can ? run.can.includes("stop") : ws.some((w) => w.actions.includes("stop")),
    ids: ws.map((w) => w.id),
  };
}

export const TERMS = {
  "new tokens":
    "Text the model had not seen before. Re-reading earlier text is nearly free and is not counted. Compared with what this kind of run usually takes.",
  usual: "The middle value of earlier runs of the same workflow. With no earlier runs there is nothing to compare with.",
  "active time": "Time the agent spent working, without waiting for your answers, quota or a slot.",
  slot: "A prepared working folder a run uses, shown as pool / slot. Feature subtasks and tickets have separate pools.",
  "worth a look":
    "Runs that take much more time or tokens than usual, repeat the same failure, or have gone silent. Nothing is stopped for you.",
  "your turn": "Work that stands still until you answer, review or decide.",
} as const;
export type TermWord = keyof typeof TERMS;

export function stopSaid(run: RunLine): string {
  const cost = run.stopCost;
  if (!cost) {
    return "The agent ends and its slot is freed. This page cannot tell yet whether unfinished edits are kept, so open the run first if that matters.";
  }
  const keeps = cost.keeps.length > 0 ? `Kept: ${cost.keeps.join(", ")}.` : "Nothing is kept.";
  const loses = cost.loses.length > 0 ? ` Lost: ${cost.loses.join(", ")}.` : " Nothing is lost.";
  return `The agent ends and its slot is freed. ${keeps}${loses}`;
}
