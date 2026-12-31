import { type FloorSlot, floorCounts, type SlotState } from "@shelf/ui-contract";
import { waitText, waitTone } from "@shelf/ui-contract/waiting";

export interface FloorOptions {
  slots: FloorSlot[];
  queue?: { id: string; title: string }[];
  now?: (() => number) | undefined;
  onSelect?: ((ticketId: string) => void) | undefined;
}
export interface Floor {
  update(slots: FloorSlot[], queue?: { id: string; title: string }[]): void;
  tick(): void;
}

const PILL: Record<SlotState, string> = {
  starting: "starting",
  running: "running",
  stuck: "stuck",
  look: "your look",
  free: "free",
  idle: "idle",
  held: "waiting on you",
  waiting: "waiting",
};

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
  return `${Math.floor(s / 3600)}h ${Math.floor((s % 3600) / 60)}m`;
}

function pill(s: FloorSlot, now: () => number): string {
  if (s.state === "stuck") {
    return `stuck${s.since === undefined ? "" : ` ${fmtAge(now() - s.since)}`}`;
  }
  return PILL[s.state];
}

function startingBit(s: FloorSlot, now: () => number): string {
  const age = s.since === undefined ? "" : ` ${fmtAge(now() - s.since)}`;
  return `starting${age}${s.startup ? ` · ${s.startup}` : ""}`;
}

function detailBit(s: FloorSlot, now: () => number): string {
  if (s.state === "starting") {
    return startingBit(s, now);
  }
  if (s.state === "waiting") {
    return s.wait ? waitText(s.wait, now()) : (s.doing ?? "Waiting");
  }
  if (!s.doing) {
    return "";
  }
  return `${s.doing}${s.since !== undefined && s.state !== "held" ? ` · ${fmtAge(now() - s.since)}` : ""}`;
}

function subBits(s: FloorSlot, ticket: { id: string; feature?: string | undefined }, now: () => number): string[] {
  return [ticket.id, ticket.feature ? `of ${ticket.feature}` : "", detailBit(s, now), s.state === "held" ? (s.idleWhy ?? "") : ""].filter(
    Boolean,
  );
}

function ticketRow(
  art: HTMLElement,
  s: FloorSlot,
  ticket: NonNullable<FloorSlot["ticket"]>,
  ctx: { now: () => number; opts: FloorOptions },
): void {
  art.append(el("div", "yf-title", ticket.title), el("div", "yf-sub", subBits(s, ticket, ctx.now).join(" · ")));
  art.tabIndex = 0;
  const open = () => ctx.opts.onSelect?.(ticket.id);
  art.onclick = open;
  art.onkeydown = (e) => {
    if (e.key === "Enter") {
      open();
    }
  };
}

function headEl(s: FloorSlot, now: () => number): HTMLElement {
  const head = el("div", "yf-head");
  head.append(el("b", undefined, s.name), el("span", "yf-lane", s.lane), el("span", "yf-pill", pill(s, now)));
  if (s.problems) {
    head.append(el("span", "yf-warn", `⚠ ${s.problems}`));
  }
  return head;
}

function row(s: FloorSlot, ctx: { now: () => number; opts: FloorOptions }): HTMLElement {
  const art = el("article", "yf-slot");
  art.dataset.state = s.state;
  if (s.state === "waiting" && s.wait) {
    art.dataset.tone = waitTone(s.wait, ctx.now());
  }
  art.append(headEl(s, ctx.now));
  if (s.ticket) {
    ticketRow(art, s, s.ticket, ctx);
  } else {
    art.append(el("div", "yf-title", s.state === "free" ? "Free" : "Idle"), el("div", "yf-sub", s.idleWhy ?? ""));
  }
  return art;
}

export function floor(root: HTMLElement, opts: FloorOptions): Floor {
  let slots = opts.slots;
  let queue = opts.queue ?? [];
  const now = opts.now ?? (() => Date.now() / 1000);
  root.classList.add("yf");

  function render(): void {
    const c = floorCounts(slots);
    const counts = el("div", "yf-counts");
    const add = (cls: string, n: number, label: string, always = false) => {
      if (n > 0 || always) {
        const sp = el("span", undefined, `${n} ${label}`);
        sp.dataset.tone = cls;
        counts.append(sp);
      }
    };
    add("run", c.running, "running", true);
    add("wait", c.waiting, "waiting");
    add("bad", c.stuck, "stuck");
    add("you", c.look, "your look");
    add("mut", c.free, "free", true);
    const parts: HTMLElement[] = [counts, ...slots.map((s) => row(s, { now, opts }))];
    if (queue.length > 0) {
      const q = el("div", "yf-queue");
      q.append(el("b", undefined, `Up next (${queue.length})`));
      for (const t of queue) {
        const b = el("button", "yf-q", `${t.id} · ${t.title}`);
        b.type = "button";
        b.onclick = () => opts.onSelect?.(t.id);
        q.append(b);
      }
      parts.push(q);
    }
    root.replaceChildren(...parts);
  }

  render();
  return {
    update(s, q) {
      slots = s;
      if (q) {
        queue = q;
      }
      render();
    },
    tick: render,
  };
}
