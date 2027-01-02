export type EvidenceStatus = "proven" | "failed" | "stale" | "unproven" | "waived" | "needs_look" | "missing";
export type ProofKind = "test" | "command" | "screenshot" | "recording" | "look";

export interface EvidenceArtifact {
  path: string;
  mime: string;
  role: "before" | "after" | "case";
  case?: string | undefined;
  viewport?: string | undefined;
  label?: string | undefined;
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
  plain?: string | undefined;
  decisions?: string[] | undefined;
}

export interface Decision {
  id: string;
  text: string;
  mode?: string | undefined;
  value?: string | undefined;
}

export interface FeatureTask {
  key: string;
  title: string;
  state: "waiting" | "ready" | "built" | "running" | "parked" | "merged" | "deferred";
  serves: string[];
  cost?: number | null | undefined;
  run?: number | undefined;
}

export interface DiffLine {
  t: "ctx" | "add" | "del";
  text: string;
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
export interface Merge {
  task: string;
  merge_sha: string;
  commits: number;
  files: MergedFile[];
  changed?: boolean | undefined;
  repairs?: number | undefined;
  fixes?: MergedFile[] | undefined;
}

export type Level = "high" | "medium" | "low";
export interface Finding {
  source: "reviewer" | "signal";
  layer: 2 | 3;
  text: string;
  file?: string | undefined;
  line?: number | undefined;
  kind?: "behavior" | "data" | "interface" | undefined;
  level?: Level | undefined;
  why?: string | undefined;
}

export interface ReviewFinding {
  id: string;
  severity: "blocker" | "major" | "minor";
  what: string;
  file: string;
  line: number;
}

export interface Lowered {
  record: string;
  text: string;
  plain: boolean;
  look?: string | undefined;
}

export type ReviewState = "off" | "none" | "running" | "done" | "unavailable";

export type CommentType = "fix" | "change";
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
  kind?: "waived" | "looked" | undefined;
}

export interface Landing {
  step: string;
  url?: string | null | undefined;
  branch?: string | null | undefined;
  tip?: string | null | undefined;
  changed?: string[] | null | undefined;
  resolved?: boolean | undefined;
  held?: string[] | null | undefined;
  check?: { done?: number | null | undefined; total?: number | null | undefined; failed?: string[] | null | undefined } | null | undefined;
  stopped?: { why: string; text?: string | null | undefined; files?: string[] | null | undefined } | null | undefined;
  off?: { why: string; text?: string | null | undefined } | null | undefined;
}

export interface Preview {
  state: string;
  tip?: string | null | undefined;
  links?: { label: string; url: string }[] | null | undefined;
  pictures?: { label: string; before?: string | null | undefined; after: string }[] | null | undefined;
  text?: string | null | undefined;
}

export interface FeatureView {
  id: string;
  title: string;
  state: string;
  tip: string;
  base: string;
  spec: { revision: number; points: Point[] };
  decisions?: Decision[] | undefined;
  tasks: FeatureTask[];
  merges: Merge[];
  evidence: { tip: string; items: EvidenceItem[] };
  findings: (Finding | ReviewFinding)[];
  reviewState?: ReviewState | undefined;
  reviewVerdict?: "approve" | "request_changes" | "" | undefined;
  reviewNote?: string | undefined;
  reviewUnread?: string[] | undefined;
  lowered?: Lowered[] | undefined;
  review?: { comments: ReviewComment[]; waivers: Waiver[] } | undefined;
  approved?: boolean | undefined;
  can?: string[] | undefined;
  questions?: { id: string; text: string; options?: string[] | undefined }[] | undefined;
  merge_help?: string[] | undefined;
  published?: Published | undefined;
  publish?: "off" | "on" | undefined;
  landing?: Landing | null | undefined;
  broken?: string | null | undefined;
  preview?: Preview | null | undefined;
}

export interface Published {
  url?: string | undefined;
  branch?: string | undefined;
  refused?: string | undefined;
  error?: string | undefined;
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
