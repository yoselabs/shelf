const outcomeText = (t: { outcome: string; failedAt?: string | undefined }): string => {
  if (t.outcome === "landed") {
    return "✅ Landed";
  }
  return t.outcome === "failed" ? `❌ Failed${t.failedAt ? ` at ${t.failedAt}` : ""}` : (OUT[t.outcome as keyof typeof OUT] ?? "");
};
const must = <T>(v: T | null | undefined): T => {
  if (v === null || v === undefined) {
    throw new Error("missing");
  }
  return v;
};
export interface Stage {
  name: string;
  state: "ok" | "failed" | "retried" | "skipped";
  sec: number;
}
export interface Trial {
  id: string;
  n: number;
  workflow: string;
  outcome: "landed" | "failed" | "running" | "stopped";
  sec: number;
  costUsd: number | null;
  freshTokens: number | null;
  failedCommands: number;
  attempts: number;
  stages: Stage[];
  drift?: string | undefined;
  filesChanged?: number | undefined;
  failedAt?: string | undefined;
}
export interface Diff {
  label: string;
  a: string;
  b: string;
  better?: "a" | "b" | undefined;
}
export interface Compare {
  caseId: string;
  title: string;
  a: Trial;
  b: Trial;
  diffs: Diff[];
  winner?: "a" | "b" | undefined;
}
export interface CompareOptions {
  onPick(trialId: string): void;
  onOpen(trialId: string): void;
}
export interface CompareCube {
  update(data: Compare): void;
}

export function fmtTime(sec: number): string {
  const s = Math.max(0, Math.round(sec));
  if (s < 60) {
    return `${s}s`;
  }
  if (s < 600 && s % 60 !== 0) {
    return `${Math.floor(s / 60)}m${String(s % 60).padStart(2, "0")}s`;
  }
  const m = Math.round(s / 60);
  if (m < 60) {
    return `${m}m`;
  }
  return `${Math.floor(m / 60)}h ${m % 60}m`;
}
export function fmtTokens(n: number): string {
  if (n < 1000) {
    return String(n);
  }
  if (n < 1e6) {
    return `${(n / 1000).toFixed(1).replace(/\.0$/, "")}k`;
  }
  return `${(n / 1e6).toFixed(1).replace(/\.0$/, "")}M`;
}
export const fmtCost = (usd: number): string => `$${usd.toFixed(2)}`;

export function suggest(a: Trial, b: Trial): "a" | "b" | null {
  const la = a.outcome === "landed";
  const lb = b.outcome === "landed";
  if (la !== lb) {
    return la ? "a" : "b";
  }
  if (a.failedCommands !== b.failedCommands) {
    return a.failedCommands < b.failedCommands ? "a" : "b";
  }
  if (a.costUsd !== null && b.costUsd !== null && a.costUsd !== b.costUsd) {
    return a.costUsd < b.costUsd ? "a" : "b";
  }
  return null;
}

const OUT: Record<Trial["outcome"], string> = { landed: "Landed", failed: "Failed", running: "Running", stopped: "Stopped" };
const retries = (t: Trial) => Math.max(1, t.attempts - 1);
const times = (n: number): string => ({ 1: "once", 2: "twice" })[n as 1 | 2] ?? `${n} times`;

const outcomeDiff = (a: Trial, b: Trial): Diff[] => {
  if (a.outcome === b.outcome) {
    return [];
  }
  const s = suggest(a, b);
  return [
    {
      label: "Outcome",
      a: OUT[a.outcome],
      b: OUT[b.outcome],
      ...(s && (a.outcome === "landed" || b.outcome === "landed") ? { better: s } : {}),
    },
  ];
};

const timeDiff = (a: Trial, b: Trial): Diff[] => {
  if (a.sec === b.sec) {
    return [];
  }
  const w = a.sec < b.sec ? "a" : "b";
  return [{ label: "Time", a: `${fmtTime(Math.abs(a.sec - b.sec))} faster (${w.toUpperCase()})`, b: "", better: w }];
};

const costDiff = (a: Trial, b: Trial): Diff[] => {
  if (a.costUsd === null || b.costUsd === null || a.costUsd === b.costUsd) {
    return [];
  }
  const w = a.costUsd < b.costUsd ? "a" : "b";
  return [{ label: "Cost", a: `${fmtCost(Math.abs(a.costUsd - b.costUsd))} cheaper (${w.toUpperCase()})`, b: "", better: w }];
};

const stageNames = (t: Trial): string[] => t.stages.map((s) => s.name);

function stageNotes(a: Trial, b: Trial): string[] {
  const notes: string[] = [];
  for (const [t, o, L] of [
    [b, a, "B"],
    [a, b, "A"],
  ] as const) {
    const added = stageNames(t).filter((n) => !stageNames(o).includes(n));
    if (added.length > 0) {
      notes.push(`${L} added ${added.join(", ")}`);
    }
  }
  for (const [t, L] of [
    [a, "A"],
    [b, "B"],
  ] as const) {
    for (const s of t.stages) {
      if (s.state === "retried") {
        notes.push(`${L} retried ${s.name} ${times(retries(t))}`);
      }
    }
  }
  return notes;
}

const stagesDiff = (a: Trial, b: Trial): Diff[] => {
  const notes = stageNotes(a, b);
  return notes.length > 0 ? [{ label: "Stages", a: notes.join("; "), b: "" }] : [];
};

const filesDiff = (a: Trial, b: Trial): Diff[] =>
  a.filesChanged !== undefined && b.filesChanged !== undefined && a.filesChanged !== b.filesChanged
    ? [{ label: "Files", a: `${a.filesChanged} changed`, b: `${b.filesChanged} changed` }]
    : [];

const failedDiff = (a: Trial, b: Trial): Diff[] =>
  a.failedCommands === b.failedCommands
    ? []
    : [
        {
          label: "Failed commands",
          a: String(a.failedCommands),
          b: String(b.failedCommands),
          better: a.failedCommands < b.failedCommands ? "a" : "b",
        },
      ];

export function makeDiffs(a: Trial, b: Trial): Diff[] {
  const out = [...outcomeDiff(a, b), ...timeDiff(a, b), ...costDiff(a, b), ...stagesDiff(a, b), ...filesDiff(a, b), ...failedDiff(a, b)];
  return out.slice(0, 6);
}

function el<K extends keyof HTMLElementTagNameMap>(tag: K, cls?: string | undefined, text?: string): HTMLElementTagNameMap[K] {
  const e = document.createElement(tag);
  if (cls) {
    e.className = cls;
  }
  if (text !== undefined) {
    e.textContent = text;
  }
  return e;
}

function stageText(t: Trial): string {
  return t.stages
    .map((s) => {
      if (s.state === "ok") {
        return `${s.name} ✓`;
      }
      if (s.state === "failed") {
        return `${s.name} ❌`;
      }
      if (s.state === "retried") {
        return `${s.name} ↻${retries(t)}`;
      }
      return `${s.name} –`;
    })
    .join(" · ");
}

function metric(label: string, v: number | null, other: number | null, fmt: (n: number) => string): HTMLElement {
  const row = el("div", "ycmp-m");
  const val = el("span", "ycmp-v", v === null ? "?" : fmt(v));
  if (v !== null && other !== null && v < other) {
    val.classList.add("ycmp-best");
  }
  const bar = el("div", "ycmp-bar");
  if (v !== null) {
    const max = Math.max(v, other ?? 0);
    const fill = el("i");
    fill.style.width = `${max > 0 ? (v / max) * 100 : 0}%`;
    bar.append(fill);
  }
  row.append(el("span", "ycmp-k", label), bar, val);
  return row;
}

function buttonsEl(
  opts: CompareOptions,
  t: Trial,
  side: "a" | "b",
  s: { sug: "a" | "b" | null; blocked: string; winner?: "a" | "b" | undefined },
): HTMLElement {
  const btns = el("div", "ycmp-btns");
  const pick = el("button", "ycmp-pick", `Pick ${side.toUpperCase()}`);
  pick.type = "button";
  if (s.blocked) {
    pick.disabled = true;
    pick.title = s.blocked;
  } else if (s.sug === side && !s.winner) {
    pick.dataset.primary = "1";
  }
  pick.onclick = () => opts.onPick(t.id);
  const open = el("button", "ycmp-open", "Open run");
  open.type = "button";
  open.onclick = () => opts.onOpen(t.id);
  btns.append(pick, open);
  return btns;
}

function column(
  opts: CompareOptions,
  t: Trial,
  o: Trial,
  side: "a" | "b",
  s: { sug: "a" | "b" | null; blocked: string; winner?: "a" | "b" | undefined },
): HTMLElement {
  const L = side.toUpperCase();
  const col = el("section", "ycmp-col");
  col.dataset.side = side;
  if (s.winner && s.winner !== side) {
    col.dataset.dim = "1";
  }
  col.append(el("div", "ycmp-wf", `${L} · ${t.workflow}`));
  const out = el("div", "ycmp-out", outcomeText(t));
  out.dataset.outcome = t.outcome;
  col.append(out);
  col.append(
    metric("Time", t.sec, o.sec, fmtTime),
    metric("Cost", t.costUsd, o.costUsd, fmtCost),
    metric("Tokens", t.freshTokens, o.freshTokens, fmtTokens),
  );
  col.append(el("div", "ycmp-fc", `${t.failedCommands} failed command${t.failedCommands === 1 ? "" : "s"}`));
  col.append(el("div", "ycmp-stages", stageText(t)));
  const btns = buttonsEl(opts, t, side, s);
  col.append(btns);
  return col;
}

function titleEl(d: Compare): HTMLElement {
  const head = el("div", "ycmp-title");
  head.append(el("b", undefined, d.title), el("span", "ycmp-mut", ` · case ${d.caseId} · `));
  const drifts = [d.a.drift, d.b.drift].filter(Boolean) as string[];
  if (drifts.length > 0) {
    const w = el("span", "ycmp-warn", `⚠ Starts differ: ${drifts.join("; ")}. Not a fair comparison.`);
    w.dataset.drift = "1";
    head.append(w);
  } else {
    head.append(el("span", "ycmp-mut", "same start ✓"));
  }
  return head;
}

function pickedEl(opts: CompareOptions, winner: "a" | "b"): HTMLElement {
  const bar = el("div", "ycmp-picked", `${winner.toUpperCase()} picked · `);
  const undo = el("button", "ycmp-undo", "Undo");
  undo.type = "button";
  undo.onclick = () => opts.onPick("");
  bar.append(undo);
  return bar;
}

function diffsEl(all: Diff[]): HTMLElement {
  const diffs = el("div", "ycmp-diffs");
  diffs.append(el("div", "ycmp-h", "What differed"));
  if (all.length === 0) {
    diffs.append(el("div", "ycmp-none", "No meaningful difference."));
    return diffs;
  }
  const ul = el("ul");
  const list = all.slice(0, 6);
  const oi = list.findIndex((x) => x.label.toLowerCase() === "outcome");
  if (oi > 0) {
    list.unshift(must(list.splice(oi, 1)[0]));
  }
  for (const x of list) {
    const li = el("li");
    li.append(el("b", undefined, x.label), el("span", undefined, x.b === "" ? ` ${x.a}` : ` ${x.a} vs ${x.b}`));
    if (x.better) {
      li.dataset.better = x.better;
    }
    ul.append(li);
  }
  diffs.append(ul);
  return diffs;
}

export function compare(root: HTMLElement, data: Compare, opts: CompareOptions): CompareCube {
  root.classList.add("ycmp");

  function render(d: Compare): void {
    root.replaceChildren();
    root.append(titleEl(d));
    const running = (
      [
        ["A", d.a],
        ["B", d.b],
      ] as const
    )
      .filter(([, t]) => t.outcome === "running")
      .map(([L]) => L);
    const blocked = running.length > 0 ? `${running.join(" and ")} still running` : "";
    const sug = suggest(d.a, d.b);
    const cols = el("div", "ycmp-cols");
    cols.append(
      column(opts, d.a, d.b, "a", { sug, blocked, winner: d.winner }),
      column(opts, d.b, d.a, "b", { sug, blocked, winner: d.winner }),
    );
    root.append(cols);
    if (blocked) {
      root.append(el("div", "ycmp-note", blocked));
    }
    if (d.winner) {
      root.append(pickedEl(opts, d.winner));
    }
    root.append(diffsEl(d.diffs));
  }

  render(data);
  return { update: render };
}
