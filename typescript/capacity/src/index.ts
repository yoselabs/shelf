import { type CapacityLane, laneStale, lanesSorted } from "@shelf/ui-contract";
import { must } from "@shelf/ui-contract/must";
import type { QuotaWait } from "@shelf/ui-contract/quota";
import { capacitySummary, fmtClock } from "@shelf/ui-contract/waiting";

export interface Capacity {
  update(lanes: CapacityLane[]): void;
  tick(): void;
}
export interface CapacityOptions {
  now?: (() => number) | undefined;
  onTicket?: (id: string) => void;
  waitingRuns?: QuotaWait[] | undefined;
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

const pct = (v: number | null | undefined) => (v === null || v === undefined ? "—" : `${Math.round(v)}%`);

export function inUnit(sec: number): string {
  const s = Math.max(0, sec);
  if (s >= 86_400) {
    return `${Math.round(s / 86_400)}d`;
  }
  if (s >= 3600) {
    return `${Math.round(s / 3600)}h`;
  }
  return `${Math.max(1, Math.round(s / 60))}m`;
}

function age(sec: number): string {
  const s = Math.max(0, sec);
  return s >= 3600 ? `${Math.floor(s / 3600)}h` : `${Math.floor(s / 60)}m`;
}

const ROLE: Record<string, string> = { "in-use": "● IN USE", next: "NEXT", standby: "STANDBY" };
const fmtTokens = (n: number | null | undefined): string => {
  if (n === null || n === undefined) {
    return "?";
  }
  if (n >= 1e6) {
    return `${Number((n / 1e6).toFixed(1))}M`;
  }
  return n >= 1e3 ? `${Number((n / 1e3).toFixed(1))}k` : String(n);
};
const ringText = (l: CapacityLane, now: number): string => {
  if (l.state === "locked" && l.lockedUntil) {
    return inUnit(l.lockedUntil - now);
  }
  return l.windowPct === null ? "?" : String(Math.round(100 - l.windowPct));
};
const resetsText = (l: CapacityLane, t: number): string => {
  if (l.state === "locked") {
    return l.lockedUntil ? `unlocks in ${inUnit(l.lockedUntil - t)}` : "locked";
  }
  return l.resetsAt ? `resets in ${inUnit(l.resetsAt - t)}` : "";
};
const TONE: Record<string, string> = { locked: "bad", watch: "warn" };

function ring(l: CapacityLane, now: number): SVGElement {
  const NS = "http://www.w3.org/2000/svg";
  const svg = document.createElementNS(NS, "svg");
  svg.setAttribute("viewBox", "0 0 44 44");
  svg.setAttribute("width", "44");
  svg.setAttribute("height", "44");
  svg.setAttribute("role", "img");
  const used = l.state === "locked" ? 1 : Math.min(1, (l.windowPct ?? 0) / 100);
  const R = 18;
  const C = 2 * Math.PI * R;
  const track = document.createElementNS(NS, "circle");
  for (const [k, v] of Object.entries({ cx: "22", cy: "22", r: String(R), fill: "none", "stroke-width": "4", class: "yc2-track" })) {
    track.setAttribute(k, v);
  }
  const arc = document.createElementNS(NS, "circle");
  for (const [k, v] of Object.entries({
    cx: "22",
    cy: "22",
    r: String(R),
    fill: "none",
    "stroke-width": "4",
    class: "yc2-arc",
    "stroke-dasharray": `${C * used} ${C}`,
    transform: "rotate(-90 22 22)",
  })) {
    arc.setAttribute(k, v);
  }
  const text = document.createElementNS(NS, "text");
  for (const [k, v] of Object.entries({ x: "22", y: "26", "text-anchor": "middle", "font-size": "11", class: "yc2-num" })) {
    text.setAttribute(k, v);
  }
  text.textContent = ringText(l, now);
  svg.setAttribute("aria-label", l.state === "locked" ? "locked" : `${text.textContent}% left`);
  svg.append(track, arc, text);
  return svg;
}

function bar(used: number | null | undefined, forecast: number | null | undefined, tone: string): HTMLElement {
  const wrap = el("span", "yc2-bar");
  const u = Math.min(100, used ?? 0);
  const i = el("i");
  i.style.width = `${u}%`;
  i.dataset.tone = tone;
  wrap.append(i);
  if (forecast !== null && forecast !== undefined && forecast > u) {
    const b = el("b");
    b.style.left = `${u}%`;
    b.style.width = `${Math.min(100, forecast) - u}%`;
    b.title = `forecast: ${Math.round(forecast)}% by the reset at this burn rate`;
    wrap.append(b);
  }
  return wrap;
}

function whoEl(l: CapacityLane, t: number): HTMLElement {
  const who = el("div", "yc2-who");
  const title = el("b", undefined, l.name);
  if (l.order !== undefined) {
    title.prepend(el("span", "yc2-order", `${l.order} `));
  }
  who.append(title, el("small", undefined, [l.plan, l.model].filter(Boolean).join(" · ")));
  if (l.role) {
    const badge = el("span", "yc2-role", roleText(l, l.role, t));
    badge.dataset.role = l.role;
    who.append(badge);
  }
  return who;
}

function roleText(l: CapacityLane, role: NonNullable<CapacityLane["role"]>, t: number): string {
  if (role !== "exhausted") {
    return ROLE[role] ?? "";
  }
  return `✕ USED UP${l.exhaustedUntil ? ` · back at ${fmtClock(l.exhaustedUntil, t)}` : ""}`;
}

function usageEls(l: CapacityLane, t: number): HTMLElement[] {
  if (l.usageKnown === false) {
    return [el("div", "yc2-mut yc2-nousage", `usage not reported · ${l.launches ?? 0} launches · ${fmtTokens(l.tokens)}`)];
  }
  if (l.role === "exhausted") {
    const full = bar(100, null, "");
    full.classList.add("yc2-hatched");
    return [full];
  }
  const tone = TONE[l.state] ?? "";
  const w = el("div", "yc2-win");
  w.append(
    el("span", undefined, `${l.windowLabel ?? "5-hour"} ${pct(l.windowPct)} used`),
    bar(l.windowPct, l.forecastPct, tone),
    el("span", "yc2-mut", resetsText(l, t)),
  );
  const wk = el("div", "yc2-win");
  wk.append(el("span", undefined, `week ${pct(l.weekPct)} used`), bar(l.weekPct, l.weekPct, (l.weekPct ?? 0) >= 100 ? "bad" : ""));
  return [w, wk];
}

function chipEls(l: CapacityLane, onTicket: ((id: string) => void) | undefined): HTMLElement[] {
  const chips: HTMLElement[] = [];
  for (const [ids, wait] of [
    [l.running, false],
    [l.waiting, true],
  ] as const) {
    for (const id of ids) {
      const b = el("button", "yc2-chip", `${wait ? "▷" : "▶"} ${id}${wait ? " waits" : ""}`);
      b.type = "button";
      b.onclick = () => onTicket?.(id);
      chips.push(b);
    }
  }
  return chips;
}

function midEl(l: CapacityLane, t: number, onTicket: ((id: string) => void) | undefined): HTMLElement {
  const mid = el("div", "yc2-mid");
  mid.append(...usageEls(l, t));
  if (l.forecast) {
    mid.append(el("div", "yc2-fx", l.forecast));
  }
  if (laneStale(l, t)) {
    mid.append(el("div", "yc2-mut", `numbers are ${age(t - must(l.statusAt))} old · refresh the usage feed`));
  }
  const use = el("div", "yc2-use yc2-mut");
  if (l.slots.length > 0) {
    use.append(el("span", undefined, `slots: ${l.slots.join(", ")}`));
  }
  use.append(...chipEls(l, onTicket));
  mid.append(use);
  return mid;
}

function laneRow(l: CapacityLane, t: number, onTicket: ((id: string) => void) | undefined): HTMLElement {
  const r = el("div", "yc2-lane");
  r.dataset.state = l.state;
  if (l.role) {
    r.dataset.role = l.role;
  }
  if (laneStale(l, t)) {
    r.dataset.stale = "true";
  }
  r.append(ring(l, t), whoEl(l, t), midEl(l, t, onTicket));
  return r;
}

export function capacity(root: HTMLElement, initial: CapacityLane[], opts: CapacityOptions = {}): Capacity {
  let lanes = initial;
  const now = opts.now ?? (() => Date.now() / 1000);
  root.classList.add("yc2");

  function render(): void {
    const t = now();
    const ordered = lanes.some((l) => l.order !== undefined);
    const rows = lanesSorted(lanes).map((l) => laneRow(l, t, opts.onTicket));
    const kids: HTMLElement[] = [];
    if (ordered) {
      kids.push(el("p", "yc2-summary", capacitySummary(lanes, t, opts.waitingRuns ?? [])));
    }
    root.replaceChildren(
      ...kids,
      ...rows,
      el(
        "p",
        "yc2-note yc2-mut",
        ordered
          ? "Plans in the order they are tried. Hatched = forecast to the reset at this burn rate."
          : "Hatched = forecast to the reset at this burn rate. Worst lane first.",
      ),
    );
  }

  render();
  return {
    update(n) {
      lanes = n;
      render();
    },
    tick: render,
  };
}
