// What the review page reads: the local server's feature view (factory contracts, section 7), plus what the page works out from it.
// The page never trusts a status it can recompute: whether a promise is proven comes from the evidence and the tip
// (`pointState`), and whether the code layer is whole comes from the diff counts (`diffGaps`).

export type EvidenceStatus = "proven" | "failed" | "stale" | "unproven" | "waived" | "needs_look" | "missing";
export type ProofKind = "test" | "command" | "screenshot" | "recording" | "look";

export interface EvidenceArtifact {
  /** Relative to the evidence root of this feature and tip. */
  path: string;
  mime: string;
  role: "before" | "after" | "case";
  case?: string | undefined;
  viewport?: string | undefined;
  /** What the picture shows. Required for a picture, because it is the alt text. */
  label?: string | undefined;
  /** For text/plain: the text itself ("did not exist"), so the page does not fetch it. */
  text?: string | undefined;
}

export interface EvidenceItem {
  id: string;
  acceptance: string;
  kind: ProofKind;
  status: EvidenceStatus;
  command?: string[] | undefined;
  exit?: number | undefined;
  commit: string;
  tree?: string | undefined;
  artifacts: EvidenceArtifact[];
  summary: string;
  receipt?: { tests?: { passed: number; failed: number } } | undefined;
}

export interface Point {
  id: string;
  text: string;
  proof_kind: ProofKind;
  status: EvidenceStatus;
  evidence: string[];
}

export interface FeatureTask {
  key: string;
  title: string;
  state: "waiting" | "ready" | "running" | "parked" | "merged" | "deferred";
  serves: string[];
  cost?: number | null | undefined;
}

export interface DiffLine {
  t: "ctx" | "add" | "del";
  text: string;
  /** Line number in the new file (ctx, add) or the old file (del). */
  n: number;
}
export interface Hunk {
  header: string;
  lines: DiffLine[];
}
export interface MergedFile {
  path: string;
  adds: number;
  dels: number;
  hunks?: Hunk[] | undefined;
}
/** One merged task's change. `task` is a task key, or "integration" for hunks written while merging. */
export interface Merge {
  task: string;
  merge_sha: string;
  commits: number;
  files: MergedFile[];
  /** True if it changed since the owner last looked. */
  changed?: boolean | undefined;
}

export type Level = "high" | "medium" | "low";
/** A finding of layer 2 (what changed in behaviour, data or interfaces) or layer 3 (a risk or a doubt). */
export interface Finding {
  source: "reviewer" | "signal";
  layer: 2 | 3;
  text: string;
  file?: string | undefined;
  line?: number | undefined;
  /** Layer 2: which kind of change. Layer 3: how risky. */
  kind?: "behavior" | "data" | "interface" | undefined;
  level?: Level | undefined;
  /** The one-line reason, shown under `text`. */
  why?: string | undefined;
}

export type CommentType = "fix" | "change";
/** `ref` is a point id, a finding index ("f2"), or a line of code ("<task>|<path>|<hunk>:<line>"). */
export interface Anchor {
  layer: 1 | 2 | 3 | 4;
  ref: string;
}
export interface ReviewComment {
  id: string;
  anchor: Anchor;
  type: CommentType;
  text: string;
  at: number;
}
export interface Waiver {
  point: string;
  text: string;
  at: number;
  /** "looked" for a promise only he can judge (a look proof): his look counts as the proof. Default "waived". */
  kind?: "waived" | "looked" | undefined;
}

export interface FeatureView {
  id: string;
  title: string;
  state: string;
  tip: string;
  base: string;
  spec: { revision: number; points: Point[] };
  tasks: FeatureTask[];
  merges: Merge[];
  evidence: { tip: string; items: EvidenceItem[] };
  findings: Finding[];
  review?: { comments: ReviewComment[]; waivers: Waiver[] } | undefined;
}

export type PointState = "proven" | "failed" | "stale" | "unproven" | "look" | "waived" | "looked";

const RANK: PointState[] = ["failed", "stale", "unproven", "look", "waived", "looked", "proven"];

function worst(states: PointState[]): PointState {
  return [...states].sort((a, b) => RANK.indexOf(a) - RANK.indexOf(b))[0] ?? "unproven";
}

function itemState(it: EvidenceItem, evidenceTip: string, tip: string): PointState {
  if (evidenceTip !== tip) {
    return "stale";
  }
  if (it.status === "needs_look") {
    return "look";
  }
  if (it.status === "missing") {
    return "unproven";
  }
  return it.status === "waived" ? "waived" : it.status;
}

/** Where a promise stands. A waiver or a look is his decision; everything else comes from the evidence and the tip. */
export function pointState(view: FeatureView, point: Point): PointState {
  const w = view.review?.waivers.find((x) => x.point === point.id);
  if (w) {
    return w.kind === "looked" ? "looked" : "waived";
  }
  const items = view.evidence.items.filter((i) => i.acceptance === point.id);
  if (items.length === 0) {
    return "unproven";
  }
  return worst(items.map((i) => itemState(i, view.evidence.tip, view.tip)));
}

export const isSettled = (s: PointState): boolean => s === "proven" || s === "waived" || s === "looked";

/** Files whose hunks do not add up to the counts the merge reports: the code layer would hide part of the diff. */
export function diffGaps(view: FeatureView): string[] {
  const gaps: string[] = [];
  for (const m of view.merges) {
    for (const f of m.files) {
      const lines = (f.hunks ?? []).flatMap((h) => h.lines);
      const adds = lines.filter((l) => l.t === "add").length;
      const dels = lines.filter((l) => l.t === "del").length;
      if (adds !== f.adds || dels !== f.dels) {
        gaps.push(`${m.task}|${f.path}`);
      }
    }
  }
  return gaps;
}

export interface Standing {
  total: number;
  proven: number;
  failed: number;
  stale: number;
  unproven: number;
  look: number;
  waived: number;
  fixes: number;
  gaps: string[];
}

export function standing(view: FeatureView): Standing {
  const s = view.spec.points.map((p) => pointState(view, p));
  const n = (...k: PointState[]) => s.filter((x) => k.includes(x)).length;
  return {
    total: s.length,
    proven: n("proven", "looked"),
    failed: n("failed"),
    stale: n("stale"),
    unproven: n("unproven"),
    look: n("look"),
    waived: n("waived"),
    fixes: view.review?.comments.filter((c) => c.type === "fix").length ?? 0,
    gaps: diffGaps(view),
  };
}

/** Why the feature cannot be accepted yet. Empty means it can. */
export function blockers(view: FeatureView): string[] {
  const s = standing(view);
  const out: string[] = [];
  const bad = s.failed + s.stale + s.unproven + s.look;
  if (bad > 0) {
    out.push(`${bad} promise${bad === 1 ? " is" : "s are"} not proven`);
  }
  if (s.fixes > 0) {
    out.push(`${s.fixes} fix comment${s.fixes === 1 ? " is" : "s are"} still open`);
  }
  if (s.gaps.length > 0) {
    out.push("the code layer does not match the diff");
  }
  return out;
}
