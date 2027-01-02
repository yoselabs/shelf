import type {
  EvidenceArtifact,
  EvidenceItem,
  FeatureTask,
  FeatureView,
  Finding,
  Merge,
  Point,
  ReviewFinding,
} from "@shelf/ui-contract/review";
import {
  type CodeRef,
  changesNote,
  fileRows,
  kept,
  linesSaid,
  lookFirst,
  mergeKey,
  otherSaid,
  type PathRow,
  repairsSaid,
  taskTitle,
} from "./changes";

type Tone = "info" | "warn" | "bad";

export interface Draft {
  id: string;
  about: string;
  ref: string;
  layer: 1 | 2 | 3 | 4;
  text: string;
}

export interface Visit {
  drafts: Draft[];
  newestTip?: string | undefined;
  sentBack?: number | undefined;
  acceptSent?: boolean | undefined;
}

export type Stand =
  "changed" | "merged" | "accepted" | "sent_back" | "accept_sent" | "unfinished" | "blocked" | "proving" | "unsent" | "ready";
export type PromiseState = "failed" | "stale" | "unproven" | "look" | "proven" | "waived" | "looked";

export interface Shot {
  path: string;
  caption: string;
  kind: "image" | "video";
}

export interface CaseSaid {
  id: string;
  title: string;
  before: Shot[];
  after: Shot[];
}

export interface ProofSaid {
  cases: CaseSaid[];
  outputs: { id: string; label: string; text: string }[];
  odd: string[];
}

export interface PromiseRow {
  is: "promise";
  id: string;
  point: string;
  title: string;
  exact: string;
  decided: { id: string; text: string }[];
  line: string;
  tone?: Tone | undefined;
  blocks: boolean;
  state: PromiseState;
  thumb: Shot | null;
  proof: ProofSaid;
  builtBy: string[];
  extra: string[];
  acts: ("looked" | "waive")[];
  code: CodeRef | null;
}

export interface RiskRow {
  is: "risk";
  id: string;
  title: string;
  line: string;
  tone?: Tone | undefined;
  level: "high" | "medium" | "low";
  by: string;
  where: string | null;
  ref: string;
  code: CodeRef | null;
}

export interface GapRow {
  is: "gap";
  id: string;
  title: string;
  line: string;
  tone: Tone;
  files: string[];
}

export type EyeRow = PromiseRow | RiskRow | GapRow;

export interface ChangeRow {
  id: string;
  title: string;
  line: string;
  aside: string;
  more: string[];
  proves: string[];
  facts: { id: string; label: string; value: string }[];
  code: CodeRef | null;
}

export interface Asks {
  title: string;
  body: string;
  confirm?: string | undefined;
}

export interface ReviewSaid {
  stand: Stand;
  title: string;
  headline: [string, string];
  can: { accept: boolean; sendBack: boolean; decide: boolean; comment: boolean; withdraw: boolean };
  acceptAsks: Asks;
  acceptSaid: string;
  sendBackAsks: Asks | null;
  mergeCommands: string[];
  unshown: string[];
  published: { said: string; url: string | undefined; tone: Tone | undefined } | undefined;
  eyes: EyeRow[];
  gets: PromiseRow[];
  smallRisks: RiskRow[];
  changes: ChangeRow[];
  changesNote: string;
  otherChanges: string | null;
  look: PathRow[];
  files: PathRow[];
  silence: string | null;
  lowered: { id: string; text: string; look: string; tone: Tone | undefined }[];
  reviewer: { said: string; note: string; unread: string[]; tone: Tone | undefined } | null;
  about: { id: string; label: string; value: string }[];
  before: { id: string; text: string; at: number }[];
}

const RANK: PromiseState[] = ["failed", "stale", "unproven", "look", "waived", "proven"];
const ITEM: Record<EvidenceItem["status"], PromiseState> = {
  proven: "proven",
  failed: "failed",
  stale: "stale",
  unproven: "unproven",
  waived: "waived",
  needs_look: "look",
  missing: "unproven",
};

const count = (n: number, one: string, many: string): string => `${n} ${n === 1 ? one : many}`;
const list = (parts: string[]): string => (parts.length <= 1 ? parts.join("") : `${parts.slice(0, -1).join(", ")} and ${parts.at(-1)}`);
const upper = (s: string): string => `${s.charAt(0).toUpperCase()}${s.slice(1)}`;
const itemsOf = (view: FeatureView, p: Point): EvidenceItem[] => view.evidence.items.filter((i) => i.acceptance === p.id);

export function promiseState(view: FeatureView, p: Point): PromiseState {
  const items = itemsOf(view, p);
  if (items.length === 0) {
    return "unproven";
  }
  const states = items.map((i) => (view.evidence.tip === view.tip ? ITEM[i.status] : "stale"));
  const worst = [...states].sort((a, b) => RANK.indexOf(a) - RANK.indexOf(b))[0] ?? "unproven";
  const looked = view.review?.waivers.some((w) => w.point === p.id && w.kind === "looked") ?? false;
  return worst === "proven" && p.proof_kind === "look" && looked ? "looked" : worst;
}

const BLOCKS: PromiseState[] = ["failed", "stale", "unproven", "look"];
const BAD_SAID: Record<string, [string, string]> = {
  failed: ["1 promise failed its check", "promises failed their check"],
  stale: ["the proof of 1 promise is older than the code", "promises are older than the code"],
  unproven: ["1 promise has no proof", "promises have no proof"],
  look: ["1 promise waits for you to look", "promises wait for you to look"],
};

function badSaid(state: string, n: number): string {
  const [one, many] = BAD_SAID[state] ?? ["", ""];
  if (n === 1) {
    return one;
  }
  return state === "stale" ? `the proofs of ${n} ${many}` : `${n} ${many}`;
}

function blockedSaid(states: PromiseState[]): string {
  const parts = BLOCKS.map((s) => [s, states.filter((x) => x === s).length] as const)
    .filter(([, n]) => n > 0)
    .map(([s, n]) => badSaid(s, n));
  return `${upper(list(parts))}.`;
}

const SEVERITY = { blocker: "high", major: "medium", minor: "low" } as const;

const plain = (f: Finding | ReviewFinding): Finding =>
  "severity" in f
    ? {
        source: "reviewer",
        layer: 3,
        text: f.what,
        level: SEVERITY[f.severity],
        ...(f.file === "" ? {} : { file: f.file }),
        ...(f.line > 0 ? { line: f.line } : {}),
      }
    : f;

const findingsOf = (view: FeatureView): Finding[] => view.findings.map(plain);

const serious = (view: FeatureView): Finding[] =>
  findingsOf(view).filter((f) => f.layer === 3 && (f.level === "high" || f.level === "medium"));

function readySaid(view: FeatureView, states: PromiseState[]): string {
  const total = states.length;
  if (total === 0) {
    return "It has no written promises, so nothing here is proven.";
  }
  const own = states.filter((s) => s === "waived" || s === "looked").length;
  const base =
    own > 0 ? `${total - own} of ${total} promises are proven, and you decided ${own} yourself` : `All ${total} promises are proven`;
  const risks = serious(view).length;
  return risks > 0 ? `${base}, but ${count(risks, "risk is", "risks are")} worth reading first.` : `${base}.`;
}

const UNFINISHED: Record<string, string> = {
  checking: "The whole feature is being checked.",
  stuck: "It is stuck and waits for you.",
};

function unfinishedSaid(view: FeatureView): string {
  const open = view.tasks.filter((t) => t.state !== "merged" && t.state !== "deferred").length;
  return UNFINISHED[view.state] ?? `${count(open, "subtask is", "subtasks are")} still open.`;
}

function early(view: FeatureView, visit: Visit): Stand | null {
  if (visit.newestTip && visit.newestTip !== view.tip) {
    return "changed";
  }
  if (view.state === "merged") {
    return "merged";
  }
  if (view.approved) {
    return "accepted";
  }
  if (visit.sentBack !== undefined) {
    return "sent_back";
  }
  return visit.acceptSent ? "accept_sent" : null;
}

function standOf(view: FeatureView, visit: Visit, states: PromiseState[]): Stand {
  const first = early(view, visit);
  if (first) {
    return first;
  }
  if (["building", "checking", "stuck"].includes(view.state)) {
    return "unfinished";
  }
  if (states.some((s) => BLOCKS.includes(s))) {
    return "blocked";
  }
  if (view.state !== "ready_for_review") {
    return "proving";
  }
  return visit.drafts.length > 0 ? "unsent" : "ready";
}

function headlineOf(stand: Stand, view: FeatureView, visit: Visit, states: PromiseState[]): [string, string] {
  const drafts = count(visit.drafts.length, "comment", "comments");
  const said: Record<Stand, [string, string]> = {
    changed: ["This feature changed since you opened it.", "You are looking at the older version, so nothing can be accepted here."],
    merged: ["This feature is merged.", "There is nothing left to decide."],
    accepted: ["You accepted this feature.", "It is not in main yet: merging it is up to you."],
    sent_back: [
      `You sent this feature back with ${count(visit.sentBack ?? 0, "comment", "comments")}.`,
      "It returns here when the factory has worked on them.",
    ],
    accept_sent: ["Your acceptance is sent.", "The factory has not confirmed it yet."],
    unfinished: ["This feature is not ready to accept.", unfinishedSaid(view)],
    blocked: ["You cannot accept this feature yet.", blockedSaid(states)],
    proving: ["This feature is not ready to accept.", "The factory is still finishing the proofs."],
    unsent: [
      `You have ${drafts} that ${visit.drafts.length === 1 ? "is" : "are"} not sent.`,
      "Send the feature back, or remove them to accept.",
    ],
    ready: ["You can accept this feature.", readySaid(view, states)],
  };
  return said[stand];
}

const isPicture = (a: EvidenceArtifact): boolean => a.mime.startsWith("image/") || a.mime.startsWith("video/");
const shotOf = (a: EvidenceArtifact): Shot => ({
  path: a.path,
  caption: [a.label ?? "", a.viewport ? `at ${a.viewport.replace("x", " by ")}` : ""].filter(Boolean).join(", "),
  kind: a.mime.startsWith("video/") ? "video" : "image",
});

function proofOf(items: EvidenceItem[]): ProofSaid {
  const all = items.flatMap((i) => i.artifacts);
  const pictures = all.filter(isPicture);
  const names = [...new Set(pictures.map((a) => a.case ?? ""))];
  const cases = names.map((name) => {
    const mine = pictures.filter((a) => (a.case ?? "") === name);
    return {
      id: name || "main",
      title: name ? upper(name) : "",
      before: mine.filter((a) => a.role === "before").map(shotOf),
      after: mine.filter((a) => a.role !== "before").map(shotOf),
    };
  });
  const texts = all.filter((a) => !isPicture(a) && a.text !== undefined);
  return {
    cases,
    outputs: texts.map((a) => ({ id: a.path, label: a.label ?? "Output", text: a.text ?? "" })),
    odd: all.filter((a) => !isPicture(a) && a.text === undefined).map((a) => a.label ?? a.path),
  };
}

const KIND_SAID: Record<Point["proof_kind"], string> = {
  test: "a test",
  command: "a command",
  screenshot: "pictures",
  recording: "a recording",
  look: "your own look",
};

function unprovenLine(view: FeatureView, p: Point): string {
  const serving = view.tasks.filter((t) => t.serves.includes(p.id));
  if (serving.length === 0) {
    return "No subtask was planned for it";
  }
  const left = serving.find((t) => t.state === "deferred");
  return left ? `The subtask for it was left out: ${left.title}` : "Nothing proves this yet";
}

function settledLine(p: Point, state: PromiseState, summary: string, proof: ProofSaid, own: string): string {
  if (state === "waived") {
    return own ? `You accepted it without proof: ${own}` : "Accepted without proof";
  }
  if (state === "looked") {
    return own ? `You looked: ${own}` : "You looked at it";
  }
  const shots = proof.cases.flatMap((c) => [...c.before, ...c.after]).length;
  if (shots > 0) {
    return `Shown in ${count(shots, "picture", "pictures")}`;
  }
  return summary ? `Proven by ${KIND_SAID[p.proof_kind]}: ${summary}` : `Proven by ${KIND_SAID[p.proof_kind]}`;
}

function promiseLine(view: FeatureView, p: Point, state: PromiseState, proof: ProofSaid): { line: string; tone?: Tone } {
  const summary = itemsOf(view, p)[0]?.summary ?? "";
  const tail = summary ? `: ${summary}` : "";
  const own = view.review?.waivers.filter((w) => w.point === p.id).at(-1)?.text ?? "";
  const bad: Partial<Record<PromiseState, { line: string; tone: Tone }>> = {
    failed: { line: `Its check failed${tail}`, tone: "bad" },
    stale: { line: `The proof is older than the code${tail}`, tone: "warn" },
    unproven: { line: unprovenLine(view, p), tone: "warn" },
    look: { line: "Only a person can judge this", tone: "info" },
  };
  return bad[state] ?? { line: settledLine(p, state, summary, proof, own) };
}

function extraOf(view: FeatureView, p: Point, state: PromiseState, proof: ProofSaid): string[] {
  const out: string[] = [];
  if (state === "unproven") {
    out.push(`It should be proven by ${KIND_SAID[p.proof_kind]}.`);
  }
  if (state === "look" && proof.cases.length === 0) {
    out.push("The factory sent no picture and no steps. Try it in the feature yourself before you confirm.");
  }
  if ((state === "stale" || state === "unproven") && view.state === "proving") {
    out.push("The factory is working on the proofs. You only need to act if this stays.");
  }
  return out;
}

function codeFor(view: FeatureView, title: string, tasks: string[], open?: string): CodeRef | null {
  const merges = kept(view)
    .filter((m) => tasks.includes(m.task) && m.files.length > 0)
    .map(mergeKey);
  return merges.length > 0 ? { title, merges, open } : null;
}

const LONG = 150;
const plainOf = (p: Point): string => p.plain?.trim() || p.text;

function decidedOf(view: FeatureView, p: Point): { id: string; text: string }[] {
  const all = view.decisions ?? [];
  return (p.decisions ?? []).flatMap((id) => {
    const d = all.find((x) => x.id === id);
    if (d === undefined) {
      return [];
    }
    const value = d.value?.trim();
    return [{ id, text: value ? `${d.text} Decided: ${value}` : d.text }];
  });
}

function promiseRow(view: FeatureView, p: Point): PromiseRow {
  const state = promiseState(view, p);
  const proof = proofOf(itemsOf(view, p));
  const serving = view.tasks.filter((t) => t.serves.includes(p.id));
  const blocks = BLOCKS.includes(state);
  const first = proof.cases[0];
  const decide: ("looked" | "waive")[] = state === "look" && p.proof_kind === "look" ? ["looked", "waive"] : ["waive"];
  return {
    is: "promise",
    id: `p:${p.id}`,
    point: p.id,
    title: plainOf(p),
    exact: plainOf(p) === p.text && p.text.length <= LONG ? "" : p.text,
    decided: decidedOf(view, p),
    ...promiseLine(view, p, state, proof),
    blocks,
    state,
    thumb: blocks ? null : (first?.after[0] ?? null),
    proof,
    builtBy: serving.map((t) => t.title),
    extra: extraOf(view, p, state, proof),
    acts: blocks ? decide : [],
    code: codeFor(
      view,
      plainOf(p),
      serving.map((t) => t.key),
    ),
  };
}

const BY = { reviewer: "An AI reviewer", signal: "An automatic check" };
const whereOf = (f: Finding): string | null => (f.file ? `${f.file}${f.line ? `:${f.line}` : ""}` : null);

function riskRow(view: FeatureView, f: Finding, index: number): RiskRow {
  const level = f.level ?? "low";
  const holders = view.merges.filter((m) => m.files.some((x) => x.path === f.file)).map((m) => m.task);
  return {
    is: "risk",
    id: `r:${index}`,
    title: f.text,
    line: f.why ?? "",
    ...(level === "low" ? {} : { tone: "warn" as const }),
    level,
    by: BY[f.source],
    where: whereOf(f),
    ref: whereOf(f) ?? f.text,
    code: codeFor(view, whereOf(f) ?? "The code behind this risk", holders, f.file),
  };
}

function gapRows(view: FeatureView): GapRow[] {
  const files: string[] = [];
  for (const m of view.merges) {
    for (const f of m.files) {
      const lines = (f.hunks ?? []).flatMap((h) => h.lines);
      const adds = lines.filter((l) => l.t === "add").length;
      const dels = lines.filter((l) => l.t === "del").length;
      if (adds !== f.adds || dels !== f.dels) {
        files.push(f.path);
      }
    }
  }
  const unique = [...new Set(files)];
  if (unique.length === 0) {
    return [];
  }
  return [
    {
      is: "gap",
      id: "gap",
      title: "Part of the code could not be shown",
      line: count(unique.length, "file", "files"),
      tone: "warn",
      files: unique,
    },
  ];
}

const LEVELS = ["high", "medium", "low"];

const REVIEWER = {
  off: "No AI reviewer is set up for this repository, so nobody but you has read the code.",
  none: "The AI review of this version has not started yet.",
  running: "An AI reviewer is reading this version. What it finds will appear here. You do not have to wait for it.",
  unavailable: "The AI review could not run, so nobody but you has read the code.",
};

function reviewerSaid(view: FeatureView): ReviewSaid["reviewer"] {
  const state = view.reviewState;
  if (state === undefined) {
    return null;
  }
  const unread = view.reviewUnread ?? [];
  const note = view.reviewNote ?? "";
  if (state !== "done") {
    return { said: REVIEWER[state], note: state === "unavailable" ? note : "", unread, tone: state === "unavailable" ? "warn" : undefined };
  }
  const asks = view.reviewVerdict === "request_changes";
  return {
    said: asks
      ? "An AI reviewer read this version and asks for changes."
      : "An AI reviewer read this version and found nothing that should stop it.",
    note,
    unread,
    tone: asks ? "warn" : undefined,
  };
}

const silenceOf = (view: FeatureView): string | null =>
  view.findings.length === 0 && view.reviewState === undefined
    ? "No risks or notes were reported. This page cannot tell whether a reviewer looked."
    : null;

function publishedSaid(view: FeatureView): ReviewSaid["published"] {
  const p = view.published;
  if (view.approved !== true || p === undefined) {
    return undefined;
  }
  if (p.url?.startsWith("https://")) {
    return {
      said: `The factory opened the pull request${p.branch === undefined ? "" : ` from ${p.branch}`}. Merging it is up to you.`,
      url: p.url,
      tone: undefined,
    };
  }
  if (p.refused !== undefined) {
    return {
      said: `The factory refused to publish this version, so no pull request was opened: ${plainEnd(p.refused)}. Once the cause is fixed, accept the new version.`,
      url: undefined,
      tone: "bad",
    };
  }
  if (p.error !== undefined) {
    return {
      said: `The factory could not open the pull request: ${plainEnd(p.error)}. It tries a few times by itself. If this stays, the cause has to be fixed first.`,
      url: undefined,
      tone: "bad",
    };
  }
  if (view.publish === "off") {
    return undefined;
  }
  return {
    said: "The factory is checking the accepted version for secrets, pushing it and opening the pull request. Nothing is merged.",
    url: undefined,
    tone: undefined,
  };
}

const sum = (ns: number[]): number => ns.reduce((a, b) => a + b, 0);
const priced = (t: FeatureTask | undefined): string => (typeof t?.cost === "number" ? `$${t.cost.toFixed(2)}` : "");

function taskAside(t: FeatureTask | undefined): string {
  const proves = t === undefined || t.serves.length === 0 ? "" : `Proves ${count(t.serves.length, "promise", "promises")}`;
  return [proves, priced(t)].filter(Boolean).join(" · ");
}

function taskFacts(m: Merge, t: FeatureTask | undefined): { id: string; label: string; value: string }[] {
  const repairs = repairsSaid(m);
  const runs = t?.run ?? 1;
  return [
    { id: "commits", label: "Commits", value: String(m.commits) },
    ...(runs > 1 ? [{ id: "runs", label: "Agent runs", value: `${runs}, so it did not pass the first time` }] : []),
    ...(repairs ? [{ id: "repairs", label: "Repairs", value: repairs }] : []),
  ];
}

function changeRows(view: FeatureView): ChangeRow[] {
  const notes = findingsOf(view).filter((f) => f.layer === 2);
  const lastWith = (file: string | undefined): string | undefined =>
    kept(view)
      .filter((m) => m.files.some((x) => x.path === file))
      .at(-1)?.task;
  const merged = kept(view).map((m): ChangeRow => {
    const mine = notes.filter((f) => lastWith(f.file) === m.task).map((f) => f.text);
    const files = count(m.files.length, "file", "files");
    const task = view.tasks.find((t) => t.key === m.task);
    const serves = task?.serves ?? [];
    const size = linesSaid(sum(m.files.map((f) => f.adds)), sum(m.files.map((f) => f.dels)));
    const texts = serves.flatMap((id) => view.spec.points.filter((p) => p.id === id).map(plainOf));
    return {
      id: mergeKey(m),
      title: taskTitle(view, m.task),
      line: mine[0] ? `${mine[0]}${mine.length > 1 ? ` (and ${mine.length - 1} more)` : ""}` : `Changes ${files}: ${size}`,
      aside: taskAside(task),
      more: mine.slice(1),
      proves: texts,
      facts: [{ id: "files", label: "Files", value: m.files.map((f) => f.path).join(", ") }, ...taskFacts(m, task)],
      code: codeFor(view, taskTitle(view, m.task), [m.task]),
    };
  });
  const left = view.tasks
    .filter((t) => t.state === "deferred")
    .map(
      (t): ChangeRow => ({
        id: `left:${t.key}`,
        title: t.title,
        line: "Left out of this feature",
        aside: "",
        more: [],
        proves: [],
        facts: [],
        code: null,
      }),
    );
  return [...merged, ...left];
}

function costSaid(view: FeatureView): string {
  const costs = view.tasks.map((t) => t.cost);
  const known = costs.filter((c): c is number => typeof c === "number");
  if (known.length === 0) {
    return "Not priced";
  }
  const total = `$${known.reduce((a, b) => a + b, 0).toFixed(2)}`;
  return known.length < costs.length ? `${total}, some subtasks not priced` : total;
}

function aboutOf(view: FeatureView): ReviewSaid["about"] {
  const merged = view.tasks.filter((t) => t.state === "merged").length;
  const left = view.tasks.filter((t) => t.state === "deferred").length;
  return [
    { id: "cost", label: "Cost", value: costSaid(view) },
    { id: "tasks", label: "Subtasks", value: `${merged} merged${left > 0 ? `, ${left} left out` : ""}` },
    { id: "spec", label: "Spec version", value: String(view.spec.revision) },
    { id: "tip", label: "Version checked", value: view.tip.slice(0, 7) },
    { id: "id", label: "Feature id", value: view.id },
  ];
}

const ACCEPT_NEXT = {
  on: "The factory then pushes this version and opens a pull request on GitHub. Nothing is merged: you merge it yourself.",
  off: "Nothing is merged. You get the commands to merge it yourself.",
  unknown: "Nothing is merged.",
};

function acceptAsks(view: FeatureView, states: PromiseState[], gaps: number): Asks {
  const risks = serious(view).length;
  const waived = states.filter((s) => s === "waived").length;
  const parts = [
    waived > 0 ? `you waived ${count(waived, "promise", "promises")}` : "",
    risks > 0 ? `${count(risks, "risk is", "risks are")} open` : "",
    gaps > 0 ? "part of the code could not be shown" : "",
  ].filter(Boolean);
  const publishes = view.publish === "on";
  const calm = publishes ? "Open a pull request for this feature?" : "Accept this feature?";
  const warned = parts.length === 0 ? "" : ` ${upper(list(parts))}.`;
  return {
    title: risks > 0 ? `Accept with ${count(risks, "open risk", "open risks")}?` : calm,
    body: `${view.title} (${view.id}).${warned} ${ACCEPT_NEXT[view.publish ?? "unknown"]}`,
    confirm: publishes ? "Open pull request" : "Accept",
  };
}

export const acceptConfirm = (view: FeatureView): string => `open a pull request for ${view.id}`;

export const WITHDRAW_SAID =
  "The feature goes back to waiting for your review and nothing else changes. A pull request that was already opened stays open, so close it by hand on GitHub.";

const plainEnd = (s: string): string => s.trim().replace(/[.!]+$/, "");

const ACCEPT_SAID = {
  on: "Accepting merges nothing. The factory then pushes this version and opens a pull request, which you merge yourself.",
  off: "Accepting merges nothing. It gives you the commands to merge.",
  unknown: "Accepting merges nothing.",
};

function sendBackAsks(view: FeatureView, visit: Visit): Asks | null {
  const n = visit.drafts.length;
  if (n === 0) {
    return null;
  }
  const taken = view.approved ? " Your acceptance is taken back." : "";
  return {
    title: "Send this feature back?",
    body: `Each comment becomes one subtask, so the factory starts ${count(n, "more agent run", "more agent runs")}, paid like any other run. The feature returns here for review when they are done. You cannot recall this.${taken}`,
  };
}

const ORDER: PromiseState[] = ["failed", "stale", "unproven", "look"];

export function reviewSaid(view: FeatureView, visit: Visit): ReviewSaid {
  const rows = view.spec.points.map((p) => promiseRow(view, p));
  const states = rows.map((r) => r.state);
  const stand = standOf(view, visit, states);
  const risks = findingsOf(view)
    .map((f, i) => ({ f, row: riskRow(view, f, i) }))
    .filter((x) => x.f.layer === 3);
  const gaps = gapRows(view);
  const open = !["changed", "merged", "sent_back"].includes(stand);
  const bad = rows.filter((r) => r.blocks).sort((a, b) => ORDER.indexOf(a.state) - ORDER.indexOf(b.state));
  const loud = risks.map((x) => x.row).filter((r) => r.level !== "low");
  const settled = rows.filter((r) => !r.blocks);
  return {
    stand,
    title: `Feature: ${view.title}`,
    headline: headlineOf(stand, view, visit, states),
    can: {
      accept: stand === "ready",
      sendBack: open && visit.drafts.length > 0,
      decide: open && stand !== "accepted" && stand !== "accept_sent",
      comment: open,
      withdraw: stand === "accepted" && (view.can ?? []).includes("withdraw"),
    },
    acceptAsks: acceptAsks(view, states, gaps.length),
    acceptSaid: ACCEPT_SAID[view.publish ?? "unknown"],
    sendBackAsks: sendBackAsks(view, visit),
    mergeCommands: (view.merge_help ?? []).map((l) => l.trim()).filter((l) => l.startsWith("git ") || l.startsWith("gh ")),
    unshown: gaps
      .flatMap((g) => g.files)
      .slice(0, 50)
      .map((f) => `${f.slice(0, 250)} (the changed lines were not all sent)`),
    published: publishedSaid(view),
    eyes: [...bad, ...loud.sort((a, b) => LEVELS.indexOf(a.level) - LEVELS.indexOf(b.level)), ...gaps],
    gets: [...settled.filter((r) => r.thumb), ...settled.filter((r) => !r.thumb)],
    smallRisks: risks.map((x) => x.row).filter((r) => r.level === "low"),
    changes: changeRows(view),
    changesNote: changesNote(view),
    otherChanges: otherSaid(view),
    look: lookFirst(view),
    files: fileRows(view),
    silence: silenceOf(view),
    reviewer: reviewerSaid(view),
    lowered: (view.lowered ?? []).map((l, i) => ({
      id: `${l.record}:${i}`,
      text: l.plain ? l.text : `${l.text} (this is not a plain fix of an old problem, so it is yours to decide)`,
      look: l.look ?? "",
      tone: l.plain ? undefined : ("warn" as const),
    })),
    about: aboutOf(view),
    before: (view.review?.comments ?? []).map((c) => ({ id: c.id, text: c.text, at: c.at })),
  };
}

export interface CodeFile {
  id: string;
  path: string;
  line: string;
  subtask: string;
  open: boolean;
  parts: {
    id: string;
    header: string;
    at: number;
    lines: { id: string; mark: "same" | "added" | "removed"; text: string; oldNo?: number; newNo?: number }[];
  }[];
}

const MARK = { ctx: "same", add: "added", del: "removed" } as const;

function numbered(l: { t: "ctx" | "add" | "del"; n: number }): { oldNo?: number; newNo?: number } {
  if (l.n === 0) {
    return {};
  }
  return l.t === "del" ? { oldNo: l.n } : { newNo: l.n };
}

export function codeOf(view: FeatureView, ref: CodeRef): CodeFile[] {
  const merges = view.merges.filter((m) => ref.merges.includes(mergeKey(m)));
  const files = merges.flatMap((m) =>
    m.files
      .filter((f) => ref.only === undefined || f.path === ref.only)
      .map(
        (f): CodeFile => ({
          id: `${mergeKey(m)}:${f.path}`,
          path: f.path,
          line: `${count(f.adds, "line", "lines")} added, ${f.dels === 0 ? "none" : f.dels} removed`,
          subtask: merges.length > 1 ? taskTitle(view, m.task) : "",
          open: false,
          parts: (f.hunks ?? []).map((h, hi) => ({
            id: `${hi}`,
            header: h.header,
            at: h.lines.find((l) => l.n > 0)?.n ?? 0,
            lines: h.lines.map((l, li) => ({ id: `${hi}:${li}`, mark: MARK[l.t], text: l.text, ...numbered(l) })),
          })),
        }),
      ),
  );
  const only = files.length === 1;
  return files.map((f) => ({ ...f, open: only || f.path === ref.open }));
}

export const SEND_BACK_SAID =
  "Say what should change about the feature as a whole. To aim at one promise, one risk or one part of the code, open it below and press Comment there. Nothing is sent until you press Send back.";

export function sendBackBody(drafts: Draft[]): { type: "change"; text: string; layer: string; ref: string }[] {
  return drafts.map((d) => ({ type: "change", text: d.text, layer: String(d.layer), ref: d.ref }));
}
