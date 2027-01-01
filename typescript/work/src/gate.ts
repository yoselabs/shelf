import { type GateRun, type GateStep, type GateStepState, gateSentence } from "@shelf/ui-contract/gate";
import type { Span } from "@shelf/ui-kit/Track";
import type { Tone } from "@shelf/ui-kit/tone";
import { took } from "./log";

export interface GateRow {
  id: string;
  step: string;
  said: string;
  time: string;
  usual: string;
  tone: Tone | undefined;
  tail: string | undefined;
}

export interface GateLane {
  id: string;
  label: string;
  spans: Span[];
}

export interface GateSaid {
  headline: string;
  tone: Tone | undefined;
  notable: GateRow[];
  rest: GateRow[];
  lanes: GateLane[];
  from: number;
  to: number;
}

const SAID: Partial<Record<string, string>> = {
  pending: "Not started",
  waiting: "Waiting for a free slot on the machine",
  running: "Running",
  pass: "Passed",
  fail: "Failed",
  skipped: "Skipped",
  reused: "Reused an earlier result",
  stopped: "Stopped",
};

const TONE: Partial<Record<GateStepState, Tone>> = { fail: "bad", waiting: "warn" };
const SPAN_TONE: Partial<Record<GateStepState, Tone>> = { fail: "bad", pass: "ok", running: "info" };
const OVER: GateStepState[] = ["pass", "fail", "skipped", "reused", "stopped"];
const sec = (s: number): string => took(Math.max(0, s) * 1000);

const saidOf = (s: GateStep): string => {
  const why = s.why !== undefined && s.state !== "fail" ? `: ${s.why.replace(/^stopped: /, "")}` : "";
  return `${SAID[s.state] ?? s.state}${why}`;
};

const timeOf = (s: GateStep): string => {
  const waited = s.wait !== undefined && s.wait > 0 ? `, after waiting ${sec(s.wait)}` : "";
  const ran = typeof s.seconds === "number" ? s.seconds : undefined;
  if (ran === undefined) {
    return "";
  }
  if (s.state === "running") {
    return `${sec(ran)} so far${waited}`;
  }
  return s.ran === undefined ? "" : `${sec(ran)}${waited}`;
};

const usualOf = (s: GateStep): string => (s.usualSec === undefined ? "" : `${sec(s.usualSec)} over ${s.usualRuns ?? 3} runs`);

const toneOf = (s: GateStep): Tone | undefined => TONE[s.state] ?? (s.slow === true ? "warn" : undefined);

const rowOf = (s: GateStep): GateRow => ({
  id: s.step,
  step: s.step,
  said: saidOf(s),
  time: timeOf(s),
  usual: usualOf(s),
  tone: toneOf(s),
  tail: s.tail,
});

const isNotable = (s: GateStep): boolean => ["fail", "running", "waiting"].includes(s.state) || s.slow === true;

function calm(gate: GateRun, now: number): string {
  const n = gate.steps.length;
  const over = gate.steps.filter((s) => OVER.includes(s.state)).length;
  const first = Math.min(...gate.steps.map((s) => s.began ?? now));
  if (gate.verdict === "pass") {
    return `All ${n} steps passed in ${sec(gate.at - first)}`;
  }
  if (gate.done) {
    return `The check stopped after ${over} of ${n} steps`;
  }
  return n === 0 ? "The check has not started a step yet" : `${over} of ${n} steps are done, nothing unusual`;
}

function lanesOf(gate: GateRun, now: number): GateLane[] {
  const ids = [...new Set(gate.steps.filter((s) => s.began !== undefined).map((s) => s.lane))].sort((a, b) => a - b);
  return ids.map((lane) => ({
    id: String(lane),
    label: `Lane ${lane + 1}`,
    spans: gate.steps
      .filter((s) => s.lane === lane && s.began !== undefined)
      .flatMap((s): Span[] => {
        const began = s.began ?? now;
        const end = s.ended ?? now;
        const ran = s.ran ?? end;
        const wait: Span[] =
          ran > began
            ? [{ id: `${s.step}-wait`, from: began, to: ran, label: `${s.step}: waited ${sec(ran - began)}`, waiting: true }]
            : [];
        const run: Span[] =
          s.ran === undefined
            ? []
            : [{ id: s.step, from: ran, to: end, label: `${s.step}: ${saidOf(s)}, ${sec(end - ran)}`, tone: SPAN_TONE[s.state] }];
        return [...wait, ...run];
      }),
  }));
}

const headTone = (gate: GateRun, said: string | null): Tone | undefined => {
  if (gate.steps.some((s) => s.state === "fail")) {
    return "bad";
  }
  return said === null ? undefined : "warn";
};

export function gateSaid(gate: GateRun, now: number): GateSaid {
  const said = gateSentence(gate, now);
  const began = gate.steps.flatMap((s) => (s.began === undefined ? [] : [s.began]));
  return {
    headline: said ?? calm(gate, now),
    tone: headTone(gate, said),
    notable: gate.steps.filter(isNotable).map(rowOf),
    rest: gate.steps.filter((s) => !isNotable(s)).map(rowOf),
    lanes: lanesOf(gate, now),
    from: began.length > 0 ? Math.min(...began) : now,
    to: gate.done ? gate.at : now,
  };
}
