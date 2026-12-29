import type { Lane, RunCard } from "@shelf/ui-contract";
import { must } from "@shelf/ui-contract/must";
import { clock, unseen } from "@shelf/ui-contract/summary";
import { waitText } from "@shelf/ui-contract/waiting";

const newCount = (n: number, word: string): string => (n ? `${n} new ${word}${n === 1 ? "" : "s"}` : "");
const HEALTH_TITLE: Record<string, string> = { stuck: "maybe stuck", quiet: "quiet", blocked: "waiting for you" };

export interface LaneDef {
  id: Lane;
  title: string;
  color: string;
}
export interface BoardOptions {
  lanes: LaneDef[];
  cards: RunCard[];
  onMove?: ((card: RunCard, from: Lane, to: Lane) => void) | undefined;
  onSelect?: ((card: RunCard) => void) | undefined;
  seenAt?: ((id: string) => number) | undefined;
  now?: (() => number) | undefined;
  swimlanes?: { id: string; title: string; note?: string | undefined }[];
}
export interface Board {
  update(cards: RunCard[]): void;
  cards(): RunCard[];
}

export function board(el: HTMLElement, opts: BoardOptions): Board {
  const { lanes, onMove, onSelect, swimlanes } = opts;
  let state = opts.cards.map((c) => ({ ...c }));

  function move(id: string, lane: Lane, refocus = false, swim?: string): void {
    const c = state.find((x) => x.id === id);
    if (!c || (c.lane === lane && (swim === undefined || c.swim === swim))) {
      return;
    }
    const from = c.lane;
    c.lane = lane;
    if (swim !== undefined) {
      c.swim = swim;
    }
    render();
    onMove?.(c, from, lane);
    if (refocus) {
      [...el.querySelectorAll<HTMLElement>(".yb-card")].find((n) => n.dataset.id === id)?.focus();
    }
  }

  function metaEl(c: RunCard): HTMLElement {
    const m = document.createElement("div");
    m.className = "yb-meta";
    const hot = c.budgetUsd !== undefined && c.cost !== null && c.cost >= c.budgetUsd * 0.8;
    const parts = [c.id, c.slot, hot ? `$${c.cost?.toFixed(2)} / $${c.budgetUsd?.toFixed(2)}` : undefined];
    for (const p of parts) {
      if (p) {
        const s = document.createElement("span");
        s.textContent = p;
        m.append(s);
      }
    }
    return m;
  }

  function healthEl(c: RunCard, health: string): HTMLElement {
    const h = document.createElement("div");
    h.className = "yb-health";
    h.dataset.health = health;
    const dot = document.createElement("span");
    dot.className = "yb-hdot";
    dot.title = HEALTH_TITLE[health] ?? "working";
    h.append(dot);
    const bits: string[] = [];
    if (c.elapsedSec !== undefined) {
      bits.push(clock(c.elapsedSec));
    }
    if (c.failed) {
      bits.push(`${c.failed} failed`);
    }
    h.append(bits.join(" · "));
    return h;
  }

  function waitEl(wait: NonNullable<RunCard["wait"]>): HTMLElement {
    const w = document.createElement("div");
    w.className = "yb-wait";
    w.textContent = waitText(wait, (opts.now ?? (() => Date.now() / 1000))());
    return w;
  }

  function newDot(fresh: { failures: number; questions: number }): HTMLElement {
    const dot = document.createElement("span");
    dot.className = "yb-new";
    dot.dataset.kind = fresh.questions > 0 ? "question" : "failure";
    const news = [newCount(fresh.failures, "failure"), newCount(fresh.questions, "question")].filter(Boolean);
    dot.title = `${news.join(", ")} since you last looked`;
    dot.setAttribute("role", "img");
    dot.setAttribute("aria-label", dot.title);
    return dot;
  }

  function statusEls(c: RunCard): HTMLElement[] {
    const out: HTMLElement[] = [];
    if (c.wait) {
      out.push(waitEl(c.wait));
    } else if (c.health && c.lane !== "ready" && c.lane !== "done") {
      out.push(healthEl(c, c.health));
    }
    const fresh = unseen(c.attention, opts.seenAt?.(c.id) ?? Number.POSITIVE_INFINITY);
    if (fresh.failures + fresh.questions > 0) {
      out.push(newDot(fresh));
    }
    return out;
  }

  function cardKey(c: RunCard, e: KeyboardEvent): void {
    const i = lanes.findIndex((x) => x.id === c.lane);
    const next = lanes[i + 1];
    const prev = lanes[i - 1];
    if (e.key === "ArrowRight" && next) {
      move(c.id, next.id, true);
    } else if (e.key === "ArrowLeft" && prev) {
      move(c.id, prev.id, true);
    } else if (e.key === "Enter") {
      onSelect?.(c);
    }
  }

  function cardEl(c: RunCard, l: LaneDef): HTMLElement {
    const d = document.createElement("div");
    d.className = "yb-card";
    d.draggable = true;
    d.tabIndex = 0;
    d.dataset.id = c.id;
    d.style.setProperty("--yb-c", l.color);
    const t = document.createElement("div");
    t.className = "yb-title";
    t.textContent = c.title;
    if (c.budgetUsd !== undefined && c.cost !== null && c.cost >= c.budgetUsd) {
      d.dataset.overBudget = "true";
    }
    d.append(t, metaEl(c));
    if (c.wait) {
      d.dataset.waiting = "true";
    }
    d.append(...statusEls(c));
    d.ondragstart = (e) => e.dataTransfer?.setData("text/plain", c.id);
    d.onclick = () => onSelect?.(c);
    d.onkeydown = (e) => cardKey(c, e);
    return d;
  }

  function dropZone(l: LaneDef, items: RunCard[], swim?: string): HTMLElement {
    const drop = document.createElement("div");
    drop.className = "yb-drop";
    drop.dataset.lane = l.id;
    if (swim !== undefined) {
      drop.dataset.swim = swim;
    }
    drop.ondragover = (e) => {
      e.preventDefault();
      drop.classList.add("yb-over");
    };
    drop.ondragleave = () => drop.classList.remove("yb-over");
    drop.ondrop = (e) => {
      e.preventDefault();
      drop.classList.remove("yb-over");
      move(e.dataTransfer?.getData("text/plain") ?? "", l.id, false, swim);
    };
    drop.append(...items.map((c) => cardEl(c, l)));
    return drop;
  }

  function renderSwim(rows: NonNullable<BoardOptions["swimlanes"]>): void {
    el.classList.add("yb", "yb-swim");
    el.style.gridTemplateColumns = `120px repeat(${lanes.length}, minmax(150px, 1fr))`;
    const cells: HTMLElement[] = [document.createElement("div")];
    for (const l of lanes) {
      const h = document.createElement("h3");
      h.textContent = `${l.title} ${state.filter((c) => c.lane === l.id).length}`;
      cells.push(h);
    }
    const known = new Set(rows.map((r) => r.id));
    for (const row of rows) {
      const head = document.createElement("div");
      head.className = "yb-rowhead";
      const t = document.createElement("strong");
      t.textContent = row.title;
      head.append(t);
      if (row.note) {
        const n = document.createElement("span");
        n.textContent = row.note;
        head.append(n);
      }
      cells.push(head);
      for (const l of lanes) {
        const items = state.filter(
          (c) => c.lane === l.id && (c.swim === row.id || (c.swim === undefined || !known.has(c.swim) ? row === rows[0] : false)),
        );
        cells.push(dropZone(l, items, row.id));
      }
    }
    el.replaceChildren(...cells);
  }

  function render(): void {
    if (swimlanes?.length) {
      renderSwim(swimlanes);
      return;
    }
    el.classList.add("yb");
    el.replaceChildren(
      ...lanes.map((l) => {
        const col = document.createElement("div");
        col.className = "yb-col";
        const items = state.filter((c) => c.lane === l.id);
        const h = document.createElement("h3");
        h.innerHTML = "<span></span><span></span>";
        must(h.children[0]).textContent = l.title;
        must(h.children[1]).textContent = String(items.length);
        const drop = document.createElement("div");
        drop.className = "yb-drop";
        drop.dataset.lane = l.id;
        drop.ondragover = (e) => {
          e.preventDefault();
          drop.classList.add("yb-over");
        };
        drop.ondragleave = () => drop.classList.remove("yb-over");
        drop.ondrop = (e) => {
          e.preventDefault();
          drop.classList.remove("yb-over");
          move(e.dataTransfer?.getData("text/plain") ?? "", l.id);
        };
        drop.append(...items.map((c) => cardEl(c, l)));
        col.append(h, drop);
        return col;
      }),
    );
  }

  render();
  return {
    update(n) {
      state = n.map((c) => ({ ...c }));
      render();
    },
    cards: () => state,
  };
}
