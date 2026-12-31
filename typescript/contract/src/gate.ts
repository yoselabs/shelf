export type GateStepState = "pending" | "waiting" | "running" | "pass" | "fail" | "skipped" | "reused" | "stopped";

export interface GateStep {
  step: string;
  state: GateStepState;
  began?: number | undefined;
  ran?: number | undefined;
  ended?: number | undefined;
  seconds: number;
  wait?: number | undefined;
  lane: number;
  usualSec?: number | undefined;
  usualRuns?: number | undefined;
  slow?: boolean | undefined;
  why?: string | undefined;
  tail?: string | undefined;
}

export interface GateQueue {
  state: "waiting" | "held";
  for: string;
  since: number;
  holder: { who: string; pid?: number | undefined; since?: number | undefined };
}

export interface GateRun {
  node: string;
  attempt: number;
  at: number;
  done: boolean;
  label?: string | undefined;
  verdict?: "running" | "pass" | "fail" | "incomplete" | undefined;
  queue?: GateQueue | undefined;
  steps: GateStep[];
}

export interface GateEvent extends GateRun {
  type: "gate";
}

const mins = (sec: number): string => (sec < 90 ? `${Math.round(sec)}s` : `${Math.round(sec / 60)}m`);

export function gateSentence(gate: GateRun, now: number): string | null {
  if (gate.queue !== undefined) {
    const held = gate.queue.holder.since === undefined ? "" : `, held for ${mins(now - gate.queue.holder.since)}`;
    return `Waiting for the ${gate.queue.for}, held by ${gate.queue.holder.who}${held}`;
  }
  const failed = gate.steps.filter((s) => s.state === "fail");
  if (failed.length > 0) {
    return `Failed at ${failed.map((s) => s.step).join(", ")}`;
  }
  const slow = gate.steps.find((s) => s.slow === true && s.usualSec !== undefined);
  if (slow?.usualSec !== undefined) {
    return `Step ${slow.step} is ${(slow.seconds / slow.usualSec).toFixed(0)}x its usual time`;
  }
  const waiting = gate.steps.find((s) => s.state === "waiting");
  return waiting === undefined ? null : `Step ${waiting.step} waits for a heavy slot`;
}
