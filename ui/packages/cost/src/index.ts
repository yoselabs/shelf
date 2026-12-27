import { type CostRow, totalSpent } from "@shelf/ui-contract";

export interface Cost {
  update(rows: CostRow[]): void;
}

function fillOf(spent: number, ceil: number): HTMLElement {
  const fill = document.createElement("i");
  fill.style.width = `${ceil > 0 ? Math.min(100, (spent / ceil) * 100) : 0}%`;
  return fill;
}

function rowEl(r: CostRow): HTMLElement {
  const d = document.createElement("div");
  d.className = "yc-row";
  const name = document.createElement("span");
  name.textContent = r.run;
  const bar = document.createElement("span");
  bar.className = "yc-bar";
  const val = document.createElement("span");
  if (r.spent === null) {
    bar.dataset.unknown = "true";
    val.textContent = "?";
  } else {
    const ceil = r.budgetUsd ?? 0;
    bar.append(fillOf(r.spent, ceil));
    if (ceil > 0 && r.spent >= ceil) {
      d.dataset.over = "true";
    }
    val.textContent = `$${r.spent.toFixed(2)}${ceil > 0 ? ` / $${ceil.toFixed(2)}` : ""}`;
  }
  d.append(name, bar, val);
  return d;
}

export function cost(el: HTMLElement, rows: CostRow[]): Cost {
  function render(rs: CostRow[]): void {
    el.classList.add("yc");
    const t = totalSpent(rs);
    const head = document.createElement("div");
    head.className = "yc-total";
    head.textContent = `total $${t.known.toFixed(2)}${t.unknown ? ` + ${t.unknown} unknown` : ""}`;
    const lines = rs.map(rowEl);
    el.replaceChildren(head, ...lines);
  }
  render(rows);
  return { update: render };
}
