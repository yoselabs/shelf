import { type Ticket, ticketProgress } from "@shelf/ui-contract";

export interface TicketView {
  update(t: Ticket): void;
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

function headEl(t: Ticket): HTMLElement {
  const head = el("div", "yk-head");
  head.append(el("span", "yk-id", t.id), el("span", "yk-status", t.status));
  for (const l of t.labels ?? []) {
    head.append(el("span", "yk-label", l));
  }
  return head;
}

function acceptanceEls(t: Ticket): HTMLElement[] {
  const p = ticketProgress(t);
  const h = el("h4", "yk-sub", `Done when (${p.done} of ${p.total})`);
  const bar = el("i", "yk-bar");
  const fill = el("b");
  fill.style.width = `${Math.round((p.done / p.total) * 100)}%`;
  bar.append(fill);
  const ul = el("ul", "yk-acc");
  for (const a of t.acceptance) {
    const li = el("li", undefined, `${a.done ? "☑" : "☐"} ${a.text}`);
    li.dataset.done = String(a.done);
    ul.append(li);
  }
  return [h, bar, ul];
}

function linkEl(l: { title: string; url: string }): HTMLElement {
  const a = el("a", undefined, l.title);
  a.href = l.url;
  a.target = "_blank";
  a.rel = "noreferrer noopener";
  const li = el("li");
  li.append(a);
  return li;
}

function linkEls(t: Ticket): HTMLElement[] {
  const links = (t.links ?? []).filter((l) => /^https?:\/\//.test(l.url));
  if (links.length === 0) {
    return [];
  }
  const ul = el("ul", "yk-links");
  ul.append(...links.map(linkEl));
  return [el("h4", "yk-sub", "Links"), ul];
}

function ticketParts(t: Ticket): HTMLElement[] {
  const parts: HTMLElement[] = [headEl(t), el("h3", "yk-title", t.title), el("p", "yk-desc", t.description)];
  if (t.blockedBy?.length) {
    parts.push(el("div", "yk-blocked", `Blocked by ${t.blockedBy.join(", ")}`));
  }
  if (ticketProgress(t).total) {
    parts.push(...acceptanceEls(t));
  }
  parts.push(...linkEls(t));
  return parts;
}

export function ticket(root: HTMLElement, initial: Ticket): TicketView {
  function render(t: Ticket): void {
    root.classList.add("yk");
    root.replaceChildren(...ticketParts(t));
  }
  render(initial);
  return { update: render };
}
