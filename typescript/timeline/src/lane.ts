import { fmtDur, type RunLine, type StageUse, type Wait } from "@shelf/ui-contract/briefing";

export interface Axis {
  from: number;
  to: number;
  now: number;
  wakeAt?: number | undefined;
}

export const pct = (t: number, a: Pick<Axis, "from" | "to">): number => ((t - a.from) / (a.to - a.from)) * 100;
const r3 = (n: number): number => Math.round(n * 1000) / 1000;

export function span(from: number, to: number, a: Pick<Axis, "from" | "to">): { left: number; width: number } | null {
  const l = pct(from, a);
  const r = pct(to, a);
  if (r <= 0 || l >= 100 || r <= l) {
    return null;
  }
  const cl = Math.max(0, l);
  const cr = Math.min(100, r);
  return { left: r3(cl), width: r3(cr - cl) };
}

function el<K extends keyof HTMLElementTagNameMap>(tag: K, cls: string, text?: string): HTMLElementTagNameMap[K] {
  const e = document.createElement(tag);
  e.className = cls;
  if (text !== undefined) {
    e.textContent = text;
  }
  return e;
}
function place(e: HTMLElement, s: { left: number; width: number }): HTMLElement {
  e.style.left = `${s.left}%`;
  e.style.width = `${s.width}%`;
  return e;
}

const SUP: Record<string, string> = { "2": "²", "3": "³", "4": "⁴", "5": "⁵", "6": "⁶", "7": "⁷", "8": "⁸", "9": "⁹" };
export const attemptMark = (n: number): string => (n <= 1 ? "" : (SUP[String(n)] ?? `·${n}`));

const STOPPING: Wait["kind"][] = ["silent", "answer", "quota"];

function tickStep(length: number): number {
  if (length <= 5400) {
    return 900;
  }
  return length <= 6 * 3600 ? 3600 : 7200;
}

export function axisTicks(from: number, to: number): { t: number; label: string }[] {
  const width = to - from;
  const step = tickStep(width);
  const out: { t: number; label: string }[] = [];
  const d = new Date(from * 1000);
  d.setSeconds(0, 0);
  d.setMinutes(step >= 3600 ? 0 : Math.floor(d.getMinutes() / 15) * 15);
  for (let t = Math.floor(d.getTime() / 1000); t <= to; t += step) {
    if (t < from) {
      continue;
    }
    out.push({ t, label: hhmm(t) });
  }
  return out;
}
export const hhmm = (t: number): string => new Date(t * 1000).toTimeString().slice(0, 5);

export function nowLine(a: Axis): HTMLElement {
  const n = el("div", "yt-now");
  n.style.left = `${r3(pct(a.now, a))}%`;
  return n;
}
export function resetTick(t: number, a: Pick<Axis, "from" | "to">): HTMLElement | null {
  const p = pct(t, a);
  if (p < 0 || p > 100) {
    return null;
  }
  const e = el("div", "yt-reset");
  e.style.left = `${r3(p)}%`;
  e.title = `↻${hhmm(t)}`;
  return e;
}

function overEl(from: number, to: number, a: Axis, level: string): HTMLElement | null {
  const sp = span(from, to, a);
  if (!sp || a.now <= from) {
    return null;
  }
  const e = place(el("div", "yt-over"), sp);
  e.dataset.level = level;
  return e;
}

function p90Els(a: Axis, startedAt: number, p90: number, usual: number): HTMLElement[] {
  const p90End = startedAt + p90;
  const redAt = startedAt + 2 * usual;
  const out: HTMLElement[] = [];
  const tp = pct(p90End, a);
  if (tp >= 0 && tp <= 100) {
    const t = el("div", "yt-p90");
    t.style.left = `${r3(tp)}%`;
    out.push(t);
  }
  for (const e of [overEl(p90End, Math.min(a.now, redAt), a, "warn"), overEl(redAt, a.now, a, "bad")]) {
    if (e) {
      out.push(e);
    }
  }
  return out;
}

function usualEls(run: RunLine, a: Axis): HTMLElement[] {
  const bl = run.baseline;
  if (!bl || bl.basis === "none" || run.startedAt === undefined || run.expectedEndAt === undefined) {
    return [];
  }
  const out: HTMLElement[] = [];
  const o = span(run.startedAt, run.expectedEndAt, a);
  if (o) {
    out.push(place(el("div", "yt-usual"), o));
  }
  const p90 = bl.run.activeSec?.p90;
  if (p90 !== undefined) {
    out.push(...p90Els(a, run.startedAt, p90, run.expectedEndAt - run.startedAt));
  }
  return out;
}

function waitText(w: NonNullable<RunLine["waits"]>[number], run: RunLine): string | undefined {
  if (w.kind === "answer") {
    return "❓";
  }
  if (w.kind === "setup" && run.mode === "fresh" && w.to !== undefined) {
    return fmtDur(w.to - w.from);
  }
  return undefined;
}

function waitEl(w: NonNullable<RunLine["waits"]>[number], run: RunLine, a: Axis): HTMLElement | null {
  if (w.kind === "queue") {
    return null;
  }
  const end = w.kind === "quota" ? (w.to ?? a.wakeAt ?? a.now) : (w.to ?? a.now);
  const s = span(w.from, end, a);
  if (!s) {
    return null;
  }
  const e = place(el("div", "yt-wait"), s);
  e.dataset.kind = w.kind;
  const text = waitText(w, run);
  if (text !== undefined) {
    e.textContent = text;
  }
  return e;
}

function stageEls(run: RunLine, a: Axis, stopAt: number): HTMLElement[] {
  const ids = run.workflow.stages.map((s) => s.id);
  const out: HTMLElement[] = [];
  for (const u of run.stagesUsed ?? []) {
    const s = span(u.from, u.state === "running" || u.to === undefined ? stopAt : u.to, a);
    if (s) {
      out.push(segment(u, s, Math.max(0, ids.indexOf(u.stage))));
    }
  }
  return out;
}

export function laneBar(run: RunLine, a: Axis): HTMLElement {
  const bar = el("div", "yt-bar");
  bar.dataset.run = run.id;
  const waits = run.waits ?? [];
  const stopAt = Math.min(a.now, ...waits.filter((w) => STOPPING.includes(w.kind) && w.to === undefined).map((w) => w.from));
  bar.append(...usualEls(run, a));
  for (const w of waits) {
    const e = waitEl(w, run, a);
    if (e) {
      bar.append(e);
    }
  }
  bar.append(...stageEls(run, a, stopAt));
  return bar;
}

function segment(u: StageUse, s: { left: number; width: number }, tint: number): HTMLElement {
  const e = place(el("div", "yt-seg", `${u.stage}${attemptMark(u.attempt)}`), s);
  e.dataset.stage = u.stage;
  e.dataset.attempt = String(u.attempt);
  e.dataset.state = u.state;
  e.dataset.tint = String(tint % 5);
  if (u.attempt > 1) {
    e.classList.add("yt-notch");
  }
  return e;
}
