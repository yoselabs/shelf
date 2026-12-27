import type { RunStatus, TranscriptEvent } from "./index";

export interface EventLine {
  at: number;
  type: "start" | "end" | "node" | "tool" | "assistant" | "tokens" | "error" | "system" | string;
  node?: string | undefined;
  attempt?: number | undefined;
  model?: string | undefined;
  status?: string | undefined;
  cost_usd?: number | null | undefined;
  state?: "start" | "end" | undefined;
  ok?: boolean | undefined;
  id?: string | null | undefined;
  text?: string | undefined;
  done?: boolean | undefined;
  exit?: number | null | undefined;
  ms?: number | null | undefined;
  out?: string | undefined;
  input?: number | null | undefined;
  cached?: number | null | undefined;
  output?: number | null | undefined;
  cache_write?: number | null | undefined;
  context?: number | null | undefined;
  window?: number | null | undefined;
  compactions?: number | null | undefined;
  final?: boolean | undefined;
}

const MAX_OUT_LINES = 400;

export function emptyStatus(startedAt: number): RunStatus {
  return {
    harness: "claude-code",
    model: "?",
    startedAt,
    lastEventAt: startedAt,
    turns: { last: null, median: null },
    tokens: { input: null, output: null, cacheRead: null, cacheCreate: null },
    commands: { total: 0, failed: 0, failures: [] },
    costUsd: null,
    compactions: null,
    context: { used: null, max: null },
  };
}

const add = (a: number | null, b: number | null | undefined): number | null => (b === null || b === undefined ? a : (a ?? 0) + b);

function paidInput(fresh: number | null, written: number | null): number | null {
  return fresh === null && written === null ? null : (fresh ?? 0) + (written ?? 0);
}

function addTokens(
  t: RunStatus["tokens"],
  l: EventLine,
  fresh: number | null,
  cached: number | null,
  written: number | null,
): RunStatus["tokens"] {
  return {
    input: add(t.input, fresh),
    output: add(t.output, l.output),
    cacheRead: add(t.cacheRead, cached),
    cacheCreate: add(t.cacheCreate, written),
  };
}

function freshInput(input: number | null | undefined, cached: number | null, written: number | null): number | null {
  return input === null || input === undefined ? null : Math.max(0, input - (cached ?? 0) - (written ?? 0));
}

function failedOne(commands: RunStatus["commands"], f: { text: string; at: number; exit: number | undefined }): RunStatus["commands"] {
  return { ...commands, failed: commands.failed + 1, failures: [...(commands.failures ?? []), f], recentFailed: undefined };
}

function resultLines(l: EventLine): TranscriptEvent[] {
  const lines = (l.out ?? "").split("\n").filter((x) => x !== "");
  return lines.slice(-MAX_OUT_LINES).map((r): TranscriptEvent => ({ type: "result", text: r, ts: l.at, parent: undefined }));
}

function onNode(l: EventLine, out: TranscriptEvent[]): void {
  if (l.state === "start") {
    out.push({ type: "tool", text: `${l.node} (attempt ${l.attempt})`, ts: l.at, node: l.node, attempt: l.attempt, kind: "run" });
  } else if (l.ok === false) {
    out.push({ type: "error", text: `${l.node} failed (attempt ${l.attempt})`, ts: l.at, node: l.node, attempt: l.attempt });
  }
}

export class RunFollow {
  status: RunStatus;
  private readonly counted = new Set<string>();
  private lastCall: { id: string; text: string } | null = null;

  constructor(startedAt = Date.now() / 1000) {
    this.status = emptyStatus(startedAt);
  }

  push(l: EventLine): TranscriptEvent[] {
    let s: RunStatus = { ...this.status, lastEventAt: l.at };
    const out: TranscriptEvent[] = [];
    if (this.firstLine) {
      s = { ...s, startedAt: l.at };
      this.firstLine = false;
    }
    switch (l.type) {
      case "start":
        if (l.model) {
          s.model = l.model;
        }
        break;
      case "end":
        s = this.onEnd(s, l, out);
        break;
      case "node":
        onNode(l, out);
        break;
      case "tool":
        this.onTool(s, l, out);
        break;
      case "assistant":
        if (l.text) {
          out.push({ type: "assistant", text: l.text, ts: l.at, node: l.node, attempt: l.attempt });
        }
        break;
      case "tokens":
        this.onTokens(s, l, out);
        break;
      case "error":
        out.push({ type: "error", text: l.text ?? "error", ts: l.at });
        break;
      case "system":
        out.push({ type: "system", text: l.text ?? "", ts: l.at });
        break;
      default:
        break;
    }
    this.status = s;
    return out;
  }

  private onEnd(status: RunStatus, l: EventLine, out: TranscriptEvent[]): RunStatus {
    const s: RunStatus = { ...status, running: undefined };
    if (l.cost_usd !== null && l.cost_usd !== undefined) {
      s.costUsd = (s.costUsd ?? 0) + l.cost_usd;
    }
    if (l.status && l.status !== "done") {
      out.push({ type: "error", text: `agent run ${l.status}`, ts: l.at, node: l.node, attempt: l.attempt });
    }
    return s;
  }

  private onTool(s: RunStatus, l: EventLine, out: TranscriptEvent[]): void {
    const text = l.text ?? "";
    const id = l.id ?? undefined;
    const key = id ?? `${l.node}:${l.attempt}:${text}`;
    if (l.done) {
      this.onToolDone(s, l, out, key);
      return;
    }
    this.counted.add(key);
    s.commands = { ...s.commands, total: s.commands.total + 1 };
    s.running = { text, startedAt: l.at };
    out.push({ type: "tool", text, id, ts: l.at, node: l.node, attempt: l.attempt });
    this.lastCall = id ? { id, text } : null;
  }

  private onToolDone(s: RunStatus, l: EventLine, out: TranscriptEvent[], key: string): void {
    const text = l.text ?? "";
    if (!this.counted.has(key)) {
      s.commands = { ...s.commands, total: s.commands.total + 1 };
      this.counted.add(key);
    }
    if (s.running?.text === text) {
      s.running = undefined;
    }
    if (l.ok === false) {
      s.commands = failedOne(s.commands, { text, at: l.at, exit: l.exit ?? undefined });
    }
    out.push({
      type: "tool",
      text,
      id: l.id ?? undefined,
      ts: l.at,
      node: l.node,
      attempt: l.attempt,
      ok: l.ok !== false,
      ms: l.ms ?? undefined,
      exit: l.exit ?? undefined,
    });
    out.push(...resultLines(l));
  }

  private onTokens(s: RunStatus, l: EventLine, out: TranscriptEvent[]): void {
    const cached = l.cached ?? null;
    const written = l.cache_write ?? null;
    const fresh = freshInput(l.input, cached, written);
    s.tokens = addTokens(s.tokens, l, fresh, cached, written);
    s.context = { ...s.context, used: l.context ?? s.context.used, max: l.window ?? s.context.max };
    s.compactions = l.compactions ?? s.compactions;
    if (this.lastCall) {
      const paid = paidInput(fresh, written);
      out.push({
        type: "tool",
        text: this.lastCall.text,
        id: this.lastCall.id,
        ts: l.at,
        tok: { in: paid, cached, out: l.output ?? null },
      });
    }
    this.lastCall = null;
  }

  private firstLine = true;
}
