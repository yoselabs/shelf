import {
  blockers,
  type CommentType,
  type EvidenceArtifact,
  type EvidenceItem,
  type FeatureView,
  type Finding,
  isSettled,
  type Merge,
  type Point,
  type PointState,
  pointState,
  type ReviewComment,
  type Standing,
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

function copyText(button: HTMLButtonElement, text: string): void {
  const say = (t: string) => {
    button.textContent = t;
  };
  if (!navigator.clipboard) {
    say("Select the commands and copy them by hand");
    return;
  }
  navigator.clipboard.writeText(text).then(
    () => say("Copied"),
    () => say("Copy failed: select the commands by hand"),
  );
}

const SIDE_LABEL: Record<string, string> = { before: "Before", after: "After" };
const SIGN: Record<string, string> = { add: "+", del: "−", ctx: " " };

function leadOf(f: Finding): string {
  if (f.kind) {
    return KIND_TEXT[f.kind];
  }
  return f.level ? f.level.toUpperCase() : "";
}

function pointWhy(state: PointState, items: EvidenceItem[]): HTMLElement {
  const why = items.map((i) => i.summary);
  if (state === "unproven") {
    why.unshift("Nothing proves this promise yet.");
  } else if (state === "stale") {
    why.unshift("The proof was made before the latest change. It says nothing about the code you would merge.");
  }
  return h("p", "rv-why", ...why.map((w) => h("span", undefined, `${w} `)));
}

function pointDetails(items: EvidenceItem[], served: string[]): HTMLElement {
  const out: HTMLElement[] = [h("p", "rv-served", served.length > 0 ? `Built by: ${served.join(", ")}` : "No subtask serves this point")];
  const receipts = items
    .filter((i) => i.receipt?.tests)
    .map((i) => `${i.receipt?.tests?.passed ?? 0} passed, ${i.receipt?.tests?.failed ?? 0} failed`);
  if (receipts.length > 0) {
    out.push(h("p", "rv-receipt", `Tests: ${receipts.join(" · ")}`));
  }
  const cmd = items.find((i) => i.command)?.command;
  if (cmd) {
    out.push(h("code", "rv-cmd", cmd.join(" ")));
  }
  return h("details", "rv-more", h("summary", undefined, "How it was checked"), ...out);
}

function artifactNode(
  a: EvidenceArtifact,
  pointId: string,
  url: (p: string) => string,
  zoom: (src: string, alt: string) => void,
): HTMLElement {
  if (a.mime.startsWith("text/")) {
    return h("div", "rv-text", h("b", undefined, a.role === "before" ? "Before" : "Output"), ` ${a.text ?? a.label ?? ""}`);
  }
  if (a.mime.startsWith("video/")) {
    const v = h("video", "rv-img");
    v.src = url(a.path);
    v.controls = true;
    return h("figure", "rv-fig", h("figcaption", undefined, a.label ?? "Recording"), v);
  }
  const label = a.label ?? `${pointId} ${a.role}`;
  const fig = h("figure", "rv-fig");
  fig.dataset.side = a.role;
  const img = h("img", "rv-img");
  img.src = url(a.path);
  img.alt = label;
  img.loading = "lazy";
  img.tabIndex = 0;
  img.title = "Open full screen";
  img.onclick = () => zoom(img.src, label);
  img.onkeydown = (e) => {
    if (e.key === "Enter") {
      zoom(img.src, label);
    }
  };
  fig.append(h("figcaption", undefined, h("b", undefined, SIDE_LABEL[a.role] ?? "Case"), ` ${label}`), img);
  return fig;
}

function textBox(d: { text: string }, placeholder: string): HTMLTextAreaElement {
  const ta = h("textarea", "rv-ta");
  ta.value = d.text;
  ta.rows = 2;
  ta.placeholder = placeholder;
  ta.setAttribute("aria-label", placeholder);
  ta.oninput = () => {
    d.text = ta.value;
  };
  return ta;
}

function chipsOf(s: Standing): Kid[] {
  return [h("span", "rv-sum", `${s.proven} of ${s.total} proven`), s.waived > 0 && h("span", "rv-pill mut", `${s.waived} waived`)];
}

type DecideMode = "look" | "waive";
const DECIDE: Record<DecideMode, { open: string; ask: string; confirm: string }> = {
  look: { open: "I looked, it is right…", ask: "What you looked at", confirm: "Confirm" },
  waive: { open: "Waive this promise…", ask: "Why this can ship without proof (kept with your name)", confirm: "Waive" },
};

const plural = (n: number, w: string): string => `${n} ${w}${n === 1 ? "" : "s"}`;

export function review(root: HTMLElement, opts: ReviewOptions): Review {
  let view = opts.view;
  const drafts = new Map<string, { text: string; type: CommentType }>();
  const open = new Set<string>();
  const caseOf = new Map<string, string>();
  const expanded = new Set<string>();
  root.classList.add("rv");
  let zoomed: { src: string; alt: string } | undefined;
  const openZoom = (src: string, alt: string): void => {
    zoomed = { src, alt };
    render();
  };
  const closeZoom = (): void => {
    zoomed = undefined;
    render();
  };
  document.addEventListener("keydown", (e) => {
    if (e.key === "Escape" && zoomed) {
      closeZoom();
    }
  });

  const redraw = (): void => render();
  const draftKey = (layer: number, ref: string): string => `${layer}:${ref}`;

  function composer(layer: 1 | 2 | 3 | 4, ref: string, label: string): HTMLElement {
    const k = draftKey(layer, ref);
    const d = drafts.get(k) ?? { text: "", type: "fix" as CommentType };
    drafts.set(k, d);
    const ta = textBox(d, label);
    const sel = h("select", "rv-sel");
    for (const [v, t] of [
      ["fix", "Fix: it is wrong"],
      ["change", "Change: I want it different"],
    ] as const) {
      const o = h("option", undefined, t);
      o.value = v;
      sel.append(o);
    }
    sel.value = d.type;
    sel.onchange = () => {
      d.type = sel.value as CommentType;
    };
    const send = btn("Add comment", "rv-b primary", () => {
      if (d.text.trim() === "") {
        ta.focus();
        return;
      }
      opts.onIntent({ kind: "comment", layer, ref, type: d.type, text: d.text.trim() });
      drafts.delete(k);
      open.delete(k);
      redraw();
    });
    const cancel = btn("Cancel", "rv-b", () => {
      open.delete(k);
      redraw();
    });
    return h("div", "rv-compose", ta, h("div", "rv-row", sel, send, cancel));
  }

  function commentsAt(layer: 1 | 2 | 3 | 4, ref: string): HTMLElement[] {
    const mine = (view.review?.comments ?? []).filter((c) => c.anchor.layer === layer && c.anchor.ref === ref);
    const out: HTMLElement[] = mine.map((c: ReviewComment) =>
      h("div", "rv-comment", h("b", undefined, c.type === "fix" ? "Fix" : "Change"), ` ${c.text}`),
    );
    const k = draftKey(layer, ref);
    if (open.has(k)) {
      out.push(composer(layer, ref, "What should be different?"));
    }
    return out;
  }

  function commentBtn(layer: 1 | 2 | 3 | 4, ref: string): HTMLButtonElement {
    const k = draftKey(layer, ref);
    return btn("Comment", "rv-b ghost", () => {
      open.add(k);
      redraw();
      root.querySelector<HTMLTextAreaElement>(`[data-compose="${k}"] textarea, .rv-compose textarea`)?.focus();
    });
  }

  function caseTabs(pointId: string, cases: string[], active: string): HTMLElement {
    const tabs = h("div", "rv-cases");
    tabs.setAttribute("role", "tablist");
    for (const c of cases) {
      const t = btn(c === "main" ? "Default" : c, "rv-case", () => {
        caseOf.set(pointId, c);
        redraw();
      });
      t.setAttribute("role", "tab");
      t.setAttribute("aria-selected", String(c === active));
      tabs.append(t);
    }
    return tabs;
  }

  function gallery(point: Point, items: EvidenceItem[]): HTMLElement | undefined {
    const arts = items.flatMap((i) => i.artifacts);
    if (arts.length === 0) {
      return undefined;
    }
    const cases = [...new Set(arts.map((a) => a.case ?? "main"))];
    const active = caseOf.get(point.id) ?? cases[0] ?? "main";
    const wrap = h("div", "rv-gallery");
    if (cases.length > 1) {
      wrap.append(caseTabs(point.id, cases, active));
    }
    const pair = h(
      "div",
      "rv-pair",
      ...arts.filter((x) => (x.case ?? "main") === active).map((x) => artifactNode(x, point.id, opts.artifactUrl, openZoom)),
    );
    wrap.append(pair);
    return wrap;
  }

  function decide(point: Point, state: PointState): HTMLElement | undefined {
    if (state === "proven" || state === "waived" || state === "looked") {
      return undefined;
    }
    const k = `decide:${point.id}`;
    const mode: DecideMode = state === "look" && point.proof_kind === "look" ? "look" : "waive";
    if (!open.has(k)) {
      return btn(DECIDE[mode].open, "rv-b", () => {
        open.add(k);
        redraw();
      });
    }
    return decideForm(point, k, mode);
  }

  function decideForm(point: Point, k: string, mode: DecideMode): HTMLElement {
    const d = drafts.get(k) ?? { text: "", type: "fix" as CommentType };
    drafts.set(k, d);
    const ta = textBox(d, DECIDE[mode].ask);
    const go = btn(DECIDE[mode].confirm, "rv-b primary", () => {
      if (d.text.trim() === "") {
        ta.focus();
        return;
      }
      opts.onIntent({ kind: mode, point: point.id, text: d.text.trim() });
      drafts.delete(k);
      open.delete(k);
      redraw();
    });
    const cancel = btn("Cancel", "rv-b", () => {
      open.delete(k);
      redraw();
    });
    return h("div", "rv-compose", ta, h("div", "rv-row", go, cancel));
  }

  function pointEl(p: Point): HTMLElement {
    const state = pointState(view, p);
    const items = view.evidence.items.filter((i) => i.acceptance === p.id);
    const art = h("article", "rv-point");
    art.id = `rv-${p.id}`;
    art.dataset.state = state;
    const chip = h("span", "rv-chip", `${STATE_ICON[state]} ${STATE_TEXT[state]}`);
    chip.dataset.state = state;
    art.append(h("header", "rv-phead", h("b", "rv-id", p.id), h("span", "rv-ptext", p.text), chip));
    const g = gallery(p, items);
    const settled = isSettled(state);
    if (g) {
      art.append(g);
    }
    if (!(settled && g)) {
      art.append(pointWhy(state, items));
    }
    art.append(
      pointDetails(
        items,
        view.tasks.filter((t) => t.serves.includes(p.id)).map((t) => t.title),
      ),
    );
    const w = view.review?.waivers.find((x) => x.point === p.id);
    if (w) {
      art.append(h("p", "rv-waiver", h("b", undefined, w.kind === "looked" ? "You looked: " : "You waived: "), w.text));
    }
    art.append(h("div", "rv-actions", commentBtn(1, p.id), decide(p, state)), ...commentsAt(1, p.id));
    return art;
  }

  function findingEl(f: Finding, idx: number): HTMLElement {
    const ref = `f${idx}`;
    const layer = f.layer;
    const el = h(
      "li",
      "rv-finding",
      h(
        "div",
        "rv-frow",
        h("span", "rv-tag", leadOf(f)),
        h("span", undefined, f.text),
        h("span", "rv-src", f.source === "reviewer" ? "AI reviewer" : "automatic check"),
      ),
      f.why && h("div", "rv-fwhy", f.why),
      f.file && h("code", "rv-where", `${f.file}${f.line ? `:${f.line}` : ""}`),
      h("div", "rv-actions", commentBtn(layer, ref)),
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
      return h("p", "rv-empty", layer === 2 ? "No change to behaviour, data or interfaces was detected." : "No risks were flagged.");
    }
    return h("ul", "rv-flist", ...list.map(({ f, i }) => findingEl(f, i)));
  }

  function codeLine(m: Merge, path: string, hid: number, i: number, l: { t: string; text: string; n: number }): HTMLElement {
    const ref = `${m.task}|${path}|${hid}:${i}`;
    const row = h("div", "rv-line");
    row.dataset.t = l.t;
    const sign = SIGN[l.t] ?? " ";
    const b = btn("+", "rv-lb", () => {
      open.add(draftKey(4, ref));
      redraw();
    });
    b.setAttribute("aria-label", `Comment on ${path} line ${l.n}`);
    row.append(h("span", "rv-n", String(l.n)), h("span", "rv-sign", sign), h("code", "rv-code", l.text), b);
    const cs = commentsAt(4, ref);
    return cs.length > 0 ? h("div", "rv-lwrap", row, ...cs) : row;
  }

  function fileEl(m: Merge, f: Merge["files"][number]): HTMLElement {
    const det = h("details", "rv-file");
    det.open = true;
    det.append(h("summary", undefined, h("code", undefined, f.path), h("span", "rv-pm", `+${f.adds} −${f.dels}`)));
    if (!f.hunks) {
      det.append(h("p", "rv-empty", "The diff for this file was not provided."));
      return det;
    }
    for (const [hid, hk] of f.hunks.entries()) {
      det.append(h("div", "rv-hh", hk.header), ...hk.lines.map((l, i) => codeLine(m, f.path, hid, i, l)));
    }
    return det;
  }

  function groupEl(m: Merge): HTMLElement {
    const task = view.tasks.find((t) => t.key === m.task);
    const lines = m.files.reduce((n, f) => n + f.adds + f.dels, 0);
    const big = lines > COLLAPSE_AT && !expanded.has(m.task);
    const g = h("section", "rv-group");
    g.dataset.changed = String(Boolean(m.changed));
    const head = h(
      "header",
      "rv-ghead",
      h("b", undefined, task?.title ?? (m.task === "integration" ? "Merge fixes" : m.task)),
      h(
        "span",
        "rv-gmeta",
        `${plural(m.files.length, "file")} · +${m.files.reduce((n, f) => n + f.adds, 0)} −${m.files.reduce((n, f) => n + f.dels, 0)} · ${m.merge_sha.slice(0, 7)}`,
      ),
      m.changed && h("span", "rv-new", "changed since your last look"),
    );
    g.append(head);
    if (big) {
      g.append(
        btn(`Show the code (${plural(lines, "changed line")})`, "rv-b", () => {
          expanded.add(m.task);
          redraw();
        }),
      );
    } else {
      g.append(...m.files.map((f) => fileEl(m, f)));
    }
    return g;
  }

  function whyNot(): HTMLElement {
    const line = h("div", "rv-why-no", "Cannot accept: ");
    line.setAttribute("role", "alert");
    const bad = view.spec.points.filter((p) => ["failed", "stale", "unproven", "look"].includes(pointState(view, p)));
    for (const p of bad) {
      const l = h("a", undefined, `${p.id} ${STATE_TEXT[pointState(view, p)].toLowerCase()}`);
      l.href = `#rv-${p.id}`;
      line.append(l, " ");
    }
    const other = blockers(view).filter((x) => !x.includes("not proven"));
    line.append(other.join("; "));
    return line;
  }

  function bar(): HTMLElement {
    const s = standing(view);
    const why = blockers(view);
    const el = h("div", "rv-bar");
    el.dataset.ok = String(why.length === 0 || view.approved === true);
    const chips = chipsOf(s);
    const done = view.approved === true;
    const accept = btn(done ? "Accepted" : "Accept", "rv-b primary", () => opts.onIntent({ kind: "accept" }), done || why.length > 0);
    accept.title = why.length > 0 ? why.join("; ") : "Accept the feature; you merge it on GitHub";
    const comments = view.review?.comments.length ?? 0;
    const send = btn(`Send back${comments ? ` (${comments})` : ""}`, "rv-b", () => opts.onIntent({ kind: "send_back" }), comments === 0);
    el.append(h("div", "rv-chips", ...chips), h("div", "rv-row", send, accept));
    el.append(...afterBar(why));
    return el;
  }

  function afterBar(why: string[]): HTMLElement[] {
    if (view.approved === true) {
      return [mergeHelp()];
    }
    return why.length > 0 ? [whyNot()] : [];
  }

  function mergeHelp(): HTMLElement {
    const box = h("div", "rv-merge");
    box.setAttribute("role", "status");
    box.append(h("p", undefined, "Accepted. Nothing has been merged yet: the factory never merges into main, so merging is up to you."));
    const lines = (view.merge_help ?? []).slice(1);
    if (lines.length === 0) {
      return box;
    }
    const copy = btn("Copy commands", "rv-b", () =>
      copyText(
        copy,
        lines
          .map((l) => l.trim())
          .filter((l) => /^(git|gh) /.test(l))
          .join("\n"),
      ),
    );
    box.append(h("pre", "rv-cmds", lines.join("\n")), copy);
    return box;
  }

  function section(n: number, title: string, hint: string, body: HTMLElement | HTMLElement[]): HTMLElement {
    const sec = h("section", "rv-layer", h("h2", undefined, h("span", "rv-ln", String(n)), title, h("small", undefined, hint)));
    sec.append(...(Array.isArray(body) ? body : [body]));
    return sec;
  }

  function zoomEl(): HTMLElement[] {
    if (!zoomed) {
      return [];
    }
    const img = h("img", "rv-zoom-img");
    img.src = zoomed.src;
    img.alt = zoomed.alt;
    const close = btn("Close", "rv-b primary rv-zoom-x", closeZoom);
    const box = h("div", "rv-zoom", close, img, h("p", undefined, zoomed.alt));
    box.setAttribute("role", "dialog");
    box.setAttribute("aria-modal", "true");
    box.setAttribute("aria-label", zoomed.alt);
    box.onclick = (e) => {
      if (e.target !== img) {
        closeZoom();
      }
    };
    return [box];
  }

  function render(): void {
    const ids = view.merges.map((m) => m.task);
    const gaps = standing(view).gaps;
    const code: HTMLElement[] = [
      ...(gaps.length > 0 ? [h("div", "rv-alert", h("b", undefined, "Part of the diff is missing. "), `Check: ${gaps.join(", ")}.`)] : []),
      ...view.merges.map(groupEl),
    ];
    if (ids.length === 0) {
      code.push(h("p", "rv-empty", "Nothing was merged."));
    }
    const reviewer = view.findings.filter((f) => f.source === "reviewer").length;
    const top = h(
      "header",
      "rv-top",
      h("h1", undefined, view.title),
      h(
        "p",
        "rv-meta",
        `${view.id} · checked at change ${view.tip.slice(0, 7)} · spec version ${view.spec.revision}${reviewer ? ` · ${plural(reviewer, "AI reviewer note")}` : ""}`,
      ),
    );
    root.replaceChildren(
      top,
      bar(),
      section(1, "What you asked for", "each promise and its proof", view.spec.points.map(pointEl)),
      section(2, "What changed", "behaviour, data and interfaces", findings(2)),
      section(3, "What could go wrong", "risks and the reviewer's doubts", findings(3)),
      section(4, "The code", "grouped by the subtask that made it", code),
      ...zoomEl(),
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
