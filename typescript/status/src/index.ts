import { cacheRatio, contextShare, type Health, health, type Problem, problems, type RunStatus } from "@shelf/ui-contract";

export interface StatusBar {
  update(s: RunStatus): void;
  tick(now: number): void;
}
export interface StatusOptions {
  done?: (() => boolean) | undefined;
  blocked?: (() => boolean) | undefined;
  quietAfter?: number | undefined;
  stuckAfter?: number | undefined;
}

export function fmtDuration(sec: number): string {
  const s = Math.max(0, Math.floor(sec));
  if (s < 60) {
    return `${s}s`;
  }
  if (s < 3600) {
    return `${Math.floor(s / 60)}m ${String(s % 60).padStart(2, "0")}s`;
  }
  return `${Math.floor(s / 3600)}h ${String(Math.floor((s % 3600) / 60)).padStart(2, "0")}m`;
}
export function fmtCount(n: number | null): string {
  if (n === null) {
    return "?";
  }
  if (n >= 1e6) {
    return `${(n / 1e6).toFixed(1)}M`;
  }
  if (n >= 1e3) {
    return `${(n / 1e3).toFixed(n >= 1e4 ? 0 : 1)}k`;
  }
  return String(n);
}
const pct = (x: number | null) => (x === null ? "?" : `${Math.round(x * 100)}%`);
const usd = (x: number | null | undefined) => (x === null || x === undefined ? "$?" : `$${x.toFixed(2)}`);

const LABEL: Record<Health, string> = {
  working: "Working",
  quiet: "Quiet",
  stuck: "Maybe stuck",
  blocked: "Waiting for you",
  done: "Done",
};

export function doing(s: RunStatus, now: number, h: Health): string {
  if (h === "done") {
    return `Finished after ${fmtDuration(s.lastEventAt - s.startedAt)}`;
  }
  if (h === "blocked") {
    return "Waiting for your answer";
  }
  if (s.running) {
    return `Running ${s.running.text} for ${fmtDuration(now - s.running.startedAt)}`;
  }
  return `Waiting for the model for ${fmtDuration(now - s.lastEventAt)}`;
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

interface St {
  s: RunStatus;
  now: number;
  details: boolean;
  showProblems: boolean;
  render: () => void;
}

function meter(_label: string, value: number | null, title: string, invert = false): HTMLElement {
  const m = el("span", "ys-meter");
  m.title = title;
  const bar = el("i");
  const fill = el("b");
  fill.style.width = `${Math.min(100, Math.round((value ?? 0) * 100))}%`;
  bar.append(fill);
  const bad = value !== null && (invert ? value < 0.1 : value > 0.9);
  const warn = value !== null && (invert ? value < 0.25 : value > 0.75);
  if (bad) {
    m.dataset.tone = "bad";
  } else if (warn) {
    m.dataset.tone = "warn";
  }
  m.append(bar, ` ${pct(value)}`);
  return m;
}

function problemPanel(ps: Problem[]): HTMLElement {
  const panel = el("div", "ys-problems");
  for (const p of ps) {
    const item = el("div", "ys-problem");
    item.dataset.severity = p.severity;
    item.append(el("strong", undefined, p.title), el("div", "ys-mut", p.detail));
    if (p.items?.length) {
      const ul = el("ul");
      for (const t of p.items) {
        ul.append(el("li", undefined, t));
      }
      item.append(ul);
    }
    panel.append(item);
  }
  return panel;
}

function topEl(st: St, h: Health, ps: Problem[]): HTMLElement {
  const top = el("div", "ys-top");
  top.append(el("span", "ys-dot"), el("strong", undefined, LABEL[h]), el("span", "ys-now", doing(st.s, st.now, h)));
  const warn = el("button", "ys-warn");
  warn.type = "button";
  if (ps.length > 0) {
    warn.dataset.severity = ps.some((p) => p.severity === "bad") ? "bad" : "warn";
    warn.textContent = `⚠ ${ps.length}`;
    warn.title = `${ps.length} ${ps.length === 1 ? "problem" : "problems"}: click to list`;
    warn.setAttribute("aria-expanded", String(st.showProblems));
    warn.onclick = () => {
      st.showProblems = !st.showProblems;
      st.render();
    };
  } else {
    warn.textContent = "✓";
    warn.title = "no problems";
    warn.disabled = true;
  }
  top.append(warn);
  return top;
}

function metaEl(st: St): HTMLElement {
  const meta = el("div", "ys-meta");
  const act = st.s.activeSec === undefined ? st.now - st.s.startedAt : st.s.activeSec;
  const model = el("span", "ys-model", `${st.s.model} · ${st.s.harness}`);
  model.title = `${st.s.harness} · ${st.s.model}${st.s.license ? ` · ${st.s.license}` : ""}`;
  const spent = el("span", "ys-num", st.s.costUsd === null ? "$?" : `$${st.s.costUsd.toFixed(2)}`);
  spent.title = `this run ${usd(st.s.costUsd)}${st.s.sessionCostUsd === undefined ? "" : `, whole session ${usd(st.s.sessionCostUsd)}`}`;
  const time = el("span", "ys-num", fmtDuration(act).replace(/ /g, ""));
  time.title = `started ${fmtDuration(st.now - st.s.startedAt)} ago${st.s.activeSec === undefined ? "" : `; ${fmtDuration(st.s.activeSec)} of it the agent was working`}`;
  meta.append(
    model,
    meter("", contextShare(st.s.context), `context window: ${st.s.context.used ?? "?"} of ${st.s.context.max ?? "?"} tokens`),
    spent,
    time,
  );
  const more = el("button", "ys-more", st.details ? "▴" : "▾");
  more.title = "every number";
  more.type = "button";
  more.setAttribute("aria-expanded", String(st.details));
  more.onclick = () => {
    st.details = !st.details;
    st.render();
  };
  meta.append(more);
  return meta;
}

const dur = (n: number | null): string => (n === null ? "?" : fmtDuration(n));

function quotaRow(q: NonNullable<RunStatus["quota"]>[number], now: number): [string, string, string?] {
  const left = q.remaining !== null && q.total ? q.remaining / q.total : null;
  const reset = q.resetsAt ? `, resets in ${fmtDuration(q.resetsAt - now)}` : "";
  return [`Left: ${q.label}`, pct(left), `${q.remaining ?? "?"} of ${q.total ?? "?"}${reset}`];
}

function detailRows(st: St): [string, string, string?][] {
  const t = st.s.tokens;
  const rows: [string, string, string?][] = [
    ["Model speed", `${dur(st.s.turns.last)} last, ${dur(st.s.turns.median)} typical`, "how long the model takes to answer"],
    ["Tokens", `${fmtCount(t.input)} in, ${fmtCount(t.output)} out`, `input ${t.input ?? "?"}, output ${t.output ?? "?"}`],
    ["Cached", `${pct(cacheRatio(t))} of input`, `cache read ${t.cacheRead ?? "?"}, cache write ${t.cacheCreate ?? "?"}`],
    ["Commands", `${st.s.commands.total} run, ${st.s.commands.failed} failed`],
    ["Compactions", st.s.compactions === null ? "?" : String(st.s.compactions)],
    ["Cost", `${usd(st.s.costUsd)} this run${st.s.sessionCostUsd === undefined ? "" : `, ${usd(st.s.sessionCostUsd)} whole session`}`],
  ];
  rows.push(...(st.s.quota ?? []).map((q) => quotaRow(q, st.now)));
  return rows;
}

function detailGrid(st: St): HTMLElement {
  const dl = el("dl", "ys-grid");
  for (const [k, v, title] of detailRows(st)) {
    const dt = el("dt", undefined, k);
    const dd = el("dd", undefined, v);
    if (title) {
      dd.title = title;
    }
    dl.append(dt, dd);
  }
  return dl;
}

export function status(root: HTMLElement, initial: RunStatus, opts: StatusOptions = {}): StatusBar {
  const st: St = { s: initial, now: Date.now() / 1000, details: false, showProblems: false, render: () => render() };
  root.classList.add("ys");

  function render(): void {
    const { s, now } = st;
    const h = health(s, now, { done: opts.done?.(), blocked: opts.blocked?.(), quietAfter: opts.quietAfter, stuckAfter: opts.stuckAfter });
    root.dataset.health = h;
    const ps = problems(s, now, h);
    const parts: HTMLElement[] = [topEl(st, h, ps), metaEl(st)];
    if (st.showProblems && ps.length > 0) {
      parts.push(problemPanel(ps));
    }
    if (st.details) {
      parts.push(detailGrid(st));
    }
    root.replaceChildren(...parts);
  }

  render();
  return {
    update(n) {
      st.s = n;
      render();
    },
    tick(n) {
      st.now = n;
      render();
    },
  };
}
