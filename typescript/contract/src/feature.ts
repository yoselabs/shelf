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
