import { must } from "./must";
import type { QuotaWait } from "./quota";

export interface Quota {
  label: string;
  remaining: number | null;
  total: number | null;
  resetsAt?: number | undefined;
}

export type RunState = "running" | "done" | "failed" | "stuck" | "hold" | "waiting";

export interface RunCard {
  id: string;
  title: string;
  lane: Lane;
  slot?: string | undefined;
  cost: number | null;
  budgetUsd?: number | undefined;
  failedNode?: string | undefined;
  swim?: string | undefined;
  health?: Health | undefined;
  elapsedSec?: number | undefined;
  failed?: number | undefined;
  wait?: QuotaWait | undefined;
  attention?: { kind: "failure" | "question"; at: number }[];
}
export type Lane = "ready" | "run" | "gate" | "hold" | "done" | "old";

export type ToolKind = "read" | "edit" | "search" | "test" | "web" | "git" | "run";
export type GroupStatus = "running" | "done" | "failed";

export interface TranscriptEvent {
  type: "user" | "assistant" | "tool" | "result" | "error" | "system" | "subagent";
  text: string;
  ts?: number | undefined;
  node?: string | undefined;
  attempt?: number | undefined;
  kind?: ToolKind | undefined;
  id?: string | undefined;
  parent?: string | undefined;
  status?: GroupStatus | undefined;
  cost?: number | null | undefined;
  ok?: boolean | undefined;
  ms?: number | undefined;
  tokens?: number | undefined;
  tok?: { in: number | null; cached: number | null; out: number | null };
  exit?: number | undefined;
}

export interface JournalEntry {
  run: string;
  fingerprint: { stage: string; version: string; input: string };
  value: string;
  at: number;
}

export const SLOT_NODE = "__slot__";

function jobEvents(e: JournalEntry, node: string, attempt: number): TranscriptEvent[] {
  try {
    const v = JSON.parse(e.value) as { ok: boolean; output: string };
    const head: TranscriptEvent = { type: "tool", text: `${node} (attempt ${attempt})`, ts: e.at, node, attempt };
    const lines = String(v.output)
      .split("\n")
      .map((line): TranscriptEvent => ({ type: v.ok ? "result" : "error", text: line, ts: e.at, node, attempt }));
    return [head, ...lines];
  } catch {
    return [{ type: "system", text: `${node}: ${e.value}`, ts: e.at }];
  }
}

export function project(entries: JournalEntry[]): TranscriptEvent[] {
  const out: TranscriptEvent[] = [];
  const seen = new Map<string, number>();
  for (const e of [...entries].sort((a, b) => a.at - b.at)) {
    const node = e.fingerprint.stage;
    if (node === SLOT_NODE) {
      out.push({ type: "system", text: `leased ${e.value}`, ts: e.at });
      continue;
    }
    const attempt = (seen.get(node) ?? 0) + 1;
    seen.set(node, attempt);
    out.push(...jobEvents(e, node, attempt));
  }
  return out;
}

export type NeedKind = "question" | "stuck" | "gate";
export interface HoldQuestion {
  id: string;
  run: string;
  prompt: string;
  options: string[];
  answer?: string | undefined;
  kind?: NeedKind | undefined;
  since?: number | undefined;
  context?: string | undefined;
  effects?: Record<string, string> | undefined;
  freeText?: boolean | undefined;
  step?: string | undefined;
}

export interface RunNeed {
  id: string;
  title: string;
  health: Health;
  silentSince: number;
  failedGate?: string | undefined;
  gateAt?: number | undefined;
}

export function needsYou(questions: HoldQuestion[], runs: RunNeed[], now: number): HoldQuestion[] {
  const out: HoldQuestion[] = [];
  for (const r of runs) {
    if (r.health === "stuck") {
      out.push({
        id: `stuck-${r.id}`,
        run: r.id,
        kind: "stuck",
        since: r.silentSince,
        options: ["Open", "Retry", "Stop"],
        prompt: `${r.title} may be stuck: no activity for ${Math.round(now - r.silentSince)} s.`,
      });
    }
    if (r.failedGate) {
      out.push({
        id: `gate-${r.id}`,
        run: r.id,
        kind: "gate",
        since: r.gateAt,
        options: ["Open", "Retry"],
        step: r.failedGate,
        prompt: `The ${r.failedGate} step failed.`,
      });
    }
  }
  const order = { stuck: 0, gate: 1, question: 2 } as const;
  const qs = questions.filter((q) => q.answer === undefined).map((q) => ({ ...q, kind: q.kind ?? ("question" as const) }));
  return [...out, ...qs].sort((a, b) => order[must(a.kind)] - order[must(b.kind)] || (a.since ?? now) - (b.since ?? now));
}

export interface CostRow {
  run: string;
  spent: number | null;
  budgetUsd?: number | undefined;
}

export function totalSpent(rows: CostRow[]): { known: number; unknown: number } {
  let known = 0;
  let unknown = 0;
  for (const r of rows) {
    if (r.spent === null) {
      unknown++;
    } else {
      known += r.spent;
    }
  }
  return { known, unknown };
}

export interface Problem {
  id: string;
  severity: "warn" | "bad";
  title: string;
  detail: string;
  items?: string[] | undefined;
}

function failureLine(v: FailedCommand[]): string {
  const c = v.at(-1);
  if (!c) {
    return "";
  }
  const times = v.length > 1 ? ` ×${v.length}` : "";
  const exit = c.exit === undefined ? "" : ` (exit ${c.exit})`;
  return `${c.text}${times}${exit}${c.note ? ` · ${c.note}` : ""}`;
}

function failedCommands(s: RunStatus): Problem[] {
  const f = s.commands.failed;
  const rate = failureRate(s.commands);
  const byText = new Map<string, FailedCommand[]>();
  for (const c of s.commands.failures ?? []) {
    byText.set(c.text, [...(byText.get(c.text) ?? []), c]);
  }
  const repeated = [...byText.values()].some((v) => v.length >= 2);
  const streak = (rate ?? 0) > 0.3 && s.commands.total >= 10;
  if (f === 0 || rate === null || !(streak || (s.commands.recentFailed ?? 0) >= 3 || repeated)) {
    return [];
  }
  return [
    {
      id: "failed-commands",
      severity: rate > 0.3 ? "bad" : "warn",
      title: `${f} of ${s.commands.total} commands failed`,
      detail:
        "A command that exits with an error. Some failures are normal while testing; a streak or the same command failing again means the agent is guessing.",
      items: [...byText.values()].map(failureLine),
    },
  ];
}

function stuckProblem(s: RunStatus, now: number): Problem[] {
  return [
    {
      id: "stuck",
      severity: "bad",
      title: "No activity for a long time",
      detail: `Nothing for ${Math.round(now - s.lastEventAt)} s${s.running ? ` while running ${s.running.text}` : ""}. It may be waiting on something that never finishes.`,
    },
  ];
}

function contextProblem(s: RunStatus): Problem[] {
  const ctx = contextShare(s.context);
  if (ctx === null || ctx <= 0.9) {
    return [];
  }
  return [
    {
      id: "context",
      severity: "bad",
      title: `Context ${Math.round(ctx * 100)}% full`,
      detail: `${s.context.used} of ${s.context.max} tokens. Near the limit the harness compacts the conversation and the agent forgets detail.`,
    },
  ];
}

function quotaProblems(s: RunStatus): Problem[] {
  const out: Problem[] = [];
  for (const q of s.quota ?? []) {
    const left = q.remaining === null || !q.total ? 1 : q.remaining / q.total;
    if (left < 0.25) {
      out.push({
        id: `quota-${q.label}`,
        severity: left < 0.1 ? "bad" : "warn",
        title: `${q.label}: ${Math.round(left * 100)}% left`,
        detail: "Capacity left on the license this agent runs under.",
      });
    }
  }
  return out;
}

function budgetProblem(s: RunStatus): Problem[] {
  if (s.budgetUsd === undefined || s.costUsd === null || s.costUsd < s.budgetUsd * 0.8) {
    return [];
  }
  return [
    {
      id: "budget",
      severity: s.costUsd >= s.budgetUsd ? "bad" : "warn",
      title: `Spent $${s.costUsd.toFixed(2)} of $${s.budgetUsd.toFixed(2)}`,
      detail: "Run budget.",
    },
  ];
}

export function problems(s: RunStatus, now: number, h: Health): Problem[] {
  const out = [
    ...failedCommands(s),
    ...(h === "stuck" ? stuckProblem(s, now) : []),
    ...contextProblem(s),
    ...quotaProblems(s),
    ...budgetProblem(s),
  ];
  return out.sort((a, b) => Number(b.severity === "bad") - Number(a.severity === "bad"));
}

export interface Ticket {
  id: string;
  title: string;
  status: string;
  description: string;
  acceptance: { text: string; done: boolean }[];
  labels?: string[] | undefined;
  blockedBy?: string[] | undefined;
  links?: { title: string; url: string }[];
}

export function ticketProgress(t: Ticket): { done: number; total: number } {
  return { done: t.acceptance.filter((a) => a.done).length, total: t.acceptance.length };
}

export type SlotState = "starting" | "running" | "stuck" | "look" | "free" | "idle" | "held" | "waiting";

export interface FloorSlot {
  id: string;
  name: string;
  lane: string;
  state: SlotState;
  ticket?: { id: string; title: string; feature?: string | undefined };
  doing?: string | undefined;
  since?: number | undefined;
  idleWhy?: string | undefined;
  startup?: string | undefined;
  problems?: number | undefined;
  wait?: QuotaWait | undefined;
}

export interface LimitWindow {
  scope: "plan" | "model";
  model?: string | undefined;
  label: string;
  resetsAt: number;
}

export interface LimitMeter {
  window: string;
  usedPct: number;
  at: number;
  resetsAt?: number | undefined;
}

export interface CapacityLane {
  id: string;
  name: string;
  harness?: string | undefined;
  windows?: LimitWindow[] | undefined;
  meters?: LimitMeter[] | undefined;
  plan?: string | undefined;
  model?: string | undefined;
  state: "ok" | "watch" | "locked" | "unavailable";
  unused?: boolean | undefined;
  note?: string | undefined;
  windowPct: number | null;
  forecastPct?: number | null | undefined;
  windowLabel?: string | undefined;
  resetsAt?: number | undefined;
  weekPct?: number | null | undefined;
  lockedUntil?: number | undefined;
  forecast?: string | undefined;
  slots: string[];
  running: string[];
  waiting: string[];
  statusAt?: number | undefined;
  order?: number | undefined;
  role?: "in-use" | "next" | "standby" | "exhausted" | undefined;
  exhaustedUntil?: number | null | undefined;
  launches?: number | undefined;
  tokens?: number | null | undefined;
  usageKnown?: boolean | undefined;
}

export const STALE_LANE_S = 3600;
export function laneStale(l: CapacityLane, now: number): boolean {
  return l.statusAt !== undefined && now - l.statusAt > STALE_LANE_S;
}
export function lanesSorted(ls: CapacityLane[]): CapacityLane[] {
  if (ls.some((l) => l.order !== undefined)) {
    return [...ls].sort((a, b) => (a.order ?? 1e9) - (b.order ?? 1e9));
  }
  const rank = { locked: 0, watch: 1, ok: 2, unavailable: 3 } as const;
  return [...ls].sort((a, b) => rank[a.state] - rank[b.state] || (b.windowPct ?? 0) - (a.windowPct ?? 0));
}
export function floorCounts(slots: FloorSlot[]): { running: number; waiting: number; stuck: number; look: number; free: number } {
  const n = (...k: SlotState[]) => slots.filter((s) => k.includes(s.state)).length;
  return { running: n("starting", "running"), waiting: n("waiting"), stuck: n("stuck"), look: n("look"), free: n("free", "idle", "held") };
}

export function laneOf(state: RunState, hasGateNode = false): Lane {
  if (state === "done") {
    return "done";
  }
  if (state === "failed" || state === "stuck" || state === "hold") {
    return "hold";
  }
  return hasGateNode ? "gate" : "run";
}

export interface RunStatus {
  harness: string;
  model: string;
  license?: string | undefined;
  startedAt: number;
  lastEventAt: number;
  running?: { text: string; startedAt: number; p95?: number | undefined } | undefined;
  activeSec?: number | undefined;
  turns: { last: number | null; median: number | null };
  tokens: { input: number | null; output: number | null; cacheRead: number | null; cacheCreate: number | null };
  commands: { total: number; failed: number; recentFailed?: number | undefined; failures?: FailedCommand[] | undefined };
  budgetUsd?: number | undefined;
  costUsd: number | null;
  sessionCostUsd?: number | null | undefined;
  compactions: number | null;
  context: { used: number | null; max: number | null };
  quota?: Quota[] | undefined;
}

export interface FailedCommand {
  text: string;
  at: number;
  exit?: number | undefined;
  note?: string | undefined;
}

export type Health = "working" | "quiet" | "stuck" | "blocked" | "done";

export function cacheRatio(t: RunStatus["tokens"]): number | null {
  if (t.cacheRead === null) {
    return null;
  }
  const all = t.cacheRead + (t.cacheCreate ?? 0) + (t.input ?? 0);
  return all > 0 ? t.cacheRead / all : null;
}

export function failureRate(c: RunStatus["commands"]): number | null {
  return c.total > 0 ? c.failed / c.total : null;
}

export function contextShare(c: RunStatus["context"]): number | null {
  return c.used !== null && c.max ? c.used / c.max : null;
}

export function health(
  s: RunStatus,
  now: number,
  opts: {
    quietAfter?: number | undefined;
    stuckAfter?: number | undefined;
    done?: boolean | undefined;
    blocked?: boolean | undefined;
  } = {},
): Health {
  if (opts.done) {
    return "done";
  }
  if (opts.blocked) {
    return "blocked";
  }
  const patience = s.running ? 3 : 1;
  const typical = s.running?.p95 ?? 0;
  const silent = now - s.lastEventAt;
  if (silent >= Math.max((opts.stuckAfter ?? 120) * patience, 2 * typical)) {
    return "stuck";
  }
  if (silent >= Math.max((opts.quietAfter ?? 30) * patience, typical)) {
    return "quiet";
  }
  return "working";
}

export type RunControl =
  | { kind: "stop"; ticket: string }
  | { kind: "park"; ticket: string }
  | { kind: "resume"; ticket: string }
  | { kind: "retry"; ticket: string }
  | { kind: "steer"; ticket: string; text: string };

export interface ControlSink {
  send(control: RunControl): void;
}
