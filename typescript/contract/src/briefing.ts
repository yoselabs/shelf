export interface WorkflowRef {
  name: string;
  version: number;
  hash?: string | undefined;
  parent?: number | undefined;
  isDefault: boolean;
  stages: { id: string; label: string }[];
  experiment?: { id: string; name: string; arm: string } | undefined;
}

export type Stop =
  "queue" | "setup" | "stage" | "answer" | "quota" | "look" | "landing" | "landed" | "failed" | "stopped" | "replaced" | "parked";
export interface Position {
  stop: Stop;
  stage?: string | undefined;
  attempt: number;
  maxAttempts?: number | undefined;
  since: number;
  waitsOn?: string | undefined;
  wentBack?: number | undefined;
  done?: string[] | undefined;
  failed?: boolean | undefined;
}

export interface StageUse {
  stage: string;
  attempt: number;
  state: "running" | "ok" | "failed" | "skipped";
  from: number;
  to?: number | undefined;
  activeSec: number | null;
  freshTokens: number | null;
  costUsd: number | null;
}

export interface Wait {
  kind: "queue" | "setup" | "answer" | "quota" | "silent" | "look" | "landing";
  from: number;
  to?: number | undefined;
}

export interface Usual {
  p50: number;
  p90: number;
}
export interface Baseline {
  basis: "version" | "parent" | "cap" | "none";
  n: number;
  fromVersion?: number | undefined;
  run: { activeSec?: Usual | undefined; freshTokens?: Usual | undefined; costUsd?: Usual | undefined };
  stages: Record<string, { activeSec?: Usual | undefined; freshTokens?: Usual | undefined }>;
}

export interface RunLine {
  id: string;
  ticket: { id: string; title: string };
  slot?: string | undefined;
  pool?: string | undefined;
  can?: ("stop" | "retry")[] | undefined;
  doing?: { now: string; said?: string | undefined; saidAt?: number | undefined } | undefined;
  stopCost?: { keeps: string[]; loses: string[] } | undefined;
  mode?: "pool" | "fresh" | undefined;
  plan?: string | undefined;
  model?: string | undefined;
  workflow: WorkflowRef;
  position: Position;
  startedAt?: number | undefined;
  activeSec: number | null;
  freshTokens: number | null;
  workTokens?: number | null | undefined;
  costUsd: number | null;
  cap?: { freshTokens?: number | undefined; usd?: number | undefined; activeSec?: number | undefined; attempts?: number | undefined };
  baseline?: Baseline | undefined;
  stagesUsed?: StageUse[] | undefined;
  waits?: Wait[] | undefined;
  expectedEndAt?: number | undefined;
  warnings?: string[] | undefined;
}

export type WarningKind = "burn" | "slow" | "retry_loop" | "stuck" | "quota" | "same_failure" | "preflight" | (string & {});
export type WarningAction = "stop" | "park" | "retry" | "hold_queue" | "open_workflow";
export interface Evidence {
  label: string;
  run?: string | undefined;
  stage?: string | undefined;
  attempt?: number | undefined;
  eventId?: string | undefined;
  chip?: "time" | "tokens" | "failed" | "attempts" | "usual" | undefined;
}
export interface Warning {
  id: string;
  kind: WarningKind;
  severity: "warn" | "bad";
  scope: "run" | "workflow" | "plan" | "slot" | "factory";
  run?: string | undefined;
  stage?: string | undefined;
  plan?: string | undefined;
  runs?: string[] | undefined;
  since: number;
  value?: number | undefined;
  usual?: number | undefined;
  p90?: number | undefined;
  unit?: "tokens" | "usd" | "sec" | "attempts" | "pct" | "count" | undefined;
  text: string;
  score: number;
  evidence: Evidence[];
  actions: WarningAction[];
  dismissed?: { at: number; value?: number | undefined; verdict: "expected" | "real" } | undefined;
}

export const WARNING_ICON: Record<string, string> = {
  burn: "🪙",
  slow: "🐢",
  retry_loop: "🔁",
  stuck: "🧊",
  quota: "🔋",
  same_failure: "♻️",
  preflight: "🛫",
};
export const warningIcon = (k: WarningKind): string => WARNING_ICON[k] ?? "⚠";
export const ACTION_LABEL: Record<WarningAction, string> = {
  stop: "⏹ Stop",
  park: "⏸ Park",
  retry: "↻ Retry",
  hold_queue: "⏸ Hold",
  open_workflow: "✎ Workflow",
};

export function rankWarnings(ws: Warning[]): { w: Warning; more: number }[] {
  const open = ws.filter((w) => !w.dismissed);
  const byRun = new Map<string, Warning[]>();
  for (const w of open) {
    byRun.set(w.run ?? w.id, [...(byRun.get(w.run ?? w.id) ?? []), w]);
  }
  const sev = (w: Warning) => (w.severity === "bad" ? 0 : 1);
  const cmp = (a: Warning, b: Warning) =>
    sev(a) - sev(b) || (a.kind === "preflight" ? 1 : 0) - (b.kind === "preflight" ? 1 : 0) || b.score - a.score || a.since - b.since;
  return [...byRun.values()]
    .flatMap((v) => {
      const w = [...v].sort(cmp)[0];
      return w ? [{ w, more: v.length - 1 }] : [];
    })
    .sort((a, b) => cmp(a.w, b.w));
}

export function reopened(w: Warning, now: Warning): boolean {
  if (!w.dismissed) {
    return false;
  }
  if (w.severity === "warn" && now.severity === "bad") {
    return true;
  }
  return w.dismissed.value !== undefined && now.value !== undefined && now.value >= w.dismissed.value * 1.5;
}

export function burnRatio(r: RunLine): number | null {
  const u = r.baseline?.run.freshTokens?.p50;
  if (r.freshTokens === null || !u) {
    return null;
  }
  return r.freshTokens / u;
}

export interface Dot {
  id: string;
  mark: "done" | "now" | "todo" | "failed";
  attempt: number;
  wait?: "answer" | "quota" | "stuck" | undefined;
}
export function trackDots(r: RunLine, stuck = false): Dot[] {
  const p = r.position;
  const done = new Map<string, number>();
  for (const s of p.done ?? []) {
    done.set(s, (done.get(s) ?? 0) + 1);
  }
  const ids = r.workflow.stages.map((s) => s.id);
  const nowIdx = p.stage ? ids.indexOf(p.stage) : -1;
  return ids.map((id, i) => dotFor(p, id, { isNow: i === nowIdx, before: nowIdx >= 0 && i < nowIdx, stuck }, done));
}

function dotFor(p: RunLine["position"], id: string, at: { isNow: boolean; before: boolean; stuck: boolean }, done: Map<string, number>) {
  const { isNow, before, stuck } = at;
  if ((p.stop === "failed" || p.stop === "parked") && isNow) {
    return { id, mark: "failed" as const, attempt: p.attempt };
  }
  if (isNow && ["stage", "answer", "quota"].includes(p.stop)) {
    return { id, mark: "now" as const, attempt: p.attempt, wait: waitKind(p.stop, stuck) };
  }
  const reached = ["look", "landing", "landed"].includes(p.stop) || before || done.has(id);
  return { id, mark: reached ? ("done" as const) : ("todo" as const), attempt: done.get(id) ?? 1 };
}

export interface DayCounts {
  running: number;
  needs: number;
  off: number;
  waitingQuota: number;
  wakeAt?: number | undefined;
  queued: number;
  landed: number;
  sentBack: number;
  costUsd: number | null;
  freshTokens: number | null;
}
export function fmtFresh(n: number | null): string {
  if (n === null) {
    return "?";
  }
  if (n >= 1e6) {
    return `${(n / 1e6).toFixed(1)}M`;
  }
  return n >= 1e3 ? `${Math.round(n / 1e3)}k` : `${n}`;
}
export const fmtUsd = (n: number | null): string => (n === null ? "$?" : `$${n.toFixed(2)}`);
export const fmtDur = (sec: number | null): string => {
  if (sec === null) {
    return "?";
  }
  const s = Math.round(sec);
  if (s < 60) {
    return `${s}s`;
  }
  const m = Math.floor(s / 60);
  if (m < 60) {
    return `${m}m`;
  }
  const h = Math.floor(m / 60);
  return `${h}h ${String(m % 60).padStart(2, "0")}m`;
};

const quotaText = (c: DayCounts): string =>
  `${c.waitingQuota} 💤${c.wakeAt ? ` until ${new Date(c.wakeAt * 1000).toTimeString().slice(0, 5)}` : ""}`;

function landedText(c: DayCounts, sinceLabel: string | undefined): string {
  const bits = [c.landed ? `${c.landed} ✅` : "", c.sentBack ? `${c.sentBack} ↩` : ""].filter(Boolean).join(", ");
  return `${sinceLabel ? `since ${sinceLabel}: ` : ""}${bits}`;
}

function spentText(c: DayCounts): string {
  return [c.costUsd === null ? "" : fmtUsd(c.costUsd), c.freshTokens === null ? "" : fmtFresh(c.freshTokens)].filter(Boolean).join(" · ");
}

export function sentence(c: DayCounts, sinceLabel?: string): string {
  const parts = [
    c.running ? `${c.running} running` : "",
    c.needs ? `${c.needs} need you` : "",
    c.off ? `${c.off} look off` : "",
    c.waitingQuota ? quotaText(c) : "",
    c.queued ? `${c.queued} ⏳` : "",
    c.landed || c.sentBack ? landedText(c, sinceLabel) : "",
    spentText(c),
    c.needs || c.off ? "" : "all quiet",
  ];
  return parts.filter(Boolean).join(" · ");
}

function waitKind(stop: string, stuck: boolean): "answer" | "quota" | "stuck" | undefined {
  if (stop === "answer" || stop === "quota") {
    return stop;
  }
  return stuck ? "stuck" : undefined;
}
