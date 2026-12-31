import { fmtCost, fmtTime, fmtTokens, suggest, type Trial } from "./index";

type Side = "a" | "b";

export interface Measure {
  id: string;
  label: string;
  a: string;
  b: string;
  better: Side | null;
  note: string;
}

export interface CaseSaid {
  id: string;
  title: string;
  names: Record<Side, string>;
  runs: Record<Side, string>;
  verdict: string;
  measures: Measure[];
  more: string | null;
}

export interface TrialsSaid {
  headline: string;
  cases: CaseSaid[];
}

export interface TrialCase {
  caseId: string;
  title: string;
  trials: Trial[];
}

const OTHER: Record<Side, Side> = { a: "b", b: "a" };

function outcomeSaid(t: Trial): string {
  if (t.outcome === "landed") {
    return "Merged";
  }
  if (t.outcome === "failed") {
    return t.failedAt ? `Failed at ${t.failedAt}` : "Failed";
  }
  return t.outcome === "running" ? "Still running" : "Stopped";
}

function namesOf(a: Trial, b: Trial): Record<Side, string> {
  if (a.workflow === b.workflow) {
    return { a: `Run ${a.n}`, b: `Run ${b.n}` };
  }
  return { a: a.workflow, b: b.workflow };
}

interface Amount {
  id: string;
  label: string;
  of: (t: Trial) => number | null | undefined;
  format: (n: number) => string;
  less: string;
}

const AMOUNTS: Amount[] = [
  { id: "time", label: "Time", of: (t) => t.sec, format: fmtTime, less: "less time" },
  { id: "cost", label: "Cost", of: (t) => t.costUsd, format: fmtCost, less: "cheaper" },
  { id: "tokens", label: "New tokens", of: (t) => t.freshTokens, format: fmtTokens, less: "fewer" },
  { id: "failed", label: "Failed commands", of: (t) => t.failedCommands, format: String, less: "fewer" },
  { id: "attempts", label: "Attempts", of: (t) => t.attempts, format: String, less: "fewer" },
  { id: "files", label: "Files changed", of: (t) => t.filesChanged, format: String, less: "fewer" },
];

const shown = (v: number | null | undefined, format: (n: number) => string): string =>
  v === null || v === undefined ? "Not reported" : format(v);

function amount(m: Amount, a: Trial, b: Trial, names: Record<Side, string>): Measure {
  const [va, vb] = [m.of(a), m.of(b)];
  const row = { id: m.id, label: m.label, a: shown(va, m.format), b: shown(vb, m.format) };
  if (va === null || va === undefined || vb === null || vb === undefined || va === vb) {
    return { ...row, better: null, note: va === vb && va !== null && va !== undefined ? "The same" : "" };
  }
  const better: Side = va < vb ? "a" : "b";
  const judged = m.id !== "files";
  return { ...row, better: judged ? better : null, note: `${names[better]}: ${m.format(Math.abs(va - vb))} ${m.less}` };
}

const RETRIED = { ok: "", failed: " (failed)", retried: " (retried)", skipped: " (skipped)" };
const stepsSaid = (t: Trial): string => t.stages.map((s) => `${s.name}${RETRIED[s.state]}`).join(", ") || "Not reported";

function reason(win: Trial, lose: Trial): string {
  if ((win.outcome === "landed") !== (lose.outcome === "landed")) {
    const said = outcomeSaid(lose);
    return `it was merged and the other ${said.charAt(0).toLowerCase()}${said.slice(1)}`;
  }
  if (win.failedCommands !== lose.failedCommands) {
    return `${win.failedCommands} of its commands failed against ${lose.failedCommands}`;
  }
  return `it cost ${fmtCost(win.costUsd ?? 0)} against ${fmtCost(lose.costUsd ?? 0)}`;
}

function verdictOf(a: Trial, b: Trial, names: Record<Side, string>): string {
  const going = [a, b].some((t) => t.outcome === "running");
  const side = suggest(a, b);
  if (!side) {
    return going ? "One run is still going, and nothing separates them yet." : "Nothing clear separates the two runs.";
  }
  const pair = { a, b };
  const said = `${names[side]} did better: ${reason(pair[side], pair[OTHER[side]])}.`;
  return going ? `${said} One run is still going, so this can change.` : said;
}

function caseSaid(c: TrialCase): CaseSaid | null {
  const [a, b] = c.trials.slice(-2);
  if (!(a && b)) {
    return null;
  }
  const names = namesOf(a, b);
  const outcome: Measure = {
    id: "outcome",
    label: "Outcome",
    a: outcomeSaid(a),
    b: outcomeSaid(b),
    better: null,
    note: "",
  };
  const steps: Measure = { id: "steps", label: "Steps", a: stepsSaid(a), b: stepsSaid(b), better: null, note: "" };
  return {
    id: c.caseId,
    title: c.title,
    names,
    runs: { a: a.id, b: b.id },
    verdict: verdictOf(a, b, names),
    measures: [outcome, ...AMOUNTS.map((m) => amount(m, a, b, names)), steps],
    more: c.trials.length > 2 ? `This task has run ${c.trials.length} times. The two latest runs are compared.` : null,
  };
}

export function trialsSaid(cases: TrialCase[]): TrialsSaid {
  const said = cases.flatMap((c) => caseSaid(c) ?? []);
  const n = said.length;
  return {
    headline: n === 0 ? "No task has been run two ways yet." : `${n} ${n === 1 ? "task was" : "tasks were"} run two ways.`,
    cases: said,
  };
}
