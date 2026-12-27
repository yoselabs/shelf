import {
  burnRatio,
  fmtDur,
  fmtFresh,
  fmtUsd,
  type RunLine,
  type StageUse,
  trackDots,
  type Warning,
  warningIcon,
} from "@shelf/ui-contract/briefing";

const MARK_CHAR: Record<string, string> = { done: "●", now: "◐", failed: "✕" };
const WAIT_CHAR: Record<string, string> = { answer: "❓", quota: "💤" };
const MODE_ICON: Record<string, string> = { fresh: "📦", pool: "♨️" };
const stageMark = (failed: boolean, now: boolean): string => {
  if (now) {
    return "◐";
  }
  return failed ? "✕" : "✓";
};
const usdRatio = (value: number | null, p50: number | undefined): number | null => (value !== null && p50 ? value / p50 : null);

export interface RunLineOptions {
  now: number;
  unit?: "tokens" | "usd" | undefined;
  stuck?: boolean | undefined;
  showSlot?: boolean | undefined;
  warnings?: Warning[] | undefined;
  onOpen?: ((runId: string) => void) | undefined;
}

export const runLineCss = "yr";

const SUP = ["⁰", "¹", "²", "³", "⁴", "⁵", "⁶", "⁷", "⁸", "⁹"];
export const sup = (n: number): string =>
  String(n)
    .split("")
    .map((c) => SUP[Number(c)] ?? c)
    .join("");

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

export function ellipsis(s: string, max = 28): string {
  if (s.length <= max) {
    return s;
  }
  const head = Math.ceil((max - 1) * 0.6);
  const tail = max - 1 - head;
  return `${s.slice(0, head)}…${s.slice(s.length - tail)}`;
}

const hhmm = (t: number): string => new Date(t * 1000).toTimeString().slice(0, 5);

export function stateEmoji(run: RunLine, stuck = false): string {
  const stop = run.position.stop;
  if (stop === "answer") {
    return "❓";
  }
  if (stop === "quota") {
    return "💤";
  }
  if (stuck) {
    return "🧊";
  }
  return { queue: "⏳", look: "👀", landing: "🚦", landed: "✅", failed: "✕", setup: "📦" }[stop as string] ?? "";
}

const REACHED: Record<string, number> = {
  queue: 0,
  setup: 0,
  stage: 1,
  answer: 1,
  quota: 1,
  failed: 1,
  stopped: 1,
  look: 2,
  landing: 3,
  landed: 4,
};

function bookend(ch: string, reached: boolean): HTMLElement {
  const b = el("span", "yr-bk", ch);
  b.dataset.reached = reached ? "1" : "0";
  return b;
}

function dotChar(d: ReturnType<typeof trackDots>[number]): string {
  if (d.mark === "now" && d.wait) {
    return WAIT_CHAR[d.wait] ?? "🧊";
  }
  return MARK_CHAR[d.mark] ?? "○";
}

function dotEl(run: RunLine, d: ReturnType<typeof trackDots>[number]): HTMLElement {
  const s = el("span", "yr-dot", dotChar(d) + (d.attempt > 1 && d.mark !== "todo" ? sup(d.attempt) : ""));
  s.dataset.mark = d.mark;
  if (d.wait) {
    s.dataset.wait = d.wait;
  }
  s.title = run.workflow.stages.find((x) => x.id === d.id)?.label ?? d.id;
  return s;
}

export function track(run: RunLine, stuck = false): HTMLElement {
  const t = el("span", "yr-track");
  t.setAttribute("role", "img");
  const at = REACHED[run.position.stop] ?? 1;
  t.append(bookend("⏳", true));
  for (const d of trackDots(run, stuck)) {
    if (d.mark === "now" && run.position.wentBack) {
      t.append(el("span", "yr-back", "↩"));
    }
    t.append(dotEl(run, d));
  }
  t.append(bookend("👀", at >= 2), bookend("🚦", at >= 3), bookend("✅", at >= 4));
  t.setAttribute("aria-label", `${run.ticket.id} at ${run.position.stage ?? run.position.stop}`);
  return t;
}

export function burnMeter(run: RunLine, unit: "tokens" | "usd" = "tokens"): HTMLElement {
  const m = el("span", "yr-burn");
  const value = unit === "usd" ? run.costUsd : run.freshTokens;
  const u = unit === "usd" ? run.baseline?.run.costUsd : run.baseline?.run.freshTokens;
  const fmt = (n: number | null) => (unit === "usd" ? fmtUsd(n) : fmtFresh(n));
  const ratio = unit === "usd" ? usdRatio(value, u?.p50) : burnRatio(run);
  if (value === null || !u?.p50 || ratio === null) {
    m.dataset.baseline = "none";
    m.append(el("span", "yr-num", `${fmt(value)} ~?`));
    m.title = value === null ? "unknown" : "no baseline yet";
    return m;
  }
  const bar = el("span", "yr-bar");
  const scale = u.p50 * 2;
  const fill = el("span", "yr-fill");
  fill.style.width = `${Math.round(Math.min(1, value / scale) * 100)}%`;
  const t1 = el("span", "yr-tick");
  t1.style.left = "50%";
  const t2 = el("span", "yr-tick yr-p90");
  t2.style.left = `${Math.round(Math.min(1, u.p90 / scale) * 100)}%`;
  bar.append(fill, t1, t2);
  m.append(bar, el("span", "yr-ratio", `${ratio.toFixed(1)}×`));
  if (ratio > 1.5) {
    m.dataset.heat = ratio >= 2 ? "hot" : "warm";
  }
  m.title = `${fmt(value)} against ~${fmt(u.p50)} (p90 ${fmt(u.p90)})`;
  return m;
}

export const versionTag = (run: RunLine): string => `${run.workflow.name}@v${run.workflow.version}`;

function sumOf(us: StageUse[], key: "activeSec" | "freshTokens"): number | null {
  return us.reduce<number | null>((a, u) => (u[key] === null || a === null ? null : a + u[key]), 0);
}

function overText(usual: NonNullable<RunLine["baseline"]>["stages"][string] | undefined, sec: number | null, tok: number | null): string {
  const over: string[] = [];
  if (usual?.activeSec && sec !== null && sec > usual.activeSec.p50) {
    over.push(`~${fmtDur(usual.activeSec.p50)}`);
  }
  if (usual?.freshTokens && tok !== null && tok > usual.freshTokens.p50) {
    over.push(`~${fmtFresh(usual.freshTokens.p50)}`);
  }
  return over.length > 0 ? ` (${over.join(", ")})` : "";
}

function stageLine(run: RunLine, id: string, us: StageUse[]): string {
  const now = run.position.stage === id && ["stage", "answer", "quota"].includes(run.position.stop);
  if (!(us.length > 0 || now)) {
    return `${id} ○`;
  }
  const sec = sumOf(us, "activeSec");
  const tok = sumOf(us, "freshTokens");
  const att = Math.max(1, ...us.map((u) => u.attempt));
  const mark = stageMark(
    us.some((u) => u.state === "failed"),
    now,
  );
  return `${id} ${mark}${att > 1 ? sup(att) : ""} ${fmtDur(sec)} ${fmtFresh(tok)}${overText(run.baseline?.stages[id], sec, tok)}`;
}

function stageLines(run: RunLine): string {
  const queued = (run.waits ?? [])
    .filter((w) => w.kind === "queue" || w.kind === "setup")
    .reduce((a, w) => a + ((w.to ?? run.position.since) - w.from), 0);
  const parts: string[] = [`⏳${queued > 0 ? ` ${fmtDur(queued)}` : ""}`];
  const by = new Map<string, StageUse[]>();
  for (const u of run.stagesUsed ?? []) {
    by.set(u.stage, [...(by.get(u.stage) ?? []), u]);
  }
  for (const s of run.workflow.stages) {
    parts.push(stageLine(run, s.id, by.get(s.id) ?? []));
  }
  parts.push("👀", "🚦");
  return parts.join(" │ ");
}

function lead_(run: RunLine, label: string): string {
  const p = run.position;
  switch (p.stop) {
    case "stage":
      return `${label}, attempt ${p.attempt}.`;
    case "answer":
      return `Waiting for ${p.waitsOn ?? "your answer"}${label ? ` in ${label}` : ""}.`;
    case "quota":
      return `Waiting for ${p.waitsOn ?? "quota"}.`;
    case "queue":
      return `Queued${p.waitsOn ? `, waits for ${p.waitsOn}` : ""}.`;
    case "look":
      return "Waiting for your approval.";
    case "landing":
      return "In the landing queue.";
    case "landed":
      return "Landed.";
    case "failed":
      return `Failed${label ? ` in ${label}` : ""}.`;
    case "setup":
      return "Setting up the sandbox.";
    default:
      return "Stopped.";
  }
}

export function runSentence(run: RunLine): string {
  const p = run.position;
  const label = run.workflow.stages.find((s) => s.id === p.stage)?.label ?? p.stage ?? "";
  const lead = lead_(run, label);
  const when = run.startedAt
    ? ` Started ${hhmm(run.startedAt)}${run.expectedEndAt ? `, usual finish ~${hhmm(run.expectedEndAt)}` : ""}.`
    : "";
  return lead + when;
}

function card(run: RunLine, o: RunLineOptions): HTMLElement {
  const c = el("div", "yr-card");
  c.setAttribute("role", "tooltip");
  const mode = MODE_ICON[run.mode ?? ""] ?? "";
  const head = [run.ticket.id, versionTag(run), [run.slot, mode].filter(Boolean).join(" "), run.plan, run.model]
    .filter(Boolean)
    .join(" · ");
  c.append(el("div", "yr-c-head", head), el("div", "yr-c-sentence", runSentence(run)), el("div", "yr-c-stages", stageLines(run)));
  for (const w of o.warnings ?? []) {
    c.append(el("div", "yr-c-warn", `${warningIcon(w.kind)} ${w.text}`));
  }
  return c;
}

export function runLine(run: RunLine, o: RunLineOptions): HTMLElement {
  const row = el("div", "yr");
  row.dataset.run = run.id;
  row.dataset.stop = run.position.stop;
  row.tabIndex = 0;
  row.setAttribute("role", "button");
  const p = run.position;

  const slot = el("span", "yr-slot", o.showSlot === false ? "" : (run.slot ?? ""));
  const state = el("span", "yr-state", stateEmoji(run, o.stuck));
  const tk = el("span", "yr-ticket");
  tk.append(el("b", "yr-id", run.ticket.id), " ", el("span", "yr-title", ellipsis(run.ticket.title)));
  tk.title = run.ticket.title;
  const stageLabel = p.stage ? `${p.stage}${p.attempt > 1 ? sup(p.attempt) : ""}` : p.stop;
  const stage = el("span", "yr-stage", stageLabel);
  const usual = run.baseline?.run.activeSec?.p50;
  const time = el("span", "yr-time", `${fmtDur(run.activeSec)}${usual ? ` ~${fmtDur(usual)}` : ""}`);
  row.append(slot, state, tk, track(run, o.stuck), stage, time, burnMeter(run, o.unit));
  const tag = el("span", "yr-ver");
  if (!run.workflow.isDefault) {
    tag.textContent = `${run.workflow.experiment ? "🧪 " : ""}${versionTag(run)}`;
  }
  row.append(tag);

  let timer: ReturnType<typeof setTimeout> | undefined;
  let pop: HTMLElement | undefined;
  const show = () => {
    if (!pop) {
      pop = card(run, o);
      row.append(pop);
    }
    pop.hidden = false;
  };
  const hide = () => {
    clearTimeout(timer);
    if (pop) {
      pop.hidden = true;
    }
  };
  row.addEventListener("mouseenter", () => {
    clearTimeout(timer);
    timer = setTimeout(show, 150);
  });
  row.addEventListener("mouseleave", hide);
  row.addEventListener("focus", () => {
    clearTimeout(timer);
    show();
  });
  row.addEventListener("blur", hide);
  row.addEventListener("click", (e) => {
    if (!(e.target as HTMLElement).closest("button")) {
      o.onOpen?.(run.id);
    }
  });
  row.addEventListener("keydown", (e) => {
    if (e.key === "Enter") {
      o.onOpen?.(run.id);
    }
    if (e.key === "Escape") {
      hide();
    }
  });
  return row;
}
