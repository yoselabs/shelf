export type GateStepState = "pending" | "waiting" | "running" | "pass" | "fail" | "skipped" | "reused" | "stopped";

/** One step of a check. Times are epoch seconds like the rest of the snapshot; `seconds` is run time only (the wait is not in it). */
export interface GateStep {
  step: string;
  state: GateStepState;
  /** queued in this check */
  began?: number | undefined;
  /** started running (after any wait for a heavy slot) */
  ran?: number | undefined;
  ended?: number | undefined;
  seconds: number;
  /** seconds waiting for a heavy slot */
  wait?: number | undefined;
  /** parallel steps get their own lane, 0-based */
  lane: number;
  /** median of the last passes; absent while fewer than three passes stand behind it */
  usualSec?: number | undefined;
  usualRuns?: number | undefined;
  slow?: boolean | undefined;
  why?: string | undefined;
  /** end of the log, only on the final event and only for failed steps (4 KB, at most 3 steps); plain text, never markup */
  tail?: string | undefined;
}

/** What a check waits for: the gate slot of the machine, or the factory's check lock. */
export interface GateQueue {
  state: "waiting" | "held";
  for: string;
  since: number;
  holder: { who: string; pid?: number | undefined; since?: number | undefined };
}

/** The newest state of one check, replaced whole each time it changes (at most once a second). */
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

/** The one sentence that matters, or null when nothing needs saying. */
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
