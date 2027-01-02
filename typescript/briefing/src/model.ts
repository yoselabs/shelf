import type { HoldQuestion } from "@shelf/ui-contract";
import { fmtDur, fmtFresh, fmtUsd, type RunLine, type Stop, type Warning } from "@shelf/ui-contract/briefing";
import { type ConcernSaid, concernSaid, failedSaid, isGateFail, progressSaid } from "@shelf/ui-work/words";
import type { Day } from "./fixture";

export type TurnItem =
  | { kind: "question"; id: string; q: HoldQuestion; run: RunLine | undefined; concern: ConcernSaid | null }
  | { kind: "review"; id: string; run: RunLine; concern: ConcernSaid | null }
  | { kind: "failed"; id: string; runId: string; title: string; reason: string; run: RunLine | undefined; concern: ConcernSaid | null }
  | { kind: "answered"; id: string; q: HoldQuestion; answer: string; run: RunLine };

export type Kept = Record<string, { q: HoldQuestion; answer: string }>;

export interface LookItem {
  run: RunLine;
  concern: ConcernSaid;
  stuck: boolean;
}

export interface WorkingItem {
  run: RunLine;
  line: string;
  left: ConcernSaid | null;
}

export interface Home {
  headline: string;
  since: string;
  turn: TurnItem[];
  look: LookItem[];
  working: WorkingItem[];
  wide: Warning[];
}

const OVER: Stop[] = ["landed", "stopped", "replaced"];
const LATE_SEC = 30 * 60;

export const needIsLate = (q: HoldQuestion, now: number): boolean => q.since !== undefined && now - q.since > LATE_SEC;

export function openNeeds(needs: HoldQuestion[]): HoldQuestion[] {
  const answered = (q: HoldQuestion) => (q.answer === undefined ? 0 : 1);
  return needs.filter((q) => q.kind !== "stuck").sort((a, b) => answered(a) - answered(b) || (a.since ?? 0) - (b.since ?? 0));
}

const own = (day: Day, run: RunLine, dismissed: boolean): Warning[] =>
  day.warnings.filter((w) => w.run === run.id && Boolean(w.dismissed) === dismissed);

export const isStuck = (day: Day, run: RunLine): boolean => day.warnings.some((w) => w.run === run.id && w.kind === "stuck");

function failedOf(day: Day, needs: HoldQuestion[], concern: (run: RunLine | undefined) => ConcernSaid | null): TurnItem[] {
  const fromNeeds = needs.filter(isGateFail).map((q): TurnItem => {
    const run = day.runs.find((r) => r.id === q.run);
    return {
      kind: "failed",
      id: q.id,
      runId: q.run,
      title: run?.ticket.title ?? q.run,
      reason: failedSaid(q, run),
      run,
      concern: concern(run),
    };
  });
  const named = new Set(fromNeeds.map((t) => (t.kind === "failed" ? t.runId : "")));
  const fromRuns = day.runs
    .filter((r) => (r.position.stop === "failed" || r.position.stop === "parked") && !named.has(r.id))
    .map((run): TurnItem => {
      const reason = `Failed at ${progressSaid(run, false)} and will not continue by itself.`;
      return { kind: "failed", id: run.id, runId: run.id, title: run.ticket.title, reason, run, concern: concern(run) };
    });
  return [...fromNeeds, ...fromRuns];
}

function turnOf(day: Day, needs: HoldQuestion[], kept: Kept): TurnItem[] {
  const concern = (run: RunLine | undefined) => (run ? concernSaid(own(day, run, false), run) : null);
  const questions = openNeeds(needs)
    .filter((q) => !isGateFail(q))
    .map((q): TurnItem => {
      const run = day.runs.find((r) => r.id === q.run);
      return { kind: "question", id: q.id, q, run, concern: concern(run) };
    });
  const asked = new Set(questions.map((t) => (t.kind === "question" ? t.q.id : "")));
  const answered = Object.values(kept).flatMap(({ q, answer }): TurnItem[] => {
    const run = day.runs.find((r) => r.id === q.run && r.position.stop === "answer");
    return run && !asked.has(q.id) ? [{ kind: "answered", id: q.id, q, answer, run }] : [];
  });
  const failed = failedOf(day, needs, concern);
  const taken = new Set([...questions, ...answered, ...failed].map((t) => (t.kind === "failed" ? t.runId : t.run?.id)));
  const reviews = day.runs
    .filter((r) => r.position.stop === "look" && !taken.has(r.id))
    .map((run): TurnItem => ({ kind: "review", id: run.id, run, concern: concern(run) }));
  return [...questions, ...failed, ...reviews, ...answered];
}

export function askedSaid(run: RunLine): string {
  const worked = run.activeSec === null ? "" : ` after ${fmtDur(run.activeSec)} of work`;
  return `Asked at ${progressSaid(run, false)}${worked}.`;
}

function workingLine(day: Day, run: RunLine): string {
  if (run.position.stop === "quota") {
    return `Waits for quota · ${progressSaid(run, false)}`;
  }
  if (run.position.stop === "answer") {
    return `Waits for an answer · ${progressSaid(run, false)}`;
  }
  return progressSaid(run, isStuck(day, run));
}

export function headline(turn: number, look: number, working: number): string {
  const parts = [
    turn ? `${plural(turn, "thing is", "things are")} waiting for you.` : "",
    look ? `${plural(look, turn ? "more run is" : "run is", turn ? "more runs are" : "runs are")} worth a look.` : "",
  ].filter(Boolean);
  if (parts.length > 0) {
    return parts.join(" ");
  }
  return working === 0 ? "Nothing needs you. Nothing is running." : `Nothing needs you. ${plural(working, "run is", "runs are")} working.`;
}

const plural = (n: number, one: string, many: string): string => `${n} ${n === 1 ? one : many}`;

const oldSpent = (t: Day["today"]): string[] =>
  [
    t.costUsd === null ? "" : `${fmtUsd(t.costUsd)} where priced`,
    t.freshTokens === null ? "" : `${fmtFresh(t.freshTokens)} new tokens`,
  ].filter(Boolean);

const some = (n: number | undefined, said: (n: number) => string): string => (n !== undefined && n > 0 ? said(n) : "");

function spentSaid(t: Day["today"]): string[] {
  if (t.launches === undefined) {
    return oldSpent(t);
  }
  if (t.launches === 0) {
    return [];
  }
  return [
    `${t.costUsd === null ? "no price known" : fmtUsd(t.costUsd)} for ${plural(t.launches, "agent start", "agent starts")}`,
    some(t.unpriced, (n) => `${n} of them without a price`),
    t.freshTokens === null ? "" : `${fmtFresh(t.freshTokens)} tokens of work`,
    some(t.usageUnknown, (n) => `${plural(n, "start", "starts")} did not report tokens`),
  ].filter(Boolean);
}

function sinceLine(day: Day, sinceLabel: string | undefined): string {
  const done = [
    day.landed.length > 0 ? `${day.landed.length} merged` : "",

    day.sentBack.length > 0 ? `${day.sentBack.length} sent back` : "",
  ].filter(Boolean);
  const spent = spentSaid(day.today);
  const first = done.length > 0 ? `${sinceLabel ? `Since ${sinceLabel}` : "Recently"}: ${done.join(", ")}.` : "";
  const second = spent.length > 0 ? `Today: ${spent.join(", ")}.` : "";
  return [first, second].filter(Boolean).join(" ");
}

export function home(day: Day, needs: HoldQuestion[], sinceLabel?: string, kept: Kept = {}, features = 0): Home {
  const turn = turnOf(day, needs, kept);
  const taken = new Set(turn.map((t) => (t.kind === "failed" ? t.runId : t.run?.id)));
  const moving = day.runs.filter((r) => !(OVER.includes(r.position.stop) || taken.has(r.id)));
  const look = moving
    .map((run) => ({ run, concern: concernSaid(own(day, run, false), run), stuck: isStuck(day, run) }))
    .filter((l): l is LookItem => l.concern !== null)
    .sort((a, b) => (b.concern.tone === "bad" ? 1 : 0) - (a.concern.tone === "bad" ? 1 : 0));
  const looked = new Set(look.map((l) => l.run.id));
  const working = moving
    .filter((r) => !looked.has(r.id))
    .map((run) => ({ run, line: workingLine(day, run), left: concernSaid(own(day, run, true), run) }))
    .sort((a, b) => Number(a.run.position.stop === "quota") - Number(b.run.position.stop === "quota"));
  const open = turn.filter((t) => t.kind !== "answered" && (t.kind !== "question" || t.q.answer === undefined)).length;
  return {
    headline: headline(open + features, look.length, working.length),
    since: sinceLine(day, sinceLabel),
    turn,
    look,
    working,
    wide: day.warnings.filter((w) => !(w.dismissed || w.run)),
  };
}

export const waited = (q: HoldQuestion, now: number): string =>
  q.since === undefined ? "" : `stood still for ${fmtDur(Math.max(0, now - q.since))}`;

export function nextUp(day: Day): Day["queue"] {
  const running = new Set(day.runs.flatMap((r) => [r.id.toLowerCase(), r.ticket.id.toLowerCase()]));
  return day.queue.filter((q) => !running.has(q.id.toLowerCase()));
}
