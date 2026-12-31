const must = <T>(v: T | null | undefined): T => {
  if (v === null || v === undefined) {
    throw new Error("missing");
  }
  return v;
};
export type StageState = "pending" | "running" | "done" | "failed" | "back";
export interface Stage {
  id: string;
  label: string;
  state: StageState;
  attempts: number;
  ms?: number | undefined;
  cost?: number | undefined;
  fails?: number | undefined;
  note?: string | undefined;
  proof?: { before: boolean | null; after: boolean | null };
}
export interface StagesOptions {
  stages: Stage[];
  selected?: string | null | undefined;
  onSelect(id: string | null): void;
}
export interface Stages {
  update(stages: Stage[]): void;
  select(id: string | null): void;
}

const MARK: Record<StageState, string> = { done: "✓", running: "◐", failed: "✗", pending: "○", back: "↩" };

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

export function fmtTime(ms: number): string {
  const s = Math.max(0, Math.round(ms / 1000));
  if (s < 60) {
    return `${s}s`;
  }
  if (s < 3600) {
    return `${Math.floor(s / 60)}m${String(s % 60).padStart(2, "0")}s`;
  }
  return `${Math.floor(s / 3600)}h${String(Math.floor((s % 3600) / 60)).padStart(2, "0")}m`;
}

function proofBroken(s: Stage): boolean {
  return s.proof?.before === false;
}

function markOf(s: Stage): string {
  if (s.proof) {
    if (proofBroken(s)) {
      return "?";
    }
    if (s.proof.before === true && s.proof.after === true) {
      return "✓";
    }
    if (s.proof.before === true) {
      return "✗→…";
    }
  }
  return MARK[s.state];
}

function afterMark(after: boolean | null | undefined): string {
  if (after === true) {
    return "✓";
  }
  return after === false ? "✗" : "…";
}

function stateText(s: Stage): string {
  if (proofBroken(s)) {
    return "proof broken";
  }
  return s.state === "back" ? "sent back" : s.state;
}

function proofDetail(s: Stage): string {
  const p = must(s.proof);
  if (p.before === false) {
    return "Test passed before the fix: not a reproduction ✗";
  }
  const b = p.before === true ? "✓" : "…";
  const a = afterMark(p.after);
  return `Test fails before the fix ${b} · passes after ${a}`;
}

function detailOf(s: Stage): { text: string; bad: boolean } {
  if (s.state === "failed") {
    return { text: s.note ? `${s.label} failed · ${s.note}` : `${s.label} failed`, bad: true };
  }
  if (s.proof) {
    return { text: proofDetail(s), bad: proofBroken(s) };
  }
  const parts = [s.label];
  if (s.attempts > 0) {
    parts.push(`try ${s.attempts}`);
  }
  if (s.ms !== undefined) {
    parts.push(fmtTime(s.ms));
  }
  if (s.cost !== undefined) {
    parts.push(`$${s.cost.toFixed(2)}`);
  }
  if (s.note) {
    parts.push(s.note);
  }
  return { text: parts.join(" · "), bad: false };
}

function titleOf(s: Stage): string {
  const state = stateText(s);
  return `${s.label}: ${state}${s.attempts > 1 ? `, attempt ${s.attempts}` : ""}`;
}

export function stages(root: HTMLElement, opts: StagesOptions): Stages {
  let list = opts.stages;
  let selected: string | null = opts.selected ?? null;
  root.classList.add("ys2");
  const row = el("div", "ys2-row");
  const detail = el("div", "ys2-detail");
  detail.setAttribute("aria-live", "polite");
  root.replaceChildren(row, detail);

  const focusStage = (): Stage | undefined =>
    list.find((s) => s.state === "failed") ?? list.find((s) => s.id === selected) ?? list.find((s) => s.state === "running") ?? list.at(-1);

  const toggle = (id: string): void => choose(selected === id ? null : id);

  function choose(id: string | null): void {
    selected = id;
    render();
    opts.onSelect(id);
  }

  function chipEl(s: Stage): HTMLElement {
    const b = el("button", "ys2-chip");
    b.type = "button";
    b.dataset.state = s.state;
    if (proofBroken(s)) {
      b.dataset.tone = "bad";
    }
    b.title = titleOf(s);
    b.setAttribute("aria-pressed", String(selected === s.id));
    b.append(el("span", "ys2-mark", markOf(s)), el("span", "ys2-label", s.label));
    if (s.attempts > 1) {
      b.append(el("span", "ys2-att", `·${s.attempts}`));
    }
    b.addEventListener("click", () => toggle(s.id));
    return b;
  }

  function pillEl(sel: Stage): HTMLElement {
    const pill = el("button", "ys2-pill", `${sel.label} only ✕`);
    pill.type = "button";
    pill.title = `Show all stages again (now showing ${sel.label} only)`;
    pill.addEventListener("click", () => choose(null));
    return pill;
  }

  function showDetail(): void {
    const f = focusStage();
    const d = f ? detailOf(f) : { text: "", bad: false };
    detail.textContent = d.text;
    if (d.bad) {
      detail.dataset.tone = "bad";
    } else {
      delete detail.dataset.tone;
    }
  }

  function render(): void {
    if (selected !== null && !list.some((s) => s.id === selected)) {
      selected = null;
    }
    row.replaceChildren(...list.map(chipEl));
    const sel = list.find((s) => s.id === selected);
    if (sel) {
      row.append(pillEl(sel));
    }
    showDetail();
  }

  render();
  return {
    update(next) {
      list = next;
      render();
    },
    select(id) {
      selected = id;
      render();
    },
  };
}

export interface RunPlace {
  where: "direct" | "sandbox";
  source: "default" | "yose.toml";
  ok: boolean;
}

export function runPlace(place: RunPlace, opts?: { compact?: boolean | undefined }): HTMLElement {
  const e = el("span", "ys2-place");
  if (place.where === "direct") {
    if (opts?.compact) {
      e.hidden = true;
      return e;
    }
    e.dataset.where = "direct";
    e.textContent = "direct";
    e.title = `Runs on this PC as you, no sandbox. ${place.source === "yose.toml" ? "Set by yose.toml." : "Default: this project has no yose.toml setting."}`;
    return e;
  }
  e.dataset.where = "sandbox";
  e.dataset.ok = String(place.ok);
  if (place.ok) {
    e.textContent = "sandbox";
    e.title = "Agent commands run in a sandbox. Set by yose.toml on the base branch. The check step still runs directly.";
  } else {
    e.textContent = "sandbox ✗";
    e.title = "Sandbox could not start, so the run stopped. Nothing ran outside it.";
  }
  return e;
}
