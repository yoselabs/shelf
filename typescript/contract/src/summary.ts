import type { Health, ToolKind } from "./index";
import { swallow } from "./must";
import type { QuotaWait } from "./quota";
import { waitText } from "./waiting";

export interface SummaryInput {
  now: number;
  health: Health;
  attempt?: number | undefined;
  maxAttempts?: number | undefined;
  failedNode?: string | undefined;
  failedCommands?: number | undefined;
  running?: { text: string; kind?: ToolKind | undefined; startedAt: number } | undefined;
  hold?: string | undefined;
  silentFor?: number | undefined;
  done?: { sec: number; costUsd: number | null };
  stopped?: { stage: string; reason: string };
  wait?: QuotaWait | undefined;
  withNow?: boolean | undefined;
}

export function clock(s: number): string {
  if (s < 60) {
    return `${Math.round(s)}s`;
  }
  if (s < 3600) {
    return `${Math.floor(s / 60)}m`;
  }
  return `${Math.floor(s / 3600)}h${String(Math.floor((s % 3600) / 60)).padStart(2, "0")}m`;
}
const cut = (t: string, n: number): string => (t.length > n ? `${t.slice(0, n - 1)}…` : t);

function target(text: string): string {
  const parts = text.trim().split(/\s+/);
  const last = parts.at(-1) ?? "";
  const name = last.split("/").filter(Boolean).pop() ?? last;
  return cut(name, 28);
}

function runningClause(r: NonNullable<SummaryInput["running"]>, again: boolean): string {
  switch (r.kind) {
    case "test":
      return again ? "re-running tests" : "running tests";
    case "edit":
      return `editing ${target(r.text)}`;
    case "read":
    case "search":
      return "reading code";
    case "git":
      return "committing";
    default:
      return `running ${cut(r.text.trim().split(/\s+/)[0] ?? "a command", 24)}`;
  }
}

function landedClause(i: SummaryInput, done: NonNullable<SummaryInput["done"]>): string {
  void i;
  return `Landed in ${clock(done.sec)}${done.costUsd === null ? "" : ` · $${done.costUsd.toFixed(2)}`}`;
}

function stoppedClause(i: SummaryInput): string | undefined {
  if (i.health === "done" && i.done) {
    return landedClause(i, i.done);
  }
  if (i.stopped) {
    return `Stopped at ${i.stopped.stage}: ${i.stopped.reason}`;
  }
  return i.wait ? waitText(i.wait, i.now) : undefined;
}

function nowClause(i: SummaryInput): string {
  const early = stoppedClause(i);
  if (early !== undefined) {
    return early;
  }
  if (i.health === "blocked" && i.hold) {
    return `Needs you: ${cut(i.hold, 60)}`;
  }
  if (i.health === "stuck") {
    return `silent for ${clock(i.silentFor ?? 0)}`;
  }
  return i.running ? runningClause(i.running, (i.attempt ?? 1) > 1) : "thinking";
}

export function summary(i: SummaryInput): string {
  const clauses: string[] = [];
  if ((i.attempt ?? 1) > 1) {
    clauses.push(`Attempt ${i.attempt}${i.maxAttempts ? ` of ${i.maxAttempts}` : ""}`);
  }
  if (i.failedNode) {
    clauses.push(`${i.failedNode} failed`);
  } else if ((i.failedCommands ?? 0) >= 2) {
    clauses.push(`${i.failedCommands} commands failed`);
  }
  if (i.withNow !== false) {
    const n = nowClause(i);
    clauses.push(clauses.length === 0 ? n.charAt(0).toUpperCase() + n.slice(1) : n);
  }
  return clauses.join(" · ");
}

export interface SeenStore {
  get(id: string): number;
  mark(id: string, at: number): void;
}

export function seenStore(
  storage: Pick<Storage, "getItem" | "setItem"> | null = typeof localStorage === "undefined" ? null : localStorage,
  key = "yose-seen",
): SeenStore {
  const read = (): Record<string, number> => {
    try {
      return JSON.parse(storage?.getItem(key) ?? "{}") as Record<string, number>;
    } catch {
      return {};
    }
  };
  return {
    get: (id) => read()[id] ?? 0,
    mark(id, at) {
      try {
        storage?.setItem(key, JSON.stringify({ ...read(), [id]: at }));
      } catch (error) {
        swallow(error);
      }
    },
  };
}

export function unseen(
  attention: { kind: "failure" | "question"; at: number }[] | undefined,
  seenAt: number,
): { failures: number; questions: number } {
  const fresh = (attention ?? []).filter((a) => a.at > seenAt);
  return { failures: fresh.filter((a) => a.kind === "failure").length, questions: fresh.filter((a) => a.kind === "question").length };
}
