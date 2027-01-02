import type { Trial } from "@shelf/ui-compare";
import type { CapacityLane, CostRow, FloorSlot, HoldQuestion, RunCard, RunNeed, RunStatus, Ticket } from "@shelf/ui-contract";
import type { Warning } from "@shelf/ui-contract/briefing";
import { swallow } from "@shelf/ui-contract/must";
import type { QuotaWait } from "@shelf/ui-contract/quota";
import type { FeatureView } from "@shelf/ui-contract/review";
import type { LandingState } from "@shelf/ui-landing";
import type { Stage } from "@shelf/ui-stages";

export interface Snapshot {
  cards: RunCard[];
  slots: FloorSlot[];
  queue: { id: string; title: string }[];
  lanes: CapacityLane[];
  questions: HoldQuestion[];
  needRuns: RunNeed[];
  costs: CostRow[];
  tickets: Record<string, Ticket>;
  statuses: Record<string, RunStatus>;
  runs?: Record<string, { health?: string | undefined }> | undefined;
  stages?: Record<string, Stage[]> | undefined;
  waitingRuns?: (QuotaWait & { run: string })[] | undefined;
  landing?: LandingState | undefined;
  runLines?: import("@shelf/ui-contract/briefing").RunLine[] | undefined;
  warnings?: import("@shelf/ui-contract/briefing").Warning[] | undefined;
  cases?: { caseId: string; title: string; trials: Trial[] }[] | undefined;
  gates?: Record<string, import("@shelf/ui-contract/gate").GateRun> | undefined;
  spend?: Spend | undefined;
}

export interface Spend {
  since: number;
  usd: number;
  launches: number;
  unpriced: number;
  workTokens: number;
  usageUnknown: number;
}

function snapshotOf(j: Partial<Snapshot>, cards: RunCard[]): Snapshot {
  return {
    cards,
    slots: j.slots ?? [],
    queue: j.queue ?? [],
    lanes: j.lanes ?? [],
    questions: j.questions ?? [],
    needRuns: j.needRuns ?? [],
    costs: j.costs ?? [],
    tickets: j.tickets ?? {},
    statuses: j.statuses ?? {},
    stages: j.stages,
    waitingRuns: j.waitingRuns,
    landing: j.landing,
    cases: j.cases,
    gates: j.gates,
    spend: j.spend,
    runs: j.runs,
    runLines: j.runLines,
    warnings: normalizeWarnings(j.warnings),
  };
}

export async function fetchSnapshot(): Promise<Snapshot> {
  const r = await fetch("api/state", { cache: "no-store" });
  if (!r.ok) {
    throw new Error(`state: ${r.status}`);
  }
  const j = (await r.json()) as Partial<Snapshot>;
  if (!Array.isArray(j.cards)) {
    throw new Error("state: no cards");
  }
  return snapshotOf(j, j.cards);
}

export function subscribe(onState: (s: Snapshot) => void): () => void {
  const es = new EventSource("api/stream");
  es.addEventListener("state", (e) => {
    try {
      const j = JSON.parse((e as MessageEvent<string>).data) as Snapshot;
      if (Array.isArray(j.cards)) {
        onState({ ...j, warnings: normalizeWarnings(j.warnings) });
      }
    } catch (error) {
      swallow(error);
    }
  });
  return () => es.close();
}

class SessionRefused extends Error {}

async function sessionToken(): Promise<string> {
  const r = await fetch("api/session");
  if (!r.ok) {
    const said = (await r.text()).trim().slice(0, 300);
    throw new SessionRefused(said || `The factory refused this page (${r.status}).`);
  }
  return ((await r.json()) as { token: string }).token;
}

const refusedSaid = (error: unknown, otherwise: string): string => (error instanceof SessionRefused ? error.message : otherwise);

export async function sendIntent(body: {
  run: string;
  kind: "answer" | "approve" | "stop" | "retry" | "dismiss_warning" | "confirm_warning";
  id?: string | undefined;
  action?: string | undefined;
  question?: string | undefined;
  value?: string | undefined;
}): Promise<string> {
  try {
    const { token } = { token: await sessionToken() };
    const r = await fetch("api/intents", {
      method: "POST",
      headers: { "Content-Type": "application/json", "X-Yose-Token": token },
      body: JSON.stringify(body),
    });
    return r.ok ? "Sent. Waiting for the runner to confirm." : `The server refused it (${r.status}).`;
  } catch (error) {
    return refusedSaid(error, "The server is not answering.");
  }
}

export async function sendNewTask(text: string): Promise<{ ok: boolean; note: string }> {
  try {
    const { token } = { token: await sessionToken() };
    const r = await fetch("api/intents", {
      method: "POST",
      headers: { "Content-Type": "application/json", "X-Yose-Token": token },
      body: JSON.stringify({ kind: "new_task", text }),
    });
    return r.ok
      ? { ok: true, note: "Saved, not planned yet." }
      : { ok: false, note: `The factory refused it (${r.status}). Your words are still here.` };
  } catch (error) {
    return { ok: false, note: refusedSaid(error, "The factory is not answering. Your words are still here.") };
  }
}

interface ServerWarning {
  id: string;
  code: string;
  level: "notice" | "warn";
  run: string;
  node?: string | undefined;
  at: number;
  title: string;
  detail?: string | undefined;
  observed?: number | undefined;
  expected?: number | undefined;
  unit?: string | undefined;
  dismissed?: { at: number; verdict: "expected" | "real" } | undefined;
}
const UNIT: Record<string, "tokens" | "usd" | "sec" | "attempts" | "pct" | "count"> = {
  times: "count",
  usd: "usd",
  seconds: "sec",
  tokens: "tokens",
  attempts: "attempts",
  percent: "pct",
  commands: "count",
};
const KIND: Record<string, string> = {
  repeat: "retry_loop",
  fail_streak: "retry_loop",
  tries: "retry_loop",
  retry_blind: "preflight",
  tool_hung: "stuck",
  node_time: "stuck",
  dead_agent: "stuck",
  time_vs_usual: "slow",
  over_budget: "burn",
  near_budget: "burn",
  cost_blind: "burn",
  cost_vs_usual: "burn",
  tokens_vs_usual: "burn",
  context: "burn",
  compactions: "burn",
  quota: "quota",
  loop_bound: "preflight",
  missing_tool: "preflight",
  budget_low: "preflight",
  harness: "preflight",
};
function normalizeWarnings(ws: unknown): Warning[] | undefined {
  if (!Array.isArray(ws)) {
    return undefined;
  }
  return ws.map((w): Warning => ("code" in w ? fromServer(w as ServerWarning) : (w as Warning)));
}

const kindOf = (x: ServerWarning): string => (!x.run && x.code === "quota" ? "preflight" : (KIND[x.code] ?? x.code));

const evidenceOf = (x: ServerWarning): Warning["evidence"] =>
  x.detail ? [{ label: x.detail, run: x.run || undefined, stage: x.node }] : [];

const dismissedOf = (x: ServerWarning): Warning["dismissed"] =>
  x.dismissed ? { at: x.dismissed.at, value: x.observed, verdict: x.dismissed.verdict } : undefined;

function fromServer(x: ServerWarning): Warning {
  const hard = x.level === "warn";
  return {
    id: x.id,
    kind: kindOf(x),
    severity: hard ? "bad" : "warn",
    scope: x.run ? "run" : "factory",
    run: x.run || undefined,
    stage: x.node,
    since: x.at,
    value: x.observed,
    usual: x.expected,
    unit: x.unit ? UNIT[x.unit] : undefined,
    text: x.title,
    score: hard ? 2 : 1,
    evidence: evidenceOf(x),
    actions: x.run && hard ? ["stop"] : [],
    dismissed: dismissedOf(x),
  };
}

export interface FeatureList {
  features: FeatureView[];
  refreshing: boolean;
}

export function featureList(j: unknown): FeatureList {
  if (Array.isArray(j)) {
    return { features: j as FeatureView[], refreshing: false };
  }
  const o = (j ?? {}) as { features?: unknown; refreshing?: unknown };
  if (!Array.isArray(o.features)) {
    throw new Error("features: not a list");
  }
  return { features: o.features as FeatureView[], refreshing: o.refreshing === true };
}

export async function fetchFeatures(): Promise<FeatureList> {
  const r = await fetch("api/features", { cache: "no-store" });
  if (!r.ok) {
    throw new Error(`features: ${r.status}`);
  }
  return featureList((await r.json()) as unknown);
}

export async function fetchFeature(id: string): Promise<FeatureView> {
  const r = await fetch(`api/features/${encodeURIComponent(id)}`, { cache: "no-store" });
  if (!r.ok) {
    throw new Error(`feature ${id}: ${r.status}`);
  }
  return (await r.json()) as FeatureView;
}

export class IntentRefused extends Error {
  readonly status: number;
  constructor(status: number) {
    super(`the server refused it (${status})`);
    this.status = status;
  }
}

export async function sendFeatureIntent(body: Record<string, unknown>): Promise<void> {
  const { token } = { token: await sessionToken() };
  const r = await fetch("api/intents", {
    method: "POST",
    headers: { "Content-Type": "application/json", "X-Yose-Token": token },
    body: JSON.stringify(body),
  });
  if (!r.ok) {
    throw new IntentRefused(r.status);
  }
}
