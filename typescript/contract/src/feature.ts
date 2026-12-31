import { type FeatureView, isSettled, pointState } from "./review";

// A feature on the board: one card, its subtasks only as progress inside it.

export type FeaturePhase = "shaping" | "building" | "checking" | "review" | "merged";
export const FEATURE_PHASES: FeaturePhase[] = ["shaping", "building", "checking", "review", "merged"];

export interface SubtaskCounts {
  total: number;
  merged: number;
  running: number;
  stuck: number;
  waiting: number;
}

export interface FeatureCard {
  id: string;
  title: string;
  phase: FeaturePhase;
  tasks: SubtaskCounts;
  /** Acceptance points proven out of all. Unknown while shaping. */
  proven?: { done: number; total: number } | undefined;
  cost: number | null;
  budgetUsd?: number | undefined;
  /** One line for the owner when something needs him: a question, a stuck task. */
  needs?: string | undefined;
}

/** "5 of 8 merged · 1 stuck": the text of a card's progress, worked out from the counts and nothing else. */
export function progressText(t: SubtaskCounts): string {
  const bits = [`${t.merged} of ${t.total} merged`];
  if (t.stuck > 0) {
    bits.push(`${t.stuck} stuck`);
  }
  if (t.running > 0) {
    bits.push(`${t.running} running`);
  }
  if (t.waiting > 0) {
    bits.push(`${t.waiting} waiting`);
  }
  return bits.join(" · ");
}

const PHASE_OF: Record<string, FeaturePhase> = {
  shaping: "shaping",
  planning: "shaping",
  building: "building",
  checking: "checking",
  proving: "checking",
  ready_for_review: "review",
  merged: "merged",
};

/** The board card of a feature, worked out from its view: subtasks only as counts, promises as proven of total. */
export function cardOf(view: FeatureView): FeatureCard {
  const n = (...k: string[]) => view.tasks.filter((t) => k.includes(t.state)).length;
  const settled = view.spec.points.filter((p) => isSettled(pointState(view, p))).length;
  const open = view.spec.points.length - settled;
  const phase = PHASE_OF[view.state] ?? "building";
  const cost = view.tasks.reduce<number | null>((sum, t) => (t.cost == null ? sum : (sum ?? 0) + t.cost), null);
  return {
    id: view.id,
    title: view.title,
    phase,
    tasks: {
      total: view.tasks.length,
      merged: n("merged", "deferred"),
      running: n("running"),
      stuck: n("parked"),
      waiting: n("waiting", "ready"),
    },
    ...(phase === "review" || phase === "merged" ? { proven: { done: settled, total: view.spec.points.length } } : {}),
    cost,
    ...(phase === "review" && open > 0 ? { needs: `${open} promise${open === 1 ? "" : "s"} not proven` } : {}),
  };
}
