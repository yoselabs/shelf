import type { LimitMeter, LimitWindow } from "@shelf/ui-contract";
import type { RunLine } from "@shelf/ui-contract/briefing";
import { when } from "./words";

type Tone = "neutral" | "info" | "ok" | "warn" | "bad";

export interface Plan {
  id: string;
  name: string;
  harness?: string | undefined;
  locked?: boolean | undefined;
  pct: number | null;
  resetsAt?: number | undefined;
  windows?: LimitWindow[] | undefined;
  meters?: LimitMeter[] | undefined;
  unused?: boolean | undefined;
  unavailable?: string | undefined;
}

export interface PlanSaid {
  id: string;
  name: string;
  state: "open" | "limited" | "closed" | "off";
  label: string;
  tone: Tone;
  sentence: string;
  effect: string;
  until?: number | undefined;
}

export interface LimitGroup {
  id: string;
  label: string;
  plans: PlanSaid[];
}

export interface LimitsSaid {
  groups: LimitGroup[];
  grouped: boolean;
  whole: string | null;
}

const HARNESS_SAID: Record<string, string> = { claude: "Claude", codex: "Codex", opencode: "OpenCode", pi: "Pi" };
const OTHER = "other";

const harnessSaid = (id: string): string =>
  HARNESS_SAID[id] ?? (id === OTHER ? "Other plans" : `${id.charAt(0).toUpperCase()}${id.slice(1)}`);

const low = (s: string): string => s.trim().toLowerCase();

export function samePlan(runPlan: string | undefined, plan: Plan): boolean {
  if (!runPlan) {
    return false;
  }
  const want = low(runPlan);
  const name = low(plan.name);
  return want === name || want === low(plan.id) || name.endsWith(` ${want}`) || want.endsWith(` ${name}`);
}

export const planName = (name: string): string =>
  /^[a-z][a-z0-9 -]*$/.test(name) ? `${name.charAt(0).toUpperCase()}${name.slice(1)}` : name;

const waitsFor = (plan: Plan, runs: RunLine[]): RunLine[] => runs.filter((r) => r.position.stop === "quota" && samePlan(r.plan, plan));

function closure(plan: Plan, now: number): { closed: boolean; until?: number | undefined } {
  const open = (plan.windows ?? []).filter((w) => w.scope === "plan" && w.resetsAt > now);
  if (open.length > 0) {
    return { closed: true, until: Math.max(...open.map((w) => w.resetsAt)) };
  }
  return plan.locked ? { closed: true, until: plan.resetsAt } : { closed: false };
}

const until = (t: number | undefined, now: number): string => (t ? ` until ${when(t, now)}` : "");

const runsSaid = (n: number): string => `${n} run${n === 1 ? " waits" : "s wait"} for it.`;

function modelsSaid(plan: Plan, now: number): string[] {
  return (plan.windows ?? [])
    .filter((w) => w.scope === "model" && w.resetsAt > now)
    .map((w) => `${w.model ?? w.label} is limited${until(w.resetsAt, now)}.`);
}

function openSaid(plan: Plan, now: number): string {
  const meters = plan.meters ?? [];
  if (meters.length === 0) {
    return "It does not report how much is used.";
  }
  return meters.map((m) => `${Math.round(m.usedPct)}% of the ${m.window} was used at ${when(m.at, now)}.`).join(" ");
}

export function planSaid(plan: Plan, runs: RunLine[], now: number): PlanSaid {
  const c = closure(plan, now);
  const waiting = waitsFor(plan, runs).length;
  const base = { id: plan.id, name: planName(plan.name) };
  if (plan.unavailable !== undefined) {
    return {
      ...base,
      state: "off",
      label: "Not available",
      tone: "warn",
      sentence: `It cannot be used here: ${plan.unavailable}.`,
      effect: "",
    };
  }
  if (plan.unused) {
    return {
      ...base,
      state: "open",
      label: "Not used yet",
      tone: "neutral",
      sentence: "No run has used it on this machine yet.",
      effect: "",
    };
  }
  if (c.closed) {
    return {
      ...base,
      state: "closed",
      label: "Used up",
      tone: "bad",
      sentence: `Used up${until(c.until, now)}.`,
      effect: waiting > 0 ? runsSaid(waiting) : "No run is waiting for it.",
      until: c.until,
    };
  }
  const models = modelsSaid(plan, now);
  if (models.length > 0) {
    return {
      ...base,
      state: "limited",
      label: "Partly limited",
      tone: "warn",
      sentence: models.join(" "),
      effect: "Its other models go on.",
    };
  }
  return { ...base, state: "open", label: "Open", tone: "neutral", sentence: openSaid(plan, now), effect: "" };
}

function wholeSaid(all: PlanSaid[], now: number): string | null {
  const usable = all.filter((p) => p.state !== "off");
  if (usable.length === 0 || usable.some((p) => p.state !== "closed")) {
    return null;
  }
  const times = all.flatMap((p) => (p.until ? [p.until] : []));
  const first = times.length > 0 ? Math.min(...times) : undefined;
  const which = all.length === 1 ? "The plan is used up." : "Every plan is used up.";
  return `${which} Nothing new can start${until(first, now)}.`;
}

function withOthers(group: LimitGroup, groups: LimitGroup[]): LimitGroup {
  const going = groups.filter((g) => g !== group && g.plans.some((p) => p.state !== "closed" && p.state !== "off")).map((g) => g.label);
  if (going.length === 0) {
    return group;
  }
  const add = `${going.join(" and ")} runs go on.`;
  return { ...group, plans: group.plans.map((p) => (p.state === "closed" ? { ...p, effect: `${p.effect} ${add}` } : p)) };
}

export function limitsSaid(plans: Plan[], runs: RunLine[], now: number): LimitsSaid {
  const ids = [...new Set(plans.map((p) => p.harness ?? OTHER))];
  const plain = ids.map((id): LimitGroup => {
    const mine = plans.filter((p) => (p.harness ?? OTHER) === id);
    return { id, label: harnessSaid(id), plans: mine.map((p) => planSaid(p, runs, now)) };
  });
  const whole = wholeSaid(
    plain.flatMap((g) => g.plans),
    now,
  );
  return { groups: whole ? plain : plain.map((g) => withOthers(g, plain)), grouped: ids.length > 1, whole };
}

const OVER = new Set(["look", "landing", "landed", "failed", "stopped"]);
const goesOn = (run: RunLine): string =>
  OVER.has(run.position.stop) ? "" : " This run is still going and will wait if it needs the plan before then.";

export function runLimit(run: RunLine, plans: Plan[], now: number): { text: string; tone: Tone } | null {
  if (!run.plan) {
    return null;
  }
  const plan = plans.find((p) => samePlan(run.plan, p));
  if (!plan) {
    return { text: planName(run.plan), tone: "neutral" };
  }
  const said = planSaid(plan, [], now);
  if (said.state === "open") {
    return { text: planName(plan.name), tone: "neutral" };
  }
  const waits = run.position.stop === "quota" ? " This run waits for it." : goesOn(run);
  const lead =
    said.state === "closed" ? `${planName(plan.name)} is used up${until(said.until, now)}.` : `${planName(plan.name)}: ${said.sentence}`;
  return { text: `${lead}${waits}`, tone: said.tone };
}
