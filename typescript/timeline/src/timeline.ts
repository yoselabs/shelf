import "./timeline.css";
import type { Day } from "@shelf/ui-briefing/fixture";
import { runLine } from "@shelf/ui-briefing/runline";
import { type RunLine, type Warning, warningIcon } from "@shelf/ui-contract/briefing";
import { must } from "@shelf/ui-contract/must";
import { type Axis, axisTicks, hhmm, laneBar, nowLine, pct, resetTick } from "./lane";

export interface TimelineOptions {
  onOpen(runId: string, focus?: { warning?: string | undefined; stage?: string | undefined; attempt?: number | undefined }): void;
  onPlan?(planId: string | null): void;
  now?: (() => number) | undefined;
}
export interface Timeline {
  update(day: Day): void;
  tick(): void;
}

export const PRESETS = { "1h": 3600, "2h": 2 * 3600, "3h": 3 * 3600, "12h": 12 * 3600 } as const;
export type Preset = keyof typeof PRESETS;
export const NOW_AT = 0.8;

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
function btn(cls: string, text: string, on: () => void): HTMLButtonElement {
  const b = el("button", cls, text);
  b.type = "button";
  b.addEventListener("click", (e) => {
    e.stopPropagation();
    on();
  });
  return b;
}

const LIVE = new Set(["setup", "stage", "answer", "quota", "look"]);
const planMatches = (run: RunLine, plan: { name: string }): boolean => run.plan?.toLowerCase().includes(plan.name.toLowerCase()) === true;

interface State {
  day: Day | undefined;
  stamp: number;
  preset: Preset;
  only: boolean;
  unit: "tokens" | "usd";
  planFilter: string | null;
}

interface Actions {
  preset(k: Preset): void;
  only(): void;
  unit(): void;
  plan(id: string): void;
  open: TimelineOptions["onOpen"];
}

interface View {
  d: Day;
  st: State;
  axis: Axis;
  act: Actions;
}

const openWarnings = (d: Day, id: string): Warning[] => d.warnings.filter((w) => w.run === id && !w.dismissed);
const isStuck = (d: Day, r: RunLine): boolean =>
  openWarnings(d, r.id).some((w) => w.kind === "stuck") || (r.waits ?? []).some((w) => w.kind === "silent" && w.to === undefined);
const wakeOf = (d: Day, r: RunLine): number | undefined => d.plans.find((p) => planMatches(r, p))?.resetsAt;

function keep(v: View, r: RunLine): boolean {
  const plan = v.d.plans.find((p) => p.id === v.st.planFilter);
  if (plan && !planMatches(r, plan)) {
    return false;
  }
  return !(v.st.only && !(openWarnings(v.d, r.id).length > 0 || r.position.stop === "answer"));
}

function countsEl(live: RunLine[], d: Day, free: number): HTMLElement {
  const stuck = live.filter((r) => isStuck(d, r)).length;
  const asking = live.filter((r) => r.position.stop === "answer").length;
  const counts = el("div", "yt-counts");
  const parts: [string, string?][] = [
    [`${live.length} running`],
    ...(stuck ? [[`${stuck} 🧊`, "bad"] as [string, string]] : []),
    ...(asking ? [[`${asking} ❓`, "you"] as [string, string]] : []),
    ...(free ? [[`${free} free`] as [string]] : []),
  ];
  for (const [t, tone] of parts) {
    const sp = el("span", undefined, t);
    if (tone) {
      sp.dataset.tone = tone;
    }
    counts.append(sp);
  }
  return counts;
}

function controlsEl(v: View): HTMLElement {
  const controls = el("div", "yt-controls");
  for (const k of Object.keys(PRESETS) as Preset[]) {
    const b = btn("yt-preset", k, () => v.act.preset(k));
    b.dataset.preset = k;
    b.setAttribute("aria-pressed", String(k === v.st.preset));
    controls.append(b);
  }
  const onlyB = btn("yt-only", "only off", () => v.act.only());
  onlyB.setAttribute("aria-pressed", String(v.st.only));
  const unitB = btn("yt-unit", v.st.unit === "tokens" ? "🪙" : "$", () => v.act.unit());
  unitB.title = "🪙 tokens | $";
  controls.append(onlyB, unitB);
  return controls;
}

function plansEl(v: View): HTMLElement {
  const plans = el("div", "yt-plans");
  for (const p of v.d.plans) {
    const reset = p.resetsAt ? ` ↻${hhmm(p.resetsAt)}` : "";
    const chip = btn("yt-plan", `${p.icon} ${p.name} ${p.pct === null ? "?" : `${p.pct}%`}${reset}`, () => v.act.plan(p.id));
    chip.dataset.plan = p.id;
    chip.setAttribute("aria-pressed", String(v.st.planFilter === p.id));
    plans.append(chip);
  }
  return plans;
}

function groupEl(title: string, items: HTMLElement[]): HTMLElement {
  const g = el("section", "yt-group");
  g.append(el("h3", "yt-gh", title), ...items);
  return g;
}

function queueEl(d: Day): HTMLElement {
  const q = el("div", "yt-queue");
  q.append(el("span", "yt-qh", "⏳ QUEUE"));
  for (const it of d.queue) {
    const c = el("span", "yt-q", `${it.id} (${it.waitsOn})${it.preflight ? " 🛫" : ""}`);
    c.dataset.id = it.id;
    c.title = it.title;
    q.append(c);
  }
  if (d.queue.length === 0) {
    q.append(el("span", "yt-mut", "empty"));
  }
  return q;
}

function landedEl(l: Day["landed"][number], axis: Axis): HTMLElement | null {
  const p = pct(l.at, axis);
  if (p < 0 || p > 100) {
    return null;
  }
  const t = el("span", "yt-landed", `✅${l.id}`);
  t.style.left = `${Math.round(p * 1000) / 1000}%`;
  t.dataset.id = l.id;
  t.title = `PR ${l.pr} · ${hhmm(l.at)}`;
  return t;
}

function landingEl(v: View): HTMLElement {
  const lane = laneWrap(v, undefined);
  for (const l of v.d.landed) {
    const t = landedEl(l, v.axis);
    if (t) {
      lane.append(t);
    }
  }
  const landing = row(el("div", "yt-landing-label", "🚦 LANDING"), lane);
  landing.classList.add("yt-landing");
  return landing;
}

function laneWrap(v: View, run: RunLine | undefined): HTMLElement {
  const w = el("div", "yt-lane");
  if (run) {
    w.append(laneBar(run, { ...v.axis, wakeAt: wakeOf(v.d, run) }));
  }
  for (const p of v.d.plans) {
    const t = p.resetsAt ? resetTick(p.resetsAt, v.axis) : null;
    if (t) {
      w.append(t);
    }
  }
  w.append(nowLine(v.axis));
  return w;
}

function warnsEl(v: View, r: RunLine, ws: Warning[]): HTMLElement {
  const wc = el("span", "yt-warns");
  for (const w of ws) {
    const b = btn("yt-warn", warningIcon(w.kind), () => v.act.open(r.id, { warning: w.id }));
    b.dataset.warning = w.id;
    b.title = w.text;
    wc.append(b);
  }
  return wc;
}

function runRow(v: View, r: RunLine): HTMLElement {
  const left = el("div", "yt-left");
  const ws = openWarnings(v.d, r.id);
  left.append(runLine(r, { now: v.axis.now, unit: v.st.unit, stuck: isStuck(v.d, r), showSlot: true, warnings: ws }));
  if (ws.length > 0) {
    left.append(warnsEl(v, r, ws));
  }
  const x = row(left, laneWrap(v, r));
  x.dataset.run = r.id;
  x.classList.add("yt-run");
  if (ws.length > 0) {
    x.dataset.warn = ws.some((w) => w.severity === "bad") ? "bad" : "warn";
  }
  x.tabIndex = -1;
  x.addEventListener("click", (e) => {
    const seg = (e.target as HTMLElement).closest<HTMLElement>(".yt-seg");
    if (seg) {
      v.act.open(r.id, { stage: seg.dataset.stage, attempt: Number(seg.dataset.attempt) });
    } else {
      v.act.open(r.id);
    }
  });
  x.addEventListener("keydown", (e) => {
    if (e.key === "Enter") {
      v.act.open(r.id);
    }
  });
  return x;
}

function freeRow(v: View, s: Day["slots"][number]): HTMLElement {
  const left = el("div", "yt-left yt-free");
  left.append(el("span", "yt-slotname", s.name), el("span", "yt-freeword", "free"));
  if (s.idleWhy) {
    left.append(el("span", "yt-idle", s.idleWhy));
  }
  const x = row(left, laneWrap(v, undefined));
  x.classList.add("yt-freerow");
  x.dataset.slot = s.id;
  return x;
}

function axisHeader(d: Day, a: Axis): HTMLElement {
  const w = el("div", "yt-lane yt-axis");
  for (const t of axisTicks(a.from, a.to)) {
    const e = el("span", "yt-tick", t.label);
    e.style.left = `${Math.round(pct(t.t, a) * 1000) / 1000}%`;
    w.append(e);
  }
  for (const p of d.plans) {
    const p100 = p.resetsAt ? pct(p.resetsAt, a) : -1;
    if (p.resetsAt && p100 >= 0 && p100 <= 100) {
      const e = el("span", "yt-resetlabel", `↻${hhmm(p.resetsAt)}`);
      e.style.left = `${Math.round(p100 * 1000) / 1000}%`;
      w.append(e);
    }
  }
  w.append(nowLine(a));
  return w;
}

interface PoolRun {
  slot: Day["slots"][number] | undefined;
  run: RunLine | undefined;
}

function poolRunsOf(d: Day, runBySlot: Map<string, RunLine>, poolSlots: Day["slots"]): PoolRun[] {
  const known = new Set(d.slots.flatMap((s) => [s.id, s.name]));
  return [
    ...poolSlots.map((s) => ({ slot: s, run: runBySlot.get(s.id) ?? runBySlot.get(s.name) })),
    ...d.runs
      .filter((r) => r.mode !== "fresh" && LIVE.has(r.position.stop) && !(r.slot && known.has(r.slot)))
      .map((r) => ({ slot: undefined, run: r })),
  ];
}

function setupSeconds(freshRuns: RunLine[]): number[] {
  return freshRuns.flatMap((r) => (r.waits ?? []).filter((w) => w.kind === "setup" && w.to !== undefined).map((w) => must(w.to) - w.from));
}

function poolItem(v: View, x: PoolRun): HTMLElement | null {
  if (x.run) {
    return keep(v, x.run) ? runRow(v, x.run) : null;
  }
  const filtered = v.st.only || v.d.plans.some((p) => p.id === v.st.planFilter);
  return filtered ? null : freeRow(v, must(x.slot));
}

function renderInto(root: HTMLElement, v: View): void {
  const d = v.d;
  const runBySlot = new Map<string, RunLine>();
  for (const r of d.runs) {
    if (r.slot && LIVE.has(r.position.stop)) {
      runBySlot.set(r.slot, r);
    }
  }
  const poolSlots = d.slots.filter((s) => s.mode === "pool");
  const freshRuns = d.runs.filter((r) => r.mode === "fresh" && LIVE.has(r.position.stop));
  const live = d.runs.filter((r) => LIVE.has(r.position.stop));
  const free = poolSlots.filter((s) => !(runBySlot.has(s.id) || runBySlot.has(s.name))).length;
  const head = el("div", "yt-head");
  head.append(countsEl(live, d, free), controlsEl(v));
  const axisRow = row(el("div", "yt-axis-label"), axisHeader(d, v.axis));
  axisRow.classList.add("yt-axisrow");
  const poolItems = poolRunsOf(d, runBySlot, poolSlots)
    .map((x) => poolItem(v, x))
    .filter((x): x is HTMLElement => x !== null);
  const startup = median(setupSeconds(freshRuns));
  const startLabel = startup ? ` · start ~${Math.max(1, Math.round(startup / 60))}m` : "";
  root.append(
    head,
    plansEl(v),
    axisRow,
    groupEl(`♨️ Slot pool · ${poolSlots.length} slots`, poolItems),
    groupEl(
      `📦 Fresh sandboxes · ${freshRuns.length} live${startLabel}`,
      freshRuns.filter((r) => keep(v, r)).map((r) => runRow(v, r)),
    ),
    queueEl(d),
    landingEl(v),
  );
}

export function timeline(root: HTMLElement, opts: TimelineOptions): Timeline {
  const st: State = { day: undefined, stamp: Date.now(), preset: "2h", only: false, unit: "tokens", planFilter: null };

  const now = (): number => {
    if (opts.now) {
      return opts.now();
    }
    return st.day ? st.day.now + (Date.now() - st.stamp) / 1000 : Date.now() / 1000;
  };

  const act: Actions = {
    preset(k) {
      st.preset = k;
      render();
    },
    only() {
      st.only = !st.only;
      render();
    },
    unit() {
      st.unit = st.unit === "tokens" ? "usd" : "tokens";
      render();
    },
    plan(id) {
      st.planFilter = st.planFilter === id ? null : id;
      opts.onPlan?.(st.planFilter);
      render();
    },
    open: (...args) => opts.onOpen(...args),
  };

  function render(): void {
    root.replaceChildren();
    root.classList.add("yt");
    if (!st.day) {
      return;
    }
    const n = now();
    const span = PRESETS[st.preset];
    const axis = { from: n - NOW_AT * span, to: n + (1 - NOW_AT) * span, now: n };
    renderInto(root, { d: st.day, st, axis, act });
  }

  return {
    update(next) {
      st.day = next;
      st.stamp = Date.now();
      render();
    },
    tick() {
      render();
    },
  };
}

function row(left: HTMLElement, lane: HTMLElement): HTMLElement {
  const r = document.createElement("div");
  r.className = "yt-row";
  r.append(left, lane);
  return r;
}
function median(xs: number[]): number | null {
  if (xs.length === 0) {
    return null;
  }
  const s = [...xs].sort((a, b) => a - b);
  return s[Math.floor(s.length / 2)] ?? null;
}
