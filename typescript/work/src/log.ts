import type { GroupStatus, ToolKind, TranscriptEvent } from "@shelf/ui-contract";

export type CommandState = "running" | "ok" | "failed" | "done" | "lost";

export interface Command {
  is: "command";
  key: string;
  text: string;
  kind: ToolKind;
  state: CommandState;
  ms?: number | undefined;
  exit?: number | undefined;
  output: string[];
}

export interface Said {
  is: "said";
  key: string;
  who: "agent" | "you" | "note" | "problem";
  text: string;
}

export interface Helper {
  is: "helper";
  key: string;
  title: string;
  status: GroupStatus;
  cost: number | null | undefined;
}

export type Entry = Command | Said | Helper;

export interface Step {
  key: string;
  node: string | null;
  attempt: number;
  at?: number | undefined;
  entries: Entry[];
}

export const KIND_SAID: Record<ToolKind, string> = {
  read: "Read",
  edit: "Edit",
  search: "Search",
  test: "Test",
  web: "Web",
  git: "Git",
  run: "Run",
};

const KIND_HINTS: [ToolKind, RegExp][] = [
  ["test", /\b(pytest|vitest|jest|just (check|test)|cargo test|go test|npm test|pnpm test)\b/],
  ["git", /^\s*(git|gh)\b/],
  ["search", /^\s*(rg|grep|find|fd|ag)\b/],
  ["read", /^\s*(cat|head|tail|less|ls|sed -n|wc)\b/],
  ["web", /^\s*(curl|wget)\b|https?:\/\//],
  ["edit", /^\s*(apply_patch|patch|tee)\b|\bsed -i\b/],
];

export function kindOf(text: string): ToolKind {
  return KIND_HINTS.find(([, hint]) => hint.test(text))?.[0] ?? "run";
}

const WHO = { assistant: "agent", user: "you", system: "note", error: "problem", result: "note" } as const;

interface Fold {
  steps: Step[];
  byId: Map<string, Command | Helper>;
  last: Command | null;
  n: number;
}

function stepFor(f: Fold, ev: TranscriptEvent): Step {
  const current = f.steps.at(-1);
  const attempt = ev.attempt ?? current?.attempt ?? 1;
  const moved = ev.node !== undefined && (current?.node !== ev.node || current.attempt !== attempt);
  if (current && !moved) {
    return current;
  }
  const next: Step = { key: `${ev.node ?? "start"}:${attempt}:${f.steps.length}`, node: ev.node ?? null, attempt, entries: [] };
  f.steps.push(next);
  f.last = null;
  return next;
}

function stateOf(ev: TranscriptEvent): CommandState {
  if (ev.ok === false) {
    return "failed";
  }
  if (ev.ok === true) {
    return "ok";
  }
  if (ev.ms !== undefined) {
    return "done";
  }
  return ev.id ? "running" : "done";
}

function command(f: Fold, step: Step, ev: TranscriptEvent): void {
  const known = ev.id ? f.byId.get(ev.id) : undefined;
  if (known?.is === "command") {
    if (ev.ok !== undefined || ev.ms !== undefined) {
      known.state = stateOf(ev);
      known.ms = ev.ms;
      known.exit = ev.exit;
    }
    return;
  }
  const made: Command = {
    is: "command",
    key: `c${f.n}`,
    text: ev.text,
    kind: ev.kind ?? kindOf(ev.text),
    state: stateOf(ev),
    ms: ev.ms,
    exit: ev.exit,
    output: [],
  };
  if (ev.id) {
    f.byId.set(ev.id, made);
  }
  step.entries.push(made);
  f.last = made;
}

function helper(f: Fold, step: Step, ev: TranscriptEvent): void {
  const id = ev.id ?? ev.text;
  const known = f.byId.get(id);
  if (known?.is === "helper") {
    known.status = ev.status ?? known.status;
    known.cost = ev.cost ?? known.cost;
    return;
  }
  const made: Helper = { is: "helper", key: `h${f.n}`, title: ev.text, status: ev.status ?? "running", cost: ev.cost };
  f.byId.set(id, made);
  step.entries.push(made);
}

function output(f: Fold, step: Step, ev: TranscriptEvent): void {
  if (f.last) {
    f.last.output.push(ev.text);
    if (ev.type === "error" && f.last.state !== "ok") {
      f.last.state = "failed";
    }
    return;
  }
  step.entries.push({ is: "said", key: `s${f.n}`, who: WHO[ev.type === "error" ? "error" : "result"], text: ev.text });
}

const stepMark = (ev: TranscriptEvent): boolean => !ev.id && ev.node !== undefined && ev.text === `${ev.node} (attempt ${ev.attempt ?? 1})`;

function take(f: Fold, ev: TranscriptEvent): void {
  f.n += 1;
  const step = stepFor(f, ev);
  step.at = ev.ts ?? step.at;
  if (ev.type === "tool") {
    if (!stepMark(ev)) {
      command(f, step, ev);
    }
    return;
  }
  if (ev.type === "subagent") {
    helper(f, step, ev);
    return;
  }
  if (ev.type === "result" || ev.type === "error") {
    output(f, step, ev);
    return;
  }
  f.last = null;
  step.entries.push({ is: "said", key: `s${f.n}`, who: WHO[ev.type], text: ev.text });
}

export function fold(events: TranscriptEvent[]): Step[] {
  const f: Fold = { steps: [], byId: new Map(), last: null, n: 0 };
  for (const ev of events) {
    take(f, ev);
  }
  for (const step of f.steps.slice(0, -1)) {
    for (const e of step.entries) {
      if (e.is === "command" && e.state === "running") {
        e.state = "lost";
      }
    }
  }
  return f.steps;
}

export function took(ms: number): string {
  if (ms < 1000) {
    return `${Math.round(ms)}ms`;
  }
  const s = Math.round(ms / 1000);
  return s < 60 ? `${s}s` : `${Math.floor(s / 60)}m ${String(s % 60).padStart(2, "0")}s`;
}

const count = (n: number, word: string): string => `${n} ${word}${n === 1 ? "" : "s"}`;

export function stepTally(step: Step): { failed: number; running: number; said: string } {
  const commands = step.entries.filter((e) => e.is === "command");
  const failed = commands.filter((c) => c.state === "failed").length;
  const running = commands.filter((c) => c.state === "running").length;
  if (step.entries.length === 0) {
    return { failed: 0, running: 0, said: "Nothing recorded" };
  }
  const parts = [commands.length > 0 ? count(commands.length, "command") : count(step.entries.length, "note")];
  if (failed > 0) {
    parts.push(`${failed} failed`);
  }
  if (running > 0) {
    parts.push(`${running} running now`);
  }
  return { failed, running, said: parts.join(", ") };
}

export function onlyFailures(steps: Step[]): Step[] {
  return steps
    .map((s) => ({
      ...s,
      entries: s.entries.filter((e) => (e.is === "command" ? e.state === "failed" : e.is === "said" && e.who === "problem")),
    }))
    .filter((s) => s.entries.length > 0);
}
