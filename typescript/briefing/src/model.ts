import type { HoldQuestion } from "@shelf/ui-contract";
import { fmtDur, fmtFresh, fmtUsd, type RunLine, type Stop, type Warning } from "@shelf/ui-contract/briefing";
import { type ConcernSaid, concernSaid, progressSaid } from "@shelf/ui-work/words";
import type { Day } from "./fixture";

export type TurnItem =
  | { kind: "question"; id: string; q: HoldQuestion; run: RunLine | undefined; concern: ConcernSaid | null }
  | { kind: "review"; id: string; run: RunLine; concern: ConcernSaid | null }
  | { kind: "failed"; id: string; run: RunLine; concern: ConcernSaid | null };

export interface LookItem {
  run: RunLine;
  concern: ConcernSaid;
  stuck: boolean;
}

export interface WorkingItem {
  run: RunLine;
  line: string;
  left: boolean;
}

export interface Home {
  headline: string;
  since: string;
  turn: TurnItem[];
  look: LookItem[];
  working: WorkingItem[];
  wide: Warning[];
}

const OVER: Stop[] = ["landed", "stopped"];
const LATE_SEC = 30 * 60;

export const needIsLate = (q: HoldQuestion, now: number): boolean => q.since !== undefined && now - q.since > LATE_SEC;

export function openNeeds(needs: HoldQuestion[]): HoldQuestion[] {
  const answered = (q: HoldQuestion) => (q.answer === undefined ? 0 : 1);
  return needs.filter((q) => q.kind !== "stuck").sort((a, b) => answered(a) - answered(b) || (a.since ?? 0) - (b.since ?? 0));
}

const own = (day: Day, run: RunLine, dismissed: boolean): Warning[] =>
  day.warnings.filter((w) => w.run === run.id && Boolean(w.dismissed) === dismissed);

export const isStuck = (day: Day, run: RunLine): boolean => day.warnings.some((w) => w.run === run.id && w.kind === "stuck");

function turnOf(day: Day, needs: HoldQuestion[]): TurnItem[] {
  const concern = (run: RunLine | undefined) => (run ? concernSaid(own(day, run, false)) : null);
  const questions = openNeeds(needs).map((q): TurnItem => {
    const run = day.runs.find((r) => r.id === q.run);
    return { kind: "question", id: q.id, q, run, concern: concern(run) };
  });
  const asked = new Set(questions.map((t) => t.run?.id));
  const rest = day.runs.filter((r) => !asked.has(r.id));
  const failed = rest
    .filter((r) => r.position.stop === "failed")
    .map((run): TurnItem => ({ kind: "failed", id: run.id, run, concern: concern(run) }));
  const reviews = rest
    .filter((r) => r.position.stop === "look")
    .map((run): TurnItem => ({ kind: "review", id: run.id, run, concern: concern(run) }));
  return [...questions, ...failed, ...reviews];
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

const plural = (n: number, one: string, many: string): string => `${n} ${n === 1 ? one : many}`;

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

function sinceLine(day: Day, sinceLabel: string | undefined): string {
  const done = [
    day.landed.length > 0 ? `${day.landed.length} merged` : "",

    day.sentBack.length > 0 ? `${day.sentBack.length} sent back` : "",
  ].filter(Boolean);
  const spent = [
    day.today.costUsd === null ? "" : `${fmtUsd(day.today.costUsd)} where priced`,
    day.today.freshTokens === null ? "" : `${fmtFresh(day.today.freshTokens)} new tokens`,
  ].filter(Boolean);
  const first = done.length > 0 ? `${sinceLabel ? `Since ${sinceLabel}` : "Recently"}: ${done.join(", ")}.` : "";
  const second = spent.length > 0 ? `Today: ${spent.join(", ")}.` : "";
  return [first, second].filter(Boolean).join(" ");
}

export function home(day: Day, needs: HoldQuestion[], sinceLabel?: string): Home {
  const turn = turnOf(day, needs);
  const taken = new Set(turn.map((t) => t.run?.id));
  const moving = day.runs.filter((r) => !(OVER.includes(r.position.stop) || taken.has(r.id)));
  const look = moving
    .map((run) => ({ run, concern: concernSaid(own(day, run, false)), stuck: isStuck(day, run) }))
    .filter((l): l is LookItem => l.concern !== null)
    .sort((a, b) => (b.concern.tone === "bad" ? 1 : 0) - (a.concern.tone === "bad" ? 1 : 0));
  const looked = new Set(look.map((l) => l.run.id));
  const working = moving
    .filter((r) => !looked.has(r.id))
    .map((run) => ({ run, line: workingLine(day, run), left: own(day, run, true).length > 0 }))
    .sort((a, b) => Number(a.run.position.stop === "quota") - Number(b.run.position.stop === "quota"));
  const open = turn.filter((t) => t.kind !== "question" || t.q.answer === undefined).length;
  return {
    headline: headline(open, look.length, working.length),
    since: sinceLine(day, sinceLabel),
    turn,
    look,
    working,
    wide: day.warnings.filter((w) => !(w.dismissed || w.run)),
  };
}

export const waited = (q: HoldQuestion, now: number): string =>
  q.since === undefined ? "" : `stood still for ${fmtDur(Math.max(0, now - q.since))}`;
