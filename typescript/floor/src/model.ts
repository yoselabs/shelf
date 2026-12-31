import type { Day } from "@shelf/ui-briefing/fixture";
import type { HoldQuestion } from "@shelf/ui-contract";
import { fmtDur, type RunLine } from "@shelf/ui-contract/briefing";
import { limitsSaid, planName } from "@shelf/ui-work/limits";
import { concernSaid } from "@shelf/ui-work/words";

type Tone = "neutral" | "info" | "ok" | "warn" | "bad";

export interface Place {
  key: string;
  name: string;
  run?: RunLine | undefined;
  line: string;
  tone?: Tone | undefined;
  need?: HoldQuestion | undefined;
  look?: boolean | undefined;
}

interface NextRow {
  id: string;
  title: string;
  line: string;
}

export interface Floor {
  headline: string;
  note: string;
  whole: string | null;
  planNotes: string[];
  slots: Place[];
  sandboxes: Place[];
  loose: Place[];
  inUse: string;
  next: NextRow[];
}

const count = (n: number, one: string, many: string): string => `${n} ${n === 1 ? one : many}`;

const WAITS: Partial<Record<RunLine["position"]["stop"], (run: RunLine, sec: string) => { text: string; tone?: Tone }>> = {
  answer: (_run, sec) => ({ text: `Waits for your answer for ${sec}`, tone: "info" }),
  look: (_run, sec) => ({ text: `Finished. Waits for your review for ${sec}`, tone: "info" }),
  quota: (run) => ({ text: run.plan ? `Waits for ${planName(run.plan)}` : "Waits for a plan to open again" }),
  failed: () => ({ text: "Failed. It holds the slot until you decide", tone: "bad" }),
  setup: (_run, sec) => ({ text: `Setting up the slot for ${sec}` }),
  landing: (_run, sec) => ({ text: `Merging for ${sec}` }),
  stopped: () => ({ text: "Stopped" }),
  parked: () => ({ text: "Failed and set aside. Its work is saved, and it runs again only when you say so", tone: "bad" }),
};

function placeLine(run: RunLine, day: Day): { text: string; tone?: Tone | undefined } {
  const open = day.warnings.filter((w) => w.run === run.id && !w.dismissed);
  const concern = concernSaid(open, run);
  if (concern) {
    return {
      text: concern.more.length > 0 ? `${concern.sentence} (and ${concern.more.length} more)` : concern.sentence,
      tone: concern.tone,
    };
  }
  const sec = fmtDur(Math.max(0, day.now - run.position.since));
  const waits = WAITS[run.position.stop]?.(run, sec);
  return waits ?? { text: `${sec} in this step` };
}

function idleLine(slot: Day["slots"][number], day: Day): string {
  const why = (slot.idleWhy ?? "")
    .replace(/\p{Extended_Pictographic}\uFE0F?/gu, "")
    .replace(/\s+/g, " ")
    .trim();
  if (why) {
    return `${why.charAt(0).toUpperCase()}${why.slice(1)}`;
  }
  return day.queue.length === 0 ? "Nothing is queued for it" : "The next task should start shortly";
}

function placeOf(name: string, run: RunLine | undefined, day: Day, needs: HoldQuestion[], idle: string): Place {
  if (!run) {
    return { key: `slot:${name}`, name, line: idle };
  }
  const line = placeLine(run, day);
  const need = needs.find((q) => q.run === run.id && q.answer === undefined && q.kind !== "stuck");
  return { key: `run:${run.id}`, name, run, line: line.text, tone: line.tone, need };
}

const byName = (a: Place, b: Place): number => a.name.localeCompare(b.name, undefined, { numeric: true });

function places(day: Day, needs: HoldQuestion[]): { slots: Place[]; sandboxes: Place[]; loose: Place[] } {
  const live = day.runs.filter((r) => !["landed", "queue", "replaced"].includes(r.position.stop));
  const listed = new Set(day.slots.map((s) => s.name));
  const out: Place[] = [];
  for (const slot of day.slots) {
    const here = live.filter((r) => r.slot === slot.name);
    if (here.length === 0) {
      const look = slot.look ? { look: true, tone: "warn" as const } : {};
      out.push({ ...placeOf(slot.name, undefined, day, needs, idleLine(slot, day)), key: `slot:${slot.id}`, ...look });
    }
    for (const run of here) {
      out.push(placeOf(slot.name, run, day, needs, ""));
    }
  }
  const unlisted = live.filter((r) => r.slot && !listed.has(r.slot)).map((r) => placeOf(r.slot ?? "", r, day, needs, ""));
  const all = [...out, ...unlisted].sort(byName);
  const fresh = new Set([
    ...day.slots.filter((s) => s.mode === "fresh").map((s) => s.name),
    ...live.filter((r) => r.mode === "fresh").map((r) => r.slot),
  ]);
  return {
    slots: all.filter((p) => !fresh.has(p.name)),
    sandboxes: all.filter((p) => fresh.has(p.name)),
    loose: live.filter((r) => !r.slot).map((r) => placeOf("No slot yet", r, day, needs, "")),
  };
}

function nextLine(q: Day["queue"][number]): string {
  const what = q.waitsOn === "slot" ? "a slot" : q.waitsOn;
  return `Waits for ${what}${q.preflight ? ". Has a warning before it starts" : ""}`;
}

function planNotes(day: Day): { whole: string | null; notes: string[] } {
  const said = limitsSaid(day.plans, day.runs, day.now);
  const closed = said.groups.flatMap((g) => g.plans).filter((p) => p.state === "closed" || p.state === "limited");
  return {
    whole: said.whole,
    notes: said.whole ? [] : closed.map((p) => `${p.name}: ${[p.sentence, p.effect].filter(Boolean).join(" ")}`),
  };
}

export function floorOf(day: Day, needs: HoldQuestion[]): Floor {
  const p = places(day, needs);
  const all = [...p.slots, ...p.sandboxes, ...p.loose];
  const runs = all.filter((x) => x.run);
  const idle = p.slots.filter((x) => !(x.run || x.look)).length;
  const dirty = p.slots.filter((x) => x.look).length;
  const going = runs.filter((x) => !["failed", "parked", "stopped"].includes(x.run?.position.stop ?? "")).length;
  const ended = runs.length - going;
  const look = all.filter((x) => x.tone === "bad" || x.tone === "warn").length;
  const turn = runs.filter((x) => x.tone === "info").length;
  const marks = [
    look > 0 ? `${look} ${look === 1 ? "is" : "are"} worth a look` : "",
    turn > 0 ? `${count(turn, "waits", "wait")} for you` : "",
  ].filter(Boolean);
  const limits = planNotes(day);
  const names = new Set(p.slots.map((x) => x.name));
  const busy = new Set(p.slots.filter((x) => x.run).map((x) => x.name));
  return {
    headline: [
      `${count(going, "run is", "runs are")} in progress.`,
      ended > 0 ? `${count(ended, "run has", "runs have")} failed or stopped.` : "",
      `${count(idle, "slot is", "slots are")} idle.`,
      dirty > 0 ? `${count(dirty, "slot needs", "slots need")} a look.` : "",
    ]
      .filter(Boolean)
      .join(" "),
    note:
      marks.length > 0 ? `${marks.join(" and ")}. ${look + turn === 1 ? "It is" : "They are"} marked below.` : "Nothing here needs you.",
    whole: limits.whole,
    planNotes: limits.notes,
    ...p,
    inUse: `${busy.size} of ${names.size} in use`,
    next: day.queue.map((q) => ({ id: q.id, title: q.title, line: nextLine(q) })),
  };
}
