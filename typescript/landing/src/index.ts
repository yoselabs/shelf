export type LandState = "landing" | "queued" | "held" | "sent_back" | "landed" | "undone";
export type BackReason = "conflict" | "red" | "base_red" | "moved" | "rejected" | "refused";
export interface LandItem {
  pr: number;
  title: string;
  ticket?: string | undefined;
  head: string;
  state: LandState;
  since: number;
  position?: number | undefined;
  heldFor?: string[] | undefined;
  reason?: BackReason | undefined;
  detail?: string | undefined;
  landedSha?: string | undefined;
}
export interface LandingState {
  enabled: boolean;
  target: string;
  items: LandItem[];
}
export interface LandingOptions extends LandingState {
  now?: (() => number) | undefined;
  onApprove(i: LandItem): void;
  onHold(i: LandItem): void;
  onUndo(i: LandItem): void;
  onOpen(i: LandItem): void;
}
export interface Landing {
  update(state: LandingState): void;
  tick(): void;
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

export function fmtAge(sec: number): string {
  const s = Math.max(0, Math.floor(sec));
  if (s < 60) {
    return `${s}s`;
  }
  if (s < 3600) {
    return `${Math.floor(s / 60)}m`;
  }
  return `${Math.floor(s / 3600)}h`;
}

export function reasonText(i: LandItem, held = false): string {
  switch (i.reason) {
    case "conflict": {
      const m = i.detail?.match(/(\d+)\s*files?/i);
      return m ? `conflict · ${m[1]} file${m[1] === "1" ? "" : "s"}` : "conflict";
    }
    case "red":
      return "tests red";
    case "base_red":
      return "main is red";
    case "moved":
      return held ? "head moved, approve again" : "head moved";
    case "rejected":
      return "draft/closed";
    case "refused":
      return "push refused";
    default:
      return "";
  }
}

interface Ctx {
  opts: LandingOptions;
  age: (i: LandItem) => string;
  expanded: Set<number>;
  confirming: Set<number>;
  render: () => void;
  landedOpen: boolean;
}

function makeRow(ctx: Ctx, i: LandItem, tone: string): HTMLElement {
  const r = el("article", "yl-row");
  r.dataset.state = i.state;
  r.dataset.tone = tone;
  r.dataset.pr = String(i.pr);
  r.tabIndex = 0;
  r.onkeydown = (e) => {
    if (e.key === "Enter" && e.target === r) {
      ctx.opts.onOpen(i);
    }
  };
  return r;
}
const line = (...kids: (HTMLElement | string)[]) => {
  const l = el("div", "yl-line");
  l.append(...kids);
  return l;
};
const titleEl = (i: LandItem) => el("span", "yl-title", `#${i.pr} ${i.title}`);
const btn = (label: string, cls: string, fn: () => void) => {
  const b = el("button", `yl-btn ${cls}`, label);
  b.type = "button";
  b.onclick = (e) => {
    e.stopPropagation();
    fn();
  };
  return b;
};

function landingRow(ctx: Ctx, i: LandItem): HTMLElement {
  const r = makeRow(ctx, i, "run");
  r.onclick = () => ctx.opts.onOpen(i);
  r.append(line(titleEl(i), el("span", "yl-meta", `landing ${ctx.age(i)}`)));
  r.append(el("div", "yl-sub", [i.ticket, "landing"].filter(Boolean).join(" · ")));
  return r;
}
function queuedRow(ctx: Ctx, i: LandItem): HTMLElement {
  const r = makeRow(ctx, i, "mut");
  r.onclick = () => ctx.opts.onOpen(i);
  r.append(
    line(
      el("span", "yl-num", i.position === undefined ? "·" : String(i.position)),
      titleEl(i),
      el("span", "yl-meta", `waiting ${ctx.age(i)}`),
    ),
  );
  return r;
}
function heldRow(ctx: Ctx, i: LandItem): HTMLElement {
  const r = makeRow(ctx, i, "warn");
  r.onclick = () => ctx.opts.onOpen(i);
  const why = [...(i.heldFor ?? [])];
  const rt = reasonText(i, true);
  if (rt) {
    why.unshift(rt);
  }
  r.append(
    line(
      titleEl(i),
      el("span", "yl-meta", `held ${ctx.age(i)}`),
      btn("Approve", "yl-approve", () => ctx.opts.onApprove(i)),
      btn("Keep held", "yl-keep", () => ctx.opts.onHold(i)),
    ),
    el("div", "yl-sub", why.join(" · ")),
  );
  return r;
}
function backRow(ctx: Ctx, i: LandItem): HTMLElement {
  const r = makeRow(ctx, i, "bad");
  const open = ctx.expanded.has(i.pr);
  r.setAttribute("aria-ctx.expanded", String(open));
  r.onclick = () => {
    if (ctx.expanded.has(i.pr)) {
      ctx.expanded.delete(i.pr);
    } else {
      ctx.expanded.add(i.pr);
    }
    ctx.render();
  };
  r.onkeydown = (e) => {
    if (e.key === "Enter" && e.target === r) {
      ctx.opts.onOpen(i);
    }
  };
  r.append(line(titleEl(i), el("span", "yl-reason", reasonText(i)), el("span", "yl-meta", ctx.age(i))));
  if (open) {
    r.append(el("div", "yl-detail", i.detail ?? "No detail."));
  }
  return r;
}
function landedRow(ctx: Ctx, i: LandItem): HTMLElement {
  const r = makeRow(ctx, i, "done");
  r.onclick = () => ctx.opts.onOpen(i);
  const t = titleEl(i);
  const parts: (HTMLElement | string)[] = [t];
  if (i.state === "undone") {
    t.classList.add("yl-struck");
    parts.push(el("span", "yl-meta", `undone ${ctx.age(i)}`));
  } else {
    const sha = (i.landedSha ?? "").slice(0, 7);
    parts.push(el("code", "yl-sha", sha), el("span", "yl-meta", ctx.age(i)));
    if (ctx.confirming.has(i.pr)) {
      parts.push(
        el("span", "yl-ask", `Revert ${sha}?`),
        btn("Yes", "yl-yes", () => {
          ctx.confirming.delete(i.pr);
          ctx.opts.onUndo(i);
          ctx.render();
        }),
        btn("No", "yl-no", () => {
          ctx.confirming.delete(i.pr);
          ctx.render();
        }),
      );
    } else {
      parts.push(
        btn("Undo", "yl-undo", () => {
          ctx.confirming.add(i.pr);
          ctx.render();
        }),
      );
    }
  }
  r.append(line(...parts));
  return r;
}

const section = (title: string, cls: string, rows: HTMLElement[]): HTMLElement => {
  const s = el("section", `yl-sec ${cls}`);
  s.append(el("h3", "yl-h", title), ...rows);
  return s;
};

function countsEl(groups: [number, string][]): HTMLElement {
  const counts = el("div", "yl-counts");
  for (const [n, label] of groups) {
    if (n > 0) {
      counts.append(el("span", undefined, `${n} ${label}`));
    }
  }
  return counts;
}

function landedSection(landed: LandItem[], ctx: Ctx): HTMLElement {
  const s = el("section", "yl-sec yl-landed");
  const h = el("button", "yl-h yl-toggle", `Landed today (${landed.length}) ${ctx.landedOpen ? "▾" : "▸"}`);
  h.type = "button";
  h.setAttribute("aria-expanded", String(ctx.landedOpen));
  h.onclick = () => {
    ctx.landedOpen = !ctx.landedOpen;
    ctx.render();
  };
  s.append(h);
  if (ctx.landedOpen) {
    s.append(...landed.map((i) => landedRow(ctx, i)));
  }
  return s;
}

function bodyParts(state: LandingState, ctx: Ctx): HTMLElement[] {
  const by = (s: LandState) => state.items.filter((i) => i.state === s);
  const landingNow = by("landing");
  const queued = by("queued").sort((a, b) => (a.position ?? 1e9) - (b.position ?? 1e9));
  const held = by("held");
  const back = by("sent_back");
  const landed = state.items.filter((i) => i.state === "landed" || i.state === "undone");
  const parts: HTMLElement[] = [
    countsEl([
      [landingNow.length, "landing"],
      [queued.length, "waiting"],
      [held.length, "held"],
      [back.length, "sent back"],
    ]),
  ];
  if (state.items.some((i) => i.reason === "base_red")) {
    const b = el("div", "yl-banner", "main is red: nothing can land");
    b.setAttribute("role", "alert");
    parts.push(b);
  }
  if (landingNow.length === 0 && queued.length === 0) {
    parts.push(el("p", "yl-empty", "Nothing waiting to land."));
  }
  const sections: [string, string, LandItem[], (c: Ctx, i: LandItem) => HTMLElement][] = [
    ["Landing", "yl-landing", landingNow, landingRow],
    ["Queue", "yl-queue", queued, queuedRow],
    [`Needs your approval (${held.length})`, "yl-held", held, heldRow],
    [`Sent back (${back.length})`, "yl-back", back, backRow],
  ];
  for (const [title, cls, items, row] of sections) {
    if (items.length > 0) {
      parts.push(
        section(
          title,
          cls,
          items.map((i) => row(ctx, i)),
        ),
      );
    }
  }
  if (landed.length > 0) {
    parts.push(landedSection(landed, ctx));
  }
  return parts;
}

export function landing(root: HTMLElement, opts: LandingOptions): Landing {
  let state: LandingState = { enabled: opts.enabled, target: opts.target, items: opts.items };
  const now = opts.now ?? (() => Date.now() / 1000);
  const expanded = new Set<number>();
  const confirming = new Set<number>();
  const ctx: Ctx = { opts, age: (i) => fmtAge(now() - i.since), expanded, confirming, render: () => render(), landedOpen: false };
  root.classList.add("yl");

  function render(): void {
    const head = el("header", "yl-head");
    head.append(el("b", undefined, `LANDING → ${state.target}`));
    if (!state.enabled) {
      root.replaceChildren(head, el("p", "yl-empty", "Landing is off. Nothing merges on your behalf."));
      return;
    }
    root.replaceChildren(head, ...bodyParts(state, ctx));
  }

  render();
  return {
    update(s) {
      state = s;
      render();
    },
    tick: render,
  };
}
