import type { GroupStatus, ToolKind, TranscriptEvent } from "@shelf/ui-contract";
import { must } from "@shelf/ui-contract/must";

const costText = (cost: number | null | undefined): string => {
  if (cost === undefined) {
    return "";
  }
  return cost === null ? " · $?" : ` · $${cost.toFixed(2)}`;
};

export interface TranscriptOptions {
  max?: number | undefined;
  ellipsisAt?: number | undefined;
  head?: number | undefined;
  tail?: number | undefined;
  heavyMs?: number | undefined;
  focus?: boolean | undefined;
  newSince?: number | undefined;
}
export interface Transcript {
  push(ev: TranscriptEvent): void;
  pause(v: boolean): void;
  filter(f: "all" | "no-res"): void;
  only(node: string | null): void;
  showNew(): void;
  clear(): void;
}

export const KIND_ICON: Record<ToolKind, string> = { read: "📖", edit: "✏️", search: "🔎", test: "🧪", web: "🌐", git: "🌿", run: "⚡" };
const STATUS_ICON: Record<GroupStatus, string> = { running: "⏳", done: "✅", failed: "❌" };

export function inferKind(cmd: string): ToolKind {
  const c = cmd.trim().toLowerCase();
  if (/^(git|gh)\b/.test(c)) {
    return "git";
  }
  if (/^(rg|grep|ag|find|fd|glob|search)\b/.test(c)) {
    return "search";
  }
  if (/^(pytest|just check|just test|vitest|jest|npm test|pnpm test|cargo test|go test)\b/.test(c)) {
    return "test";
  }
  if (/^(cat|head|tail|less|read|ls|tree|sed -n)\b/.test(c)) {
    return "read";
  }
  if (/^(apply_patch|edit|write|patch|sed -i|mv|cp|touch|mkdir)\b/.test(c)) {
    return "edit";
  }
  if (/^(curl|wget|fetch|websearch|webfetch)\b/.test(c)) {
    return "web";
  }
  return "run";
}

function shortToken(t: string, limit: number): string {
  if (t.length <= limit) {
    return t;
  }
  if (t.includes("/")) {
    const parts = t.split("/").filter(Boolean);
    const two = `…/${parts.slice(-2).join("/")}`;
    if (two.length <= limit) {
      return two;
    }
    return `…/${parts.at(-1)}`.slice(-limit);
  }
  const k = Math.floor((limit - 1) / 2);
  return `${t.slice(0, k)}…${t.slice(t.length - k)}`;
}

export function smartEllipsis(cmd: string, max = 80): string {
  const text = cmd.replace(/\s+/g, " ").trim();
  if (text.length <= max) {
    return text;
  }
  const tokens = text.split(" ").map((t) => shortToken(t, 40));
  if (tokens.length === 1) {
    return shortToken(text, max);
  }
  const tail = tokens.at(-1) ?? "";
  let out = tokens[0] ?? "";
  let used = 1;
  const budget = max - tail.length - 4;
  for (let i = 1; i < tokens.length - 1; i++) {
    const tok = tokens[i] ?? "";
    if (out.length + 1 + tok.length > budget) {
      break;
    }
    out += ` ${tok}`;
    used++;
  }
  const joined = used < tokens.length - 1 ? `${out} … ${tail}` : `${out} ${tail}`;
  return joined.length > max ? `${joined.slice(0, max - 1)}…` : joined;
}

export function fmtMsShort(ms: number): string {
  if (ms < 1000) {
    return `${Math.round(ms)}ms`;
  }
  const s = ms / 1000;
  if (s < 10) {
    return `${s.toFixed(1)}s`;
  }
  if (s < 60) {
    return `${Math.round(s)}s`;
  }
  const m = Math.floor(s / 60);
  if (m < 60) {
    return `${m}m${String(Math.round(s % 60)).padStart(2, "0")}s`;
  }
  return `${Math.floor(m / 60)}h${String(m % 60).padStart(2, "0")}m`;
}

export function fmtMs(ms: number): string {
  if (ms < 1000) {
    return `${Math.round(ms)}ms`;
  }
  const s = ms / 1000;
  if (s < 10) {
    return `${s.toFixed(1)}s`;
  }
  if (s < 60) {
    return `${Math.round(s)}s`;
  }
  return `${Math.floor(s / 60)}m ${String(Math.round(s % 60)).padStart(2, "0")}s`;
}

export function fmtTok(n: number): string {
  if (n < 1000) {
    return String(n);
  }
  if (n < 1e4) {
    return `${(n / 1e3).toFixed(1)}k`;
  }
  if (n < 1e6) {
    return `${Math.round(n / 1e3)}k`;
  }
  return `${(n / 1e6).toFixed(1)}M`;
}

const CLS = { user: "u", assistant: "a", tool: "tool", result: "res", error: "err", system: "sys", subagent: "sub" } as const;
const PRE = { user: "👤 ", assistant: "", tool: "", result: "", error: "❌ ", system: "· ", subagent: "" } as const;

interface Group {
  root: HTMLElement;
  head: HTMLElement;
  body: HTMLElement;
  title: string;
}
interface Run {
  tool: HTMLElement | null;
  lines: HTMLElement[];
  marker?: HTMLElement | undefined;
  open: boolean;
}

interface Settings {
  max: number;
  ellipsisAt: number;
  head: number;
  tail: number;
  heavyMs: number;
  focus: boolean;
  newSince: number | undefined;
}

interface Ctx {
  el: HTMLElement;
  hdr: HTMLElement;
  jump: HTMLButtonElement;
  o: Settings;
  paused: boolean;
  pinned: boolean;
  hideRes: boolean;
  unseen: number;
  buf: TranscriptEvent[];
  groups: Map<string, Group>;
  toolsById: Map<string, HTMLElement>;
  runOfTool: WeakMap<HTMLElement, Run>;
  current: WeakMap<HTMLElement, Run>;
  lastTool: HTMLElement | null;
  curNode: string | undefined;
  onlyNode: string | null;
  divider: HTMLElement | null;
  dSteps: number;
  dFailed: number;
  lastEnd: number | null;
}

function mk<K extends keyof HTMLElementTagNameMap>(tagName: K, cls: string, text?: string): HTMLElementTagNameMap[K] {
  const e = document.createElement(tagName);
  e.className = cls;
  if (text !== undefined) {
    e.textContent = text;
  }
  return e;
}

function tag(c: Ctx, s: HTMLElement, ev: TranscriptEvent): void {
  if (ev.node !== undefined) {
    c.curNode = ev.node;
  }
  if (c.curNode === undefined) {
    return;
  }
  s.dataset.node = c.curNode;
  if (c.onlyNode !== null && c.curNode !== c.onlyNode) {
    s.classList.add("yt-off");
  }
}

const plural = (n: number, word: string): string => `${n} ${n === 1 ? word : `${word}s`}`;

function dividerText(c: Ctx): string {
  const at = new Date((c.o.newSince ?? 0) * 1000);
  const hm = `${String(at.getHours()).padStart(2, "0")}:${String(at.getMinutes()).padStart(2, "0")}`;
  const failed = c.dFailed ? `, ${c.dFailed} failed` : "";
  return `— new since ${hm}${c.dSteps ? ` · ${plural(c.dSteps, "step")}${failed}` : ""} —`;
}

function markFolded(c: Ctx, r: Run, folded: boolean): void {
  const n = r.lines.length;
  const capped = r.open || n <= c.o.head + c.o.tail ? 0 : n - c.o.head - c.o.tail;
  r.lines.forEach((l, i) => {
    const mid = capped > 0 && i >= c.o.head && i < n - c.o.tail;
    l.hidden = c.hideRes || folded || mid;
  });
  if (r.marker) {
    r.marker.hidden = c.hideRes || folded || (capped === 0 && !r.open);
    r.marker.textContent = r.open ? "▾ show less" : `… +${capped} ${capped === 1 ? "line" : "lines"}`;
  }
}

function apply(c: Ctx, r: Run): void {
  const folded = r.tool?.dataset.folded === "1";
  markFolded(c, r, folded);
  r.tool?.querySelector(".yt-sum")?.remove();
  if (folded && r.lines.length > 0 && r.tool) {
    r.tool.append(mk("span", "yt-sum", ` · ${plural(r.lines.length, "line")}`));
  }
}

function applyTool(c: Ctx, t: HTMLElement): void {
  const r = c.runOfTool.get(t);
  if (r) {
    apply(c, r);
  }
}

function detailText(ev: TranscriptEvent): string {
  const rows: string[] = [];
  if (ev.ms !== undefined) {
    rows.push(`took ${fmtMs(ev.ms)}`);
  }
  if (ev.tokens !== undefined) {
    rows.push(`${ev.tokens.toLocaleString("en-US")} tokens`);
  }
  if (ev.cost !== undefined && ev.cost !== null) {
    rows.push(`$${ev.cost.toFixed(2)}`);
  }
  if (ev.exit !== undefined) {
    rows.push(`exit ${ev.exit}`);
  }
  return `${rows.join(" · ")}\n${ev.text}`;
}

function endButton(s: HTMLElement, ev: TranscriptEvent): HTMLButtonElement {
  const r = mk("button", "yt-end");
  r.type = "button";
  r.dataset.ok = String(ev.ok !== false);
  const ms = mk("span", "yt-ms", ev.ms === undefined ? "" : fmtMsShort(ev.ms));
  const usd = mk("span", "yt-usd", typeof ev.cost === "number" && ev.cost >= 0.01 ? `$${ev.cost.toFixed(2)}` : "");
  r.append(ms, usd, mk("span", "yt-ok", ev.ok === false ? "❌" : "✅"));
  r.title = "details";
  r.setAttribute("aria-label", "show details of this command");
  r.onclick = (e) => {
    e.stopPropagation();
    const d = s.querySelector<HTMLElement>(".yt-detail");
    if (d) {
      d.hidden = !d.hidden;
    }
  };
  return r;
}

function endBadge(c: Ctx, s: HTMLElement, ev: TranscriptEvent): void {
  if (ev.ok === undefined && ev.ms === undefined) {
    return;
  }
  s.querySelector(".yt-end")?.remove();
  s.querySelector(".yt-live")?.remove();
  s.classList.remove("yt-running");
  const r = endButton(s, ev);
  if (ev.ms !== undefined && ev.ms >= c.o.heavyMs) {
    r.dataset.heavy = "1";
    s.classList.add("yt-heavy");
  }
  if (ev.ms !== undefined) {
    s.dataset.dur = String(ev.ms);
  }
  if (ev.ts !== undefined) {
    c.lastEnd = ev.ts;
  }
  const more = s.querySelector(".yt-more");
  if (more) {
    more.before(r);
  } else {
    s.append(r);
  }
  s.querySelector(".yt-detail")?.remove();
  const d = mk("span", "yt-detail", detailText(ev));
  d.hidden = true;
  s.append(d);
}

function rank(c: Ctx): void {
  const cols: [string, string, number][] = [
    ["lat", ".yt-lat", 5000],
    ["dur", ".yt-ms", 10_000],
    ["in", ".yt-tok", 20_000],
  ];
  const tools = [...c.el.querySelectorAll<HTMLElement>(".yt-tool")];
  for (const [key, sel, floor] of cols) {
    const withVal = tools.map((t) => ({ t, v: Number(t.dataset[key] ?? Number.NaN) })).filter((x) => Number.isFinite(x.v));
    for (const t of tools) {
      t.querySelector(sel)?.classList.remove("yt-top", "yt-worst");
    }
    withVal.sort((a, b) => b.v - a.v);
    withVal
      .slice(0, 3)
      .filter((x) => x.v >= floor)
      .forEach((x, i) => {
        const cell = x.t.querySelector(sel);
        cell?.classList.add("yt-top");
        if (i === 0) {
          cell?.classList.add("yt-worst");
        }
      });
  }
}

function cachedShare(t: NonNullable<TranscriptEvent["tok"]>): number {
  const all = (t.in ?? 0) + (t.cached ?? 0);
  return all > 0 && t.cached !== null ? Math.round((t.cached / all) * 100) : 0;
}

function setTok(c: Ctx, s: HTMLElement, t: NonNullable<TranscriptEvent["tok"]>): void {
  const cell = s.querySelector<HTMLElement>(".yt-tok");
  if (!cell) {
    return;
  }
  const spent = (t.in ?? 0) + (t.out ?? 0);
  cell.textContent = t.in === null && t.out === null ? "" : fmtTok(spent);
  cell.title = `paid input ${t.in ?? "?"} · cached ${t.cached ?? "?"} · output ${t.out ?? "?"}`;
  cell.style.setProperty("--cache", `${cachedShare(t)}%`);
  s.dataset.in = String(spent);
  rank(c);
}

function latEl(c: Ctx, s: HTMLElement, ev: TranscriptEvent): HTMLElement {
  const lat = mk("span", "yt-lat");
  const finishedOnly = ev.ok !== undefined && ev.ms !== undefined;
  const start = ev.ts !== undefined && finishedOnly ? ev.ts - (ev.ms ?? 0) / 1000 : ev.ts;
  if (start !== undefined && c.lastEnd !== null) {
    const gap = Math.max(0, start - c.lastEnd) * 1000;
    s.dataset.lat = String(gap);
    lat.textContent = gap >= 1000 ? fmtMsShort(gap) : "";
  }
  return lat;
}

function moreButton(label: HTMLElement, short: string, full: string): HTMLButtonElement {
  const more = mk("button", "yt-more", "⋯");
  more.type = "button";
  more.setAttribute("aria-label", "show full command");
  more.onclick = (e) => {
    e.stopPropagation();
    const open = label.dataset.full === "1";
    label.textContent = open ? short : full;
    label.dataset.full = open ? "0" : "1";
  };
  return more;
}

function toolLine(c: Ctx, ev: TranscriptEvent): HTMLElement {
  const s = mk("span", "yt-ln yt-tool");
  tag(c, s, ev);
  const full = ev.text;
  const short = smartEllipsis(full, c.o.ellipsisAt);
  const label = mk("span", "yt-cmd", short);
  label.title = full;
  s.append(mk("span", "yt-icon", `${KIND_ICON[ev.kind ?? inferKind(full)]} `), label, latEl(c, s, ev), mk("span", "yt-tok"));
  if (ev.tok) {
    setTok(c, s, ev.tok);
  }
  if (ev.id && ev.ok === undefined && ev.ms === undefined) {
    s.append(mk("span", "yt-live", "⏳"));
    s.classList.add("yt-running");
  }
  if (short !== full.replace(/\s+/g, " ").trim()) {
    s.append(moreButton(label, short, full));
  }
  endBadge(c, s, ev);
  s.onclick = () => {
    s.dataset.folded = s.dataset.folded === "1" ? "0" : "1";
    applyTool(c, s);
  };
  return s;
}

function line(c: Ctx, ev: TranscriptEvent): HTMLElement {
  const s = mk("span", `yt-ln yt-${CLS[ev.type]}`);
  tag(c, s, ev);
  s.textContent = PRE[ev.type] + ev.text;
  return s;
}

function markerFor(c: Ctx, r: Run): HTMLElement {
  const m = mk("button", "yt-ln yt-moreln");
  m.type = "button";
  m.onclick = () => {
    r.open = !r.open;
    apply(c, r);
  };
  return m;
}

function placeResult(c: Ctx, s: HTMLElement, container: HTMLElement): void {
  let r = c.current.get(container);
  if (!r) {
    r = { tool: null, lines: [], open: false };
    c.current.set(container, r);
  }
  r.lines.push(s);
  if (r.lines.length > c.o.head + c.o.tail && !r.marker) {
    r.marker = markerFor(c, r);
  }
  container.append(s);
  if (r.marker && !r.marker.isConnected && !container.contains(r.marker)) {
    r.lines[c.o.head]?.before(r.marker);
  }
  apply(c, r);
}

function newGroup(c: Ctx, ev: TranscriptEvent): Group {
  const root = mk("div", "yt-group");
  const h = mk("button", "yt-ghead");
  h.type = "button";
  const body = mk("div", "yt-gbody");
  body.hidden = true;
  h.onclick = () => {
    body.hidden = !body.hidden;
    root.dataset.open = body.hidden ? "0" : "1";
  };
  root.append(h, body);
  c.el.append(root);
  return { root, head: h, body, title: ev.text };
}

function group(c: Ctx, ev: TranscriptEvent): void {
  const id = ev.id ?? ev.text;
  let g = c.groups.get(id);
  if (!g) {
    g = newGroup(c, ev);
    c.groups.set(id, g);
  }
  g.head.textContent = `🤖 ${g.title} ${STATUS_ICON[ev.status ?? "running"]}${costText(ev.cost)}`;
  g.root.dataset.status = ev.status ?? "running";
}

function isFresh(c: Ctx, e: TranscriptEvent, isUpdate: boolean): boolean {
  const since = c.o.newSince;
  return since !== undefined && !isUpdate && e.ts !== undefined && e.ts > since && e.type !== "result" && !e.parent;
}

function countFresh(c: Ctx, e: TranscriptEvent, top: DocumentFragment): void {
  const divider = c.divider ?? mk("div", "yt-new");
  if (!c.divider) {
    c.divider = divider;
    top.append(divider);
  }
  c.dSteps += e.type === "tool" ? 1 : 0;
  c.dFailed += e.type === "error" || (e.type === "tool" && e.ok === false) ? 1 : 0;
  divider.textContent = dividerText(c);
}

function trackNew(c: Ctx, e: TranscriptEvent, isUpdate: boolean, top: DocumentFragment): void {
  if (isFresh(c, e, isUpdate)) {
    countFresh(c, e, top);
  } else if (c.divider && isUpdate && e.ok === false) {
    c.dFailed++;
    c.divider.textContent = dividerText(c);
  }
}

function foldLast(c: Ctx, top: DocumentFragment): void {
  const last = c.lastTool;
  if (c.o.focus && last && c.el.contains(last) && last.dataset.folded !== "1") {
    c.el.append(top);
    last.dataset.folded = "1";
    applyTool(c, last);
  }
}

function updateKnown(c: Ctx, known: HTMLElement, e: TranscriptEvent): void {
  if (e.tok) {
    setTok(c, known, e.tok);
  }
  endBadge(c, known, e);
  rank(c);
  applyTool(c, known);
}

function addTool(c: Ctx, e: TranscriptEvent, top: DocumentFragment, target: HTMLElement | undefined): void {
  const known = e.id ? c.toolsById.get(e.id) : undefined;
  if (known) {
    updateKnown(c, known, e);
    return;
  }
  foldLast(c, top);
  const tl = toolLine(c, e);
  const run: Run = { tool: tl, lines: [], open: false };
  c.runOfTool.set(tl, run);
  c.current.set(target ?? c.el, run);
  if (e.id) {
    c.toolsById.set(e.id, tl);
  }
  c.lastTool = tl;
  (target ?? top).append(tl);
}

function addEvent(c: Ctx, e: TranscriptEvent, top: DocumentFragment): void {
  if (e.type === "subagent") {
    c.el.append(top);
    group(c, e);
    return;
  }
  const target = e.parent ? c.groups.get(e.parent)?.body : undefined;
  if (e.type === "result") {
    if (!target) {
      c.el.append(top);
    }
    const s = line(c, e);
    s.classList.add("yt-res");
    placeResult(c, s, target ?? c.el);
  } else if (e.type === "tool") {
    addTool(c, e, top, target);
  } else {
    (target ?? top).append(line(c, e));
  }
}

function trim(c: Ctx): void {
  while (c.el.childElementCount - 1 - (c.jump.parentElement === c.el ? 1 : 0) > c.o.max) {
    const first = must(c.hdr.nextElementSibling);
    for (const [k, g] of c.groups) {
      if (g.root === first) {
        c.groups.delete(k);
      }
    }
    first.remove();
  }
}

function flush(c: Ctx): void {
  const top = document.createDocumentFragment();
  const batch = c.buf.splice(0);
  const isKnown = (e: TranscriptEvent): boolean => e.type === "tool" && e.id !== undefined && c.toolsById.has(e.id);
  const added = batch.filter((e) => !isKnown(e)).length;
  for (const e of batch) {
    trackNew(c, e, isKnown(e), top);
    addEvent(c, e, top);
  }
  c.el.append(top);
  trim(c);
  rank(c);
  c.el.append(c.jump);
  if (c.pinned) {
    c.el.scrollTop = c.el.scrollHeight;
  } else if (added > 0) {
    c.unseen += added;
    c.jump.hidden = false;
    c.jump.textContent = `↓ ${c.unseen} new`;
  }
}

const HEADER_CELLS: [string, string][] = [
  ["", ""],
  ["", ""],
  ["wait", "the model's wait before this call started"],
  ["time", "time the call took"],
  ["tokens", "tokens the model spent on the turn (paid input + output); the green line under the number is the cached share of input"],
  ["cost", "cost of the call, shown from one cent"],
  ["", ""],
];

function headerEl(): HTMLElement {
  const hdr = mk("div", "yt-hdr");
  for (const [g, t] of HEADER_CELLS) {
    const cell = document.createElement("span");
    cell.textContent = g;
    cell.title = t;
    hdr.append(cell);
  }
  return hdr;
}

function wireJump(c: Ctx): void {
  c.jump.onclick = () => {
    c.pinned = true;
    c.unseen = 0;
    c.jump.hidden = true;
    c.el.scrollTop = c.el.scrollHeight;
  };
  c.el.addEventListener("scroll", () => {
    c.pinned = c.el.scrollTop + c.el.clientHeight >= c.el.scrollHeight - 8;
    if (c.pinned) {
      c.unseen = 0;
      c.jump.hidden = true;
    }
  });
}

function reset(c: Ctx): void {
  c.divider = null;
  c.dSteps = 0;
  c.dFailed = 0;
  c.el.replaceChildren(c.hdr);
  c.lastEnd = null;
  c.buf.length = 0;
  c.groups.clear();
  c.toolsById.clear();
  c.lastTool = null;
}

export function transcript(
  el: HTMLElement,
  { max = 500, ellipsisAt = 80, head = 1, tail = 4, heavyMs = 30_000, focus = false, newSince }: TranscriptOptions = {},
): Transcript {
  const jump = mk("button", "yt-jump");
  jump.type = "button";
  jump.hidden = true;
  const c: Ctx = {
    el,
    hdr: headerEl(),
    jump,
    o: { max, ellipsisAt, head, tail, heavyMs, focus, newSince },
    paused: false,
    pinned: true,
    hideRes: false,
    unseen: 0,
    buf: [],
    groups: new Map(),
    toolsById: new Map(),
    runOfTool: new WeakMap(),
    current: new WeakMap(),
    lastTool: null,
    curNode: undefined,
    onlyNode: null,
    divider: null,
    dSteps: 0,
    dFailed: 0,
    lastEnd: null,
  };
  el.classList.add("yt");
  el.replaceChildren(c.hdr);
  wireJump(c);

  return {
    push(ev) {
      c.buf.push(ev);
      if (!c.paused) {
        requestAnimationFrame(() => flush(c));
      }
    },
    pause(v) {
      c.paused = v;
      if (!v) {
        flush(c);
      }
    },
    filter(f) {
      c.hideRes = f === "no-res";
      for (const t of el.querySelectorAll<HTMLElement>(".yt-tool")) {
        applyTool(c, t);
      }
    },
    only(node) {
      c.onlyNode = node;
      for (const n of el.querySelectorAll<HTMLElement>("[data-node]")) {
        n.classList.toggle("yt-off", node !== null && n.dataset.node !== node);
      }
    },
    showNew() {
      c.divider?.scrollIntoView?.({ block: "center" });
    },
    clear() {
      reset(c);
    },
  };
}
