import {
  blockers,
  type CommentType,
  type EvidenceItem,
  type FeatureView,
  type Finding,
  type Merge,
  type Point,
  type PointState,
  type ReviewComment,
  pointState,
  standing,
} from "@shelf/ui-contract/review";

export type ReviewIntent =
  | { kind: "comment"; layer: 1 | 2 | 3 | 4; ref: string; type: CommentType; text: string }
  | { kind: "waive" | "look"; point: string; text: string }
  | { kind: "accept" }
  | { kind: "send_back" };

export interface ReviewOptions {
  view: FeatureView;
  artifactUrl: (path: string) => string;
  onIntent: (intent: ReviewIntent) => void;
}
export interface Review {
  update(view: FeatureView): void;
}

const STATE_TEXT: Record<PointState, string> = {
  proven: "Proven",
  failed: "Failed",
  stale: "Out of date",
  unproven: "Not proven",
  look: "Needs your look",
  waived: "Waived by you",
  looked: "You looked",
};
const STATE_ICON: Record<PointState, string> = { proven: "✓", failed: "✕", stale: "⟳", unproven: "?", look: "👁", waived: "↷", looked: "✓" };
const KIND_TEXT = { behavior: "Behaviour", data: "Data", interface: "Interface" } as const;
const LEVEL_ORDER = { high: 0, medium: 1, low: 2 } as const;
const COLLAPSE_AT = 40;

type Kid = Node | string | false | undefined;

function h<K extends keyof HTMLElementTagNameMap>(tag: K, cls: string | undefined, ...kids: Kid[]): HTMLElementTagNameMap[K] {
  const e = document.createElement(tag);
  if (cls) {
    e.className = cls;
  }
  for (const k of kids) {
    if (k !== false && k !== undefined) {
      e.append(k);
    }
  }
  return e;
}

function btn(label: string, cls: string, on: () => void, disabled = false): HTMLButtonElement {
  const b = h("button", cls, label);
  b.type = "button";
  b.disabled = disabled;
  b.onclick = on;
  return b;
}

const plural = (n: number, w: string): string => `${n} ${w}${n === 1 ? "" : "s"}`;

export function review(root: HTMLElement, opts: ReviewOptions): Review {
  let view = opts.view;
  const drafts = new Map<string, { text: string; type: CommentType }>();
  const open = new Set<string>();
  const caseOf = new Map<string, string>();
  const expanded = new Set<string>();
  root.classList.add("yr");

  const redraw = (): void => render();
  const draftKey = (layer: number, ref: string): string => `${layer}:${ref}`;

  function composer(layer: 1 | 2 | 3 | 4, ref: string, label: string): HTMLElement {
    const k = draftKey(layer, ref);
    const d = drafts.get(k) ?? { text: "", type: "fix" as CommentType };
    drafts.set(k, d);
    const ta = h("textarea", "yr-ta");
    ta.value = d.text;
    ta.rows = 2;
    ta.placeholder = label;
    ta.setAttribute("aria-label", label);
    ta.oninput = () => {
      d.text = ta.value;
    };
    const sel = h("select", "yr-sel");
    for (const [v, t] of [["fix", "Fix: it is wrong"], ["change", "Change: I want it different"]] as const) {
      const o = h("option", undefined, t);
      o.value = v;
      sel.append(o);
    }
    sel.value = d.type;
    sel.onchange = () => {
      d.type = sel.value as CommentType;
    };
    const send = btn("Add comment", "yr-b primary", () => {
      if (d.text.trim() === "") {
        ta.focus();
        return;
      }
      opts.onIntent({ kind: "comment", layer, ref, type: d.type, text: d.text.trim() });
      drafts.delete(k);
      open.delete(k);
      redraw();
    });
    const cancel = btn("Cancel", "yr-b", () => {
      open.delete(k);
      redraw();
    });
    return h("div", "yr-compose", ta, h("div", "yr-row", sel, send, cancel));
  }

  function commentsAt(layer: 1 | 2 | 3 | 4, ref: string): HTMLElement[] {
    const mine = (view.review?.comments ?? []).filter((c) => c.anchor.layer === layer && c.anchor.ref === ref);
    const out: HTMLElement[] = mine.map((c: ReviewComment) => h("div", "yr-comment", h("b", undefined, c.type === "fix" ? "Fix" : "Change"), ` ${c.text}`));
    const k = draftKey(layer, ref);
    if (open.has(k)) {
      out.push(composer(layer, ref, "What should be different?"));
    }
    return out;
  }

  function commentBtn(layer: 1 | 2 | 3 | 4, ref: string): HTMLButtonElement {
    const k = draftKey(layer, ref);
    return btn("Comment", "yr-b ghost", () => {
      open.add(k);
      redraw();
      root.querySelector<HTMLTextAreaElement>(`[data-compose="${k}"] textarea, .yr-compose textarea`)?.focus();
    });
  }

  // ---------- layer 1
  function picture(src: string, label: string, side: string): HTMLElement {
    const fig = h("figure", "yr-fig");
    fig.dataset.side = side;
    const img = h("img", "yr-img");
    img.src = opts.artifactUrl(src);
    img.alt = label;
    img.loading = "lazy";
    fig.append(h("figcaption", undefined, h("b", undefined, side === "before" ? "Before" : side === "after" ? "After" : "Case"), ` ${label}`), img);
    return fig;
  }

  function gallery(point: Point, items: EvidenceItem[]): HTMLElement | undefined {
    const arts = items.flatMap((i) => i.artifacts);
    if (arts.length === 0) {
      return undefined;
    }
    const cases = [...new Set(arts.map((a) => a.case ?? "main"))];
    const active = caseOf.get(point.id) ?? cases[0] ?? "main";
    const wrap = h("div", "yr-gallery");
    if (cases.length > 1) {
      const tabs = h("div", "yr-cases");
      tabs.setAttribute("role", "tablist");
      for (const c of cases) {
        const t = btn(c === "main" ? "Default" : c, "yr-case", () => {
          caseOf.set(point.id, c);
          redraw();
        });
        t.setAttribute("role", "tab");
        t.setAttribute("aria-selected", String(c === active));
        tabs.append(t);
      }
      wrap.append(tabs);
    }
    const pair = h("div", "yr-pair");
    for (const a of arts.filter((x) => (x.case ?? "main") === active)) {
      if (a.mime.startsWith("text/")) {
        pair.append(h("div", "yr-text", h("b", undefined, a.role === "before" ? "Before" : "Output"), ` ${a.text ?? a.label ?? ""}`));
      } else if (a.mime.startsWith("video/")) {
        const v = h("video", "yr-img");
        v.src = opts.artifactUrl(a.path);
        v.controls = true;
        pair.append(h("figure", "yr-fig", h("figcaption", undefined, a.label ?? "Recording"), v));
      } else {
        pair.append(picture(a.path, a.label ?? `${point.id} ${a.role}`, a.role));
      }
    }
    wrap.append(pair);
    return wrap;
  }

  function decide(point: Point, state: PointState): HTMLElement | undefined {
    if (state === "proven" || state === "waived" || state === "looked") {
      return undefined;
    }
    const k = `decide:${point.id}`;
    const isLook = state === "look";
    if (!open.has(k)) {
      return btn(isLook ? "I looked, it is right…" : "Waive this promise…", "yr-b", () => {
        open.add(k);
        redraw();
      });
    }
    const d = drafts.get(k) ?? { text: "", type: "fix" as CommentType };
    drafts.set(k, d);
    const ta = h("textarea", "yr-ta");
    ta.value = d.text;
    ta.rows = 2;
    ta.placeholder = isLook ? "What you looked at" : "Why this can ship without proof (kept with your name)";
    ta.setAttribute("aria-label", ta.placeholder);
    ta.oninput = () => {
      d.text = ta.value;
    };
    const go = btn(isLook ? "Confirm" : "Waive", "yr-b primary", () => {
      if (d.text.trim() === "") {
        ta.focus();
        return;
      }
      opts.onIntent({ kind: isLook ? "look" : "waive", point: point.id, text: d.text.trim() });
      drafts.delete(k);
      open.delete(k);
      redraw();
    });
    const cancel = btn("Cancel", "yr-b", () => {
      open.delete(k);
      redraw();
    });
    return h("div", "yr-compose", ta, h("div", "yr-row", go, cancel));
  }

  function pointEl(p: Point): HTMLElement {
    const state = pointState(view, p);
    const items = view.evidence.items.filter((i) => i.acceptance === p.id);
    const art = h("article", "yr-point");
    art.id = `yr-${p.id}`;
    art.dataset.state = state;
    const chip = h("span", "yr-chip", `${STATE_ICON[state]} ${STATE_TEXT[state]}`);
    chip.dataset.state = state;
    art.append(h("header", "yr-phead", h("b", "yr-id", p.id), h("span", "yr-ptext", p.text), chip));
    const served = view.tasks.filter((t) => t.serves.includes(p.id)).map((t) => t.key);
    const why = items.map((i) => i.summary);
    if (state === "unproven") {
      why.unshift("Nothing proves this promise yet.");
    } else if (state === "stale") {
      why.unshift("The proof was made before the latest change. It says nothing about the code you would merge.");
    }
    art.append(
      h("p", "yr-why", ...why.map((w) => h("span", undefined, `${w} `))),
      h("p", "yr-served", served.length ? `Built by ${served.join(", ")}` : "No task serves this point"),
    );
    const receipts = items.filter((i) => i.receipt?.tests).map((i) => `${i.receipt?.tests?.passed ?? 0} passed, ${i.receipt?.tests?.failed ?? 0} failed`);
    if (receipts.length) {
      art.append(h("p", "yr-receipt", receipts.join(" · ")));
    }
    const cmd = items.find((i) => i.command)?.command;
    if (cmd) {
      art.append(h("code", "yr-cmd", cmd.join(" ")));
    }
    const g = gallery(p, items);
    if (g) {
      art.append(g);
    }
    const w = view.review?.waivers.find((x) => x.point === p.id);
    if (w) {
      art.append(h("p", "yr-waiver", h("b", undefined, w.kind === "looked" ? "You looked: " : "You waived: "), w.text));
    }
    art.append(h("div", "yr-actions", commentBtn(1, p.id), decide(p, state)), ...commentsAt(1, p.id));
    return art;
  }

  // ---------- layers 2 and 3
  function findingEl(f: Finding, idx: number): HTMLElement {
    const ref = `f${idx}`;
    const layer = f.layer;
    const lead = f.kind ? KIND_TEXT[f.kind] : f.level ? f.level.toUpperCase() : "";
    const el = h(
      "li",
      "yr-finding",
      h("div", "yr-frow", h("span", "yr-tag", lead), h("span", undefined, f.text), h("span", "yr-src", f.source === "reviewer" ? "reviewer" : "signal")),
      f.why && h("div", "yr-fwhy", f.why),
      f.file && h("code", "yr-where", `${f.file}${f.line ? `:${f.line}` : ""}`),
      h("div", "yr-actions", commentBtn(layer, ref)),
      ...commentsAt(layer, ref),
    );
    if (f.level) {
      el.dataset.level = f.level;
    }
    return el;
  }

  function findings(layer: 2 | 3): HTMLElement {
    const list = view.findings.map((f, i) => ({ f, i })).filter((x) => x.f.layer === layer);
    if (layer === 3) {
      list.sort((a, b) => LEVEL_ORDER[a.f.level ?? "low"] - LEVEL_ORDER[b.f.level ?? "low"]);
    }
    if (list.length === 0) {
      return h("p", "yr-empty", layer === 2 ? "No change to behaviour, data or interfaces was detected." : "No risks were flagged.");
    }
    return h("ul", "yr-flist", ...list.map(({ f, i }) => findingEl(f, i)));
  }

  // ---------- layer 4
  function codeLine(m: Merge, path: string, hid: number, i: number, l: { t: string; text: string; n: number }): HTMLElement {
    const ref = `${m.task}|${path}|${hid}:${i}`;
    const row = h("div", "yr-line");
    row.dataset.t = l.t;
    const sign = l.t === "add" ? "+" : l.t === "del" ? "−" : " ";
    const b = btn("+", "yr-lb", () => {
      open.add(draftKey(4, ref));
      redraw();
    });
    b.setAttribute("aria-label", `Comment on ${path} line ${l.n}`);
    row.append(h("span", "yr-n", String(l.n)), h("span", "yr-sign", sign), h("code", "yr-code", l.text), b);
    const cs = commentsAt(4, ref);
    return cs.length ? h("div", "yr-lwrap", row, ...cs) : row;
  }

  function fileEl(m: Merge, f: Merge["files"][number]): HTMLElement {
    const det = h("details", "yr-file");
    det.open = true;
    det.append(h("summary", undefined, h("code", undefined, f.path), h("span", "yr-pm", `+${f.adds} −${f.dels}`)));
    if (!f.hunks) {
      det.append(h("p", "yr-empty", "The diff for this file was not provided."));
      return det;
    }
    for (const [hid, hk] of f.hunks.entries()) {
      det.append(h("div", "yr-hh", hk.header), ...hk.lines.map((l, i) => codeLine(m, f.path, hid, i, l)));
    }
    return det;
  }

  function groupEl(m: Merge): HTMLElement {
    const task = view.tasks.find((t) => t.key === m.task);
    const lines = m.files.reduce((n, f) => n + f.adds + f.dels, 0);
    const big = lines > COLLAPSE_AT && !expanded.has(m.task);
    const g = h("section", "yr-group");
    g.dataset.changed = String(Boolean(m.changed));
    const head = h(
      "header",
      "yr-ghead",
      h("b", undefined, task?.title ?? (m.task === "integration" ? "Merge fixes" : m.task)),
      h("span", "yr-gmeta", `${m.task} · ${plural(m.files.length, "file")} · +${m.files.reduce((n, f) => n + f.adds, 0)} −${m.files.reduce((n, f) => n + f.dels, 0)} · ${m.merge_sha.slice(0, 7)}`),
      m.changed && h("span", "yr-new", "changed since your last look"),
    );
    g.append(head);
    if (big) {
      g.append(btn(`Show the code (${plural(lines, "changed line")})`, "yr-b", () => {
        expanded.add(m.task);
        redraw();
      }));
    } else {
      g.append(...m.files.map((f) => fileEl(m, f)));
    }
    return g;
  }

  // ---------- frame
  function bar(): HTMLElement {
    const s = standing(view);
    const why = blockers(view);
    const el = h("div", "yr-bar");
    el.dataset.ok = String(why.length === 0);
    const chips = [
      h("span", "yr-sum", `${s.proven} of ${s.total} proven`),
      s.stale > 0 && h("span", "yr-pill bad", `${s.stale} out of date`),
      s.unproven > 0 && h("span", "yr-pill bad", `${s.unproven} not proven`),
      s.failed > 0 && h("span", "yr-pill bad", `${s.failed} failed`),
      s.look > 0 && h("span", "yr-pill warn", `${s.look} need your look`),
      s.waived > 0 && h("span", "yr-pill mut", `${s.waived} waived`),
    ];
    const accept = btn("Accept", "yr-b primary", () => opts.onIntent({ kind: "accept" }), why.length > 0);
    accept.title = why.length ? why.join("; ") : "Accept the feature; you merge it on GitHub";
    const comments = view.review?.comments.length ?? 0;
    const send = btn(`Send back${comments ? ` (${comments})` : ""}`, "yr-b", () => opts.onIntent({ kind: "send_back" }), comments === 0);
    el.append(h("div", "yr-chips", ...chips), h("div", "yr-row", send, accept));
    if (why.length) {
      el.append(h("div", "yr-why-no", `Cannot accept: ${why.join("; ")}.`));
    }
    return el;
  }

  function alertBanner(): HTMLElement | undefined {
    const bad = view.spec.points.filter((p) => ["failed", "stale", "unproven"].includes(pointState(view, p)));
    if (bad.length === 0) {
      return undefined;
    }
    const a = h("div", "yr-alert", h("b", undefined, `${plural(bad.length, "promise")} cannot be trusted yet: `));
    a.setAttribute("role", "alert");
    for (const p of bad) {
      const l = h("a", undefined, `${p.id} ${STATE_TEXT[pointState(view, p)].toLowerCase()}`);
      l.href = `#yr-${p.id}`;
      a.append(l, " ");
    }
    return a;
  }

  function section(n: number, title: string, hint: string, body: HTMLElement | HTMLElement[]): HTMLElement {
    const sec = h("section", "yr-layer", h("h2", undefined, h("span", "yr-ln", String(n)), title, h("small", undefined, hint)));
    sec.append(...(Array.isArray(body) ? body : [body]));
    return sec;
  }

  function render(): void {
    const ids = view.merges.map((m) => m.task);
    const gaps = standing(view).gaps;
    const code: HTMLElement[] = [
      ...(gaps.length ? [h("div", "yr-alert", h("b", undefined, "Part of the diff is missing. "), `Check: ${gaps.join(", ")}.`)] : []),
      ...view.merges.map(groupEl),
    ];
    if (ids.length === 0) {
      code.push(h("p", "yr-empty", "Nothing was merged."));
    }
    const reviewer = view.findings.filter((f) => f.source === "reviewer").length;
    const top = h(
      "header",
      "yr-top",
      h("h1", undefined, view.title),
      h("p", "yr-meta", `${view.id} · tip ${view.tip.slice(0, 7)} on ${view.base.slice(0, 7)} · spec revision ${view.spec.revision}${reviewer ? ` · ${plural(reviewer, "reviewer note")}` : ""}`),
    );
    root.replaceChildren(
      top,
      bar(),
      ...[alertBanner()].filter((x): x is HTMLElement => x !== undefined),
      section(1, "What you asked for", "each promise and its proof", view.spec.points.map(pointEl)),
      section(2, "What changed", "behaviour, data and interfaces", findings(2)),
      section(3, "What could go wrong", "risks and the reviewer's doubts", findings(3)),
      section(4, "The code", "grouped by the task that made it", code),
    );
  }

  render();
  return {
    update(v) {
      view = v;
      render();
    },
  };
}
