import type { FeatureCard, FeaturePhase } from "@shelf/ui-contract/feature";
import type { FeatureTask } from "@shelf/ui-contract/review";

type Tone = "neutral" | "info" | "ok" | "warn" | "bad";
type StepState = "done" | "now" | "waiting" | "failed" | "todo";

export interface FeatureRow {
  id: string;
  title: string;
  line: string;
  tone?: Tone | undefined;
  aside: string;
  path: { id: string; label: string; state: StepState }[];
  review: boolean;
  broken?: string | undefined;
  facts: { id: string; label: string; value: string }[];
  tasks: { key: string; title: string; said: string; tone: Tone | undefined }[];
}

export interface FeaturesSaid {
  headline: string;
  waiting: FeatureRow[];
  going: FeatureRow[];
  merged: FeatureRow[];
}

const PHASES: { id: FeaturePhase; label: string }[] = [
  { id: "shaping", label: "Shaping" },
  { id: "building", label: "Building" },
  { id: "checking", label: "Checking" },
  { id: "review", label: "Your review" },
  { id: "merged", label: "You merge" },
];

const TASK_SAID: Record<FeatureTask["state"], string> = {
  waiting: "Waits for an earlier subtask",
  ready: "Ready to start",
  running: "Running",
  built: "Built, waiting to merge",
  parked: "Stuck",
  merged: "Merged",
  deferred: "Left out of this feature",
};

const count = (n: number, one: string, many: string): string => `${n} ${n === 1 ? one : many}`;
const cap = (s: string): string => `${s.charAt(0).toUpperCase()}${s.slice(1)}`;

const isBroken = (c: FeatureCard): boolean => c.broken !== undefined;
const waitsForOwner = (c: FeatureCard): boolean => isBroken(c) || c.phase === "review" || Boolean(c.needs) || c.tasks.stuck > 0;

function pathOf(c: FeatureCard): FeatureRow["path"] {
  const at = PHASES.findIndex((p) => p.id === c.phase);
  const here: StepState = waitsForOwner(c) ? "waiting" : "now";
  return PHASES.map((p, i) => {
    if (c.phase === "merged" || i < at) {
      return { ...p, state: "done" as const };
    }
    return { ...p, state: i === at ? here : ("todo" as const) };
  });
}

function buildingSaid(c: FeatureCard): string {
  const t = c.tasks;
  const bits = [
    t.running > 0 ? `${count(t.running, "subtask is", "subtasks are")} running` : "",
    t.waiting > 0 ? `${t.waiting} waiting` : "",
  ].filter(Boolean);
  return bits.length > 0 ? cap(bits.join(", ")) : "No subtask is running now";
}

const PHASE_SAID: Record<FeaturePhase, (c: FeatureCard) => string> = {
  shaping: () => "Being shaped into a plan",
  building: buildingSaid,
  checking: () => "All subtasks are merged. The whole feature is being checked",
  review: () => "Ready for your review",
  merged: () => "Merged",
};

function lineOf(c: FeatureCard): string {
  const base = PHASE_SAID[c.phase](c);
  if (c.phase === "review") {
    return c.needs ? `${base}. ${cap(c.needs)}` : base;
  }
  return c.needs ? cap(c.needs) : base;
}

function toneOf(c: FeatureCard): Tone | undefined {
  if (c.tasks.stuck > 0) {
    return "bad";
  }
  return waitsForOwner(c) ? "info" : undefined;
}

function asideOf(c: FeatureCard): string {
  return c.tasks.total === 0 ? "Not split into subtasks yet" : `${c.tasks.merged} of ${count(c.tasks.total, "subtask", "subtasks")} merged`;
}

function costSaid(c: FeatureCard): string {
  if (c.cost === null) {
    return "Not priced";
  }
  return c.budgetUsd ? `$${c.cost.toFixed(2)} of a $${c.budgetUsd.toFixed(2)} limit` : `$${c.cost.toFixed(2)}`;
}

function factsOf(c: FeatureCard): FeatureRow["facts"] {
  const t = c.tasks;
  const parts = [
    `${t.merged} merged`,
    t.running > 0 ? `${t.running} running` : "",
    t.stuck > 0 ? `${t.stuck} stuck` : "",
    t.waiting > 0 ? `${t.waiting} waiting` : "",
  ];
  return [
    ...(t.total > 0 ? [{ id: "tasks", label: "Subtasks", value: parts.filter(Boolean).join(", ") }] : []),
    ...(c.proven ? [{ id: "proven", label: "Promises proven", value: `${c.proven.done} of ${c.proven.total}` }] : []),
    { id: "cost", label: "Cost so far", value: costSaid(c) },
    { id: "id", label: "Feature", value: c.id },
  ];
}

const TASK_TONE: Partial<Record<FeatureTask["state"], Tone>> = { parked: "bad", running: "info", merged: "ok" };

const shortKey = (feature: string, key: string): string => (key.startsWith(`${feature}/`) ? key.slice(feature.length + 1) : key);

function brokenRow(c: FeatureCard): FeatureRow {
  return {
    id: c.id,
    title: c.title || c.id,
    line: "Broken: the factory cannot read it",
    tone: "bad",
    aside: "",
    path: [],
    review: false,
    broken: c.broken ?? "",
    facts: [{ id: "id", label: "Feature", value: c.id }],
    tasks: [],
  };
}

function rowOf(c: FeatureCard, tasks: FeatureTask[]): FeatureRow {
  if (isBroken(c)) {
    return brokenRow(c);
  }
  return {
    id: c.id,
    title: c.title,
    line: lineOf(c),
    tone: toneOf(c),
    aside: asideOf(c),
    path: pathOf(c),
    review: c.phase === "review",
    facts: factsOf(c),
    tasks: tasks.map((t) => ({ key: shortKey(c.id, t.key), title: t.title, said: TASK_SAID[t.state], tone: TASK_TONE[t.state] })),
  };
}

const ORDER = (c: FeatureCard): number => {
  if (c.phase === "review" && !isBroken(c)) {
    return 0;
  }
  return c.tasks.stuck > 0 || isBroken(c) ? 2 : 1;
};

function headlineOf(cards: FeatureCard[]): string {
  const review = cards.filter((c) => c.phase === "review" && !isBroken(c)).length;
  const other = cards.filter((c) => (c.phase !== "review" || isBroken(c)) && c.phase !== "merged" && waitsForOwner(c)).length;
  if (review + other === 0) {
    return cards.length === 0 ? "No features yet." : "No feature needs you.";
  }
  const first = review > 0 ? `${count(review, "feature is", "features are")} ready for your review.` : "";
  const second = other > 0 ? `${other} ${review > 0 ? "more " : ""}${other === 1 ? "needs" : "need"} you.` : "";
  return [first, second].filter(Boolean).join(" ");
}

export function featuresOf(cards: FeatureCard[], tasks: Record<string, FeatureTask[]> = {}): FeaturesSaid {
  const row = (c: FeatureCard) => rowOf(c, tasks[c.id] ?? []);
  const open = cards.filter((c) => c.phase !== "merged");
  return {
    headline: headlineOf(cards),
    waiting: open
      .filter(waitsForOwner)
      .sort((a, b) => ORDER(a) - ORDER(b))
      .map(row),
    going: open.filter((c) => !waitsForOwner(c)).map(row),
    merged: cards.filter((c) => c.phase === "merged").map(row),
  };
}
