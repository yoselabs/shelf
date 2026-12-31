import { FEATURE_PHASES, type FeatureCard, type FeaturePhase, progressText } from "@shelf/ui-contract/feature";

export interface FeatureBoardOptions {
  cards: FeatureCard[];
  onSelect?: ((card: FeatureCard) => void) | undefined;
}
export interface FeatureBoard {
  update(cards: FeatureCard[]): void;
}

const TITLE: Record<FeaturePhase, string> = {
  shaping: "Shaping",
  building: "Building",
  checking: "Checking",
  review: "Ready for review",
  merged: "Merged",
};

function el<K extends keyof HTMLElementTagNameMap>(tag: K, props: { cls?: string; text?: string } = {}): HTMLElementTagNameMap[K] {
  return Object.assign(document.createElement(tag), { className: props.cls ?? "", textContent: props.text ?? "" });
}

function bar(c: FeatureCard): HTMLElement {
  const t = c.tasks;
  const b = el("div", { cls: "yfb-bar" });
  b.setAttribute("role", "img");
  b.setAttribute("aria-label", progressText(t));
  for (const [kind, n] of [
    ["merged", t.merged],
    ["running", t.running],
    ["stuck", t.stuck],
    ["waiting", t.waiting],
  ] as const) {
    if (n > 0 && t.total > 0) {
      const seg = el("i");
      seg.dataset.kind = kind;
      seg.style.flexGrow = String(n);
      b.append(seg);
    }
  }
  const rest = t.total - t.merged - t.running - t.stuck - t.waiting;
  if (rest > 0) {
    const seg = el("i");
    seg.dataset.kind = "todo";
    seg.style.flexGrow = String(rest);
    b.append(seg);
  }
  return b;
}

function cardEl(c: FeatureCard, onSelect: FeatureBoardOptions["onSelect"]): HTMLElement {
  const a = el("article", { cls: "yfb-card" });
  a.tabIndex = 0;
  a.dataset.id = c.id;
  a.dataset.attention = String(Boolean(c.needs) || c.tasks.stuck > 0);
  const hot = c.budgetUsd !== undefined && c.cost !== null && c.cost >= c.budgetUsd * 0.8;
  a.append(el("div", { cls: "yfb-title", text: c.title }), el("div", { cls: "yfb-id", text: c.id }));
  if (c.tasks.total > 0) {
    a.append(bar(c), el("div", { cls: "yfb-prog", text: progressText(c.tasks) }));
  }
  if (c.proven) {
    const done = c.proven.done === c.proven.total;
    const p = el("div", { cls: "yfb-proof", text: `${c.proven.done} of ${c.proven.total} promises proven` });
    p.dataset.ok = String(done);
    a.append(p);
  }
  if (c.needs) {
    a.append(el("div", { cls: "yfb-needs", text: c.needs }));
  }
  if (hot && c.cost !== null) {
    a.append(el("div", { cls: "yfb-cost", text: `$${c.cost.toFixed(2)} / $${(c.budgetUsd ?? 0).toFixed(2)}` }));
  }
  const open = () => onSelect?.(c);
  a.onclick = open;
  a.onkeydown = (e) => {
    if (e.key === "Enter") {
      open();
    }
  };
  return a;
}

export function featureBoard(root: HTMLElement, opts: FeatureBoardOptions): FeatureBoard {
  root.classList.add("yfb");
  function render(cards: FeatureCard[]): void {
    root.replaceChildren(
      ...FEATURE_PHASES.map((ph) => {
        const mine = cards.filter((c) => c.phase === ph);
        const col = el("section", { cls: "yfb-col" });
        col.dataset.phase = ph;
        const head = el("h3");
        head.append(el("span", { text: TITLE[ph] }), el("span", { cls: "yfb-n", text: String(mine.length) }));
        col.append(head, ...mine.map((c) => cardEl(c, opts.onSelect)));
        return col;
      }),
    );
  }
  render(opts.cards);
  return { update: render };
}
