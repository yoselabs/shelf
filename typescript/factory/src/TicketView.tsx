import { Tabs } from "@base-ui/react/tabs";
import {
  health,
  type JournalEntry,
  project,
  type RunCard,
  type RunControl,
  type RunStatus,
  type Ticket,
  type TranscriptEvent,
} from "@shelf/ui-contract";
import { type EventLine, RunFollow } from "@shelf/ui-contract/follow";
import { must, swallow } from "@shelf/ui-contract/must";
import { summary } from "@shelf/ui-contract/summary";
import { Stack } from "@shelf/ui-kit/Stack";
import { runPlace, type Stage as StageT, stages } from "@shelf/ui-stages";
import type { StatusBar } from "@shelf/ui-status";
import { ticket } from "@shelf/ui-ticket";
import { inferKind, type Transcript } from "@shelf/ui-transcript";
import { Activity } from "@shelf/ui-work/Activity";
import { fold, type Step } from "@shelf/ui-work/log";
import { Now } from "@shelf/ui-work/Now";
import { type RefObject, useEffect, useRef, useState } from "react";
import { baseStatus, demoEvents, journal, places, stagesDemo, ticketFor } from "./fixture";

interface LiveArgs {
  id: string;
  tx: Transcript;
  sb: StatusBar;
  stg: HTMLElement | null;
  holder: HTMLElement | null | undefined;
  stageData: StageT[] | undefined;
  blocked: () => boolean;
}

async function pullEvents(id: string, offset: number): Promise<{ offset: number; lines: EventLine[] }> {
  const r = await fetch(`api/runs/${encodeURIComponent(id)}/events?offset=${offset}`, { cache: "no-store" });
  return (await r.json()) as { offset: number; lines: EventLine[] };
}

function followLive(a: LiveArgs): () => void {
  const run = new RunFollow(Date.now() / 1000);
  const sb = a.sb;
  sb.update(run.status);
  if (a.holder) {
    a.holder.hidden = true;
  }
  if (a.stageData?.length && a.stg) {
    stages(a.stg, { stages: a.stageData, onSelect: (node) => a.tx.only(node) });
  }
  let offset = 0;
  let stop = false;
  const step = async (): Promise<void> => {
    const j = await pullEvents(a.id, offset);
    offset = j.offset;
    for (const e of j.lines.flatMap((l) => run.push(l))) {
      a.tx.push(e);
    }
    if (j.lines.length > 0) {
      sb.update(run.status);
    }
  };
  const poll = async (): Promise<void> => {
    try {
      await step();
    } catch (error) {
      swallow(error);
    }
    if (!stop) {
      setTimeout(poll, 700);
    }
  };
  void poll();
  const tick = setInterval(() => sb.tick(Date.now() / 1000), 1000);
  return () => {
    stop = true;
    clearInterval(tick);
    a.tx.clear();
  };
}

function stepStatus(st: RunStatus, e: { type: string; text: string; ok?: boolean | undefined }): RunStatus {
  const now = Date.now() / 1000;
  let next: RunStatus = { ...st, lastEventAt: now };
  if (e.type === "tool" && e.ok === undefined) {
    next = { ...next, running: { text: e.text, startedAt: now }, commands: { ...next.commands, total: next.commands.total + 1 } };
  }
  if (e.type === "tool" && e.ok !== undefined) {
    next = { ...next, running: undefined };
  }
  if (e.type === "error") {
    next = { ...next, commands: { ...next.commands, failed: next.commands.failed + 1 } };
  }
  return {
    ...next,
    tokens: { ...next.tokens, output: (next.tokens.output ?? 0) + 120, cacheRead: (next.tokens.cacheRead ?? 0) + 4000 },
    context: { ...next.context, used: (next.context.used ?? 0) + 900 },
  };
}

type DemoEvent = ReturnType<typeof project>[number];

function clockEvent(e0: DemoEvent, clock: { vt: number; calls: number }): DemoEvent {
  const gap = [0, 2, 12, 4, 3, 7][Math.min(5, ++clock.calls)] ?? 3;
  const isTool = e0.type === "tool" && e0.id;
  if (isTool && e0.ok === undefined) {
    clock.vt += gap;
  } else if (isTool && e0.ms !== undefined) {
    clock.vt += e0.ms / 1000;
  }
  return isTool ? { ...e0, ts: clock.vt } : e0;
}

interface DemoArgs {
  card: string;
  tx: Transcript;
  sb: StatusBar;
  stg: HTMLElement;
  sum: HTMLElement;
  place: HTMLElement;
  silent: RefObject<boolean>;
}

function writeSummary(st: RunStatus, a: DemoArgs): void {
  const now = Date.now() / 1000;
  const r = st.running;
  const text = summary({
    now,
    health: health(st, now, { quietAfter: 6, stuckAfter: 15 }),
    attempt: 2,
    maxAttempts: 3,
    failedNode: "gate",
    withNow: false,
    running: r ? { text: r.text, kind: inferKind(r.text), startedAt: r.startedAt } : undefined,
    silentFor: now - st.lastEventAt,
  });
  a.sum.textContent = text;
  const holder = a.sum.parentElement;
  if (holder) {
    holder.hidden = text === "" && !a.place.childElementCount;
  }
}

function runDemo(a: DemoArgs): () => void {
  const start = Date.now() / 1000;
  let st = baseStatus(start);
  const sb = a.sb;
  sb.update(st);
  stages(a.stg, { stages: stagesDemo, onSelect: (id) => a.tx.only(id) });
  a.place.replaceChildren();
  const here = places[a.card];
  if (here) {
    a.place.append(runPlace(here));
  }
  const events = [...project(journal), ...demoEvents];
  const clock = { vt: start, calls: 0 };
  let i = 0;
  const feed = setInterval(() => {
    const e0 = events[i];
    if (a.silent.current || e0 === undefined) {
      return;
    }
    i++;
    const e = clockEvent(e0, clock);
    a.tx.push(e);
    st = stepStatus(st, e);
    sb.update(st);
  }, 900);
  writeSummary(st, a);
  const tick = setInterval(() => {
    sb.tick(Date.now() / 1000);
    writeSummary(st, a);
  }, 1000);
  return () => {
    clearInterval(feed);
    clearInterval(tick);
    a.tx.clear();
  };
}

async function loadJournal(file: File, t: Transcript, silent: RefObject<boolean>): Promise<boolean> {
  try {
    const entries = JSON.parse(await file.text()) as JournalEntry[];
    silent.current = true;
    t.clear();
    for (const ev of project(entries)) {
      t.push(ev);
    }
    return true;
  } catch {
    return false;
  }
}

function DemoControls({ t, silent }: { t: RefObject<Transcript | null>; silent: RefObject<boolean> }) {
  const [paused, setPaused] = useState(false);
  const [badFile, setBadFile] = useState(false);
  const onFile = async (file: File | undefined): Promise<void> => {
    if (file && t.current) {
      setBadFile(!(await loadJournal(file, t.current, silent)));
    }
  };
  return (
    <div className="bar demo">
      <span>demo controls</span>
      <button
        type="button"
        className="btn"
        onClick={() => {
          t.current?.pause(!paused);
          setPaused(!paused);
        }}
      >
        {paused ? "resume feed" : "pause feed"}
      </button>
      <button
        type="button"
        className="btn"
        onClick={() => {
          silent.current = !silent.current;
        }}
      >
        simulate silence
      </button>
      <label className="btn" title="a file made by typescript/tools/export_journal.py">
        {badFile ? "That file is not a journal export." : "load a real journal…"}
        <input type="file" accept="application/json,.json" hidden onChange={(e) => void onFile(e.target.files?.[0])} />
      </label>
    </div>
  );
}

const KEEP = 800;

interface Feed {
  steps: Step[];
  only: string | null;
}

function feedInto(set: (f: (was: Feed) => Feed) => void): Transcript {
  let events: TranscriptEvent[] = [];
  let held: TranscriptEvent[] = [];
  let paused = false;
  const show = () => {
    const steps = fold(events);
    set((was) => ({ ...was, steps }));
  };
  return {
    push(ev) {
      if (paused) {
        held.push(ev);
        return;
      }
      events = [...events, ev].slice(-KEEP);
      show();
    },
    pause(v) {
      paused = v;
      if (!v) {
        events = [...events, ...held].slice(-KEEP);
        held = [];
        show();
      }
    },
    filter() {
      show();
    },
    only(node) {
      set((was) => ({ ...was, only: node }));
    },
    showNew() {
      show();
    },
    clear() {
      events = [];
      held = [];
      show();
    },
  };
}

export function TicketView({
  card,
  tab,
  onTab,
  newSince,
  live,
  ticketData,
  stageData,
  blocked,
}: {
  card: RunCard;
  tab: string;
  onTab: (t: string) => void;
  newSince?: number | undefined;
  live?: boolean | undefined;
  ticketData?: Ticket | undefined;
  stageData?: StageT[] | undefined;
  blocked?: boolean | undefined;
}) {
  const blockedRef = useRef(Boolean(blocked));
  blockedRef.current = Boolean(blocked);
  const work = useRef<HTMLDivElement>(null);
  const [seen, setSeen] = useState<{ status: RunStatus; now: number } | null>(null);
  const sum = useRef<HTMLDivElement>(null);
  const stg = useRef<HTMLDivElement>(null);
  const place = useRef<HTMLSpanElement>(null);
  const [feed, setFeed] = useState<Feed>({ steps: [], only: null });
  const t = useRef<Transcript | null>(null);
  const silent = useRef(false);
  const view = useRef<{ update(t: Ticket): void } | null>(null);

  useEffect(() => {
    view.current = ticket(must(work.current), ticketData ?? ticketFor(card));
  }, [card, ticketData]);

  useEffect(() => {
    const tx = feedInto(setFeed);
    const sb: StatusBar = {
      update: (status) => setSeen({ status: { ...status }, now: Date.now() / 1000 }),
      tick: (now) => setSeen((was) => (was ? { ...was, now } : was)),
    };
    t.current = tx;
    if (live) {
      return followLive({
        id: card.id,
        tx,
        sb,
        stg: stg.current,
        holder: sum.current?.parentElement,
        stageData,
        blocked: () => blockedRef.current,
      });
    }
    return runDemo({
      card: card.id,
      tx,
      sb,
      stg: must(stg.current),
      sum: must(sum.current),
      place: must(place.current),
      silent,
    });
  }, [live, card.id, stageData]);

  return (
    <>
      {seen ? <Now status={seen.status} now={seen.now} blocked={blocked} quietAfter={live ? 60 : 6} stuckAfter={live ? 180 : 15} /> : null}
      <div className="summary">
        <span ref={sum} />
        <span ref={place} className="place" />
      </div>
      <div className="stg" ref={stg} hidden={live && !stageData?.length} />
      <Tabs.Root className="tabs inner" value={tab} onValueChange={(v) => onTab(String(v))}>
        <Tabs.List className="k-root k-tab-list" aria-label="Parts of this run">
          <Tabs.Tab className="k-tab" value="exec">
            Activity
          </Tabs.Tab>
          <Tabs.Tab className="k-tab" value="work">
            Ticket
          </Tabs.Tab>
        </Tabs.List>
        <Tabs.Panel className="panel" value="work" keepMounted>
          <div ref={work} />
        </Tabs.Panel>
        <Tabs.Panel className="panel" value="exec" keepMounted>
          <Stack gap={3} className="k-root k-pad">
            <Activity
              since={newSince}
              steps={feed.steps}
              only={feed.only}
              names={Object.fromEntries((stageData ?? []).map((st) => [st.id, st.label]))}
            />
          </Stack>
          {new URLSearchParams(location.search).has("demo") && <DemoControls t={t} silent={silent} />}
        </Tabs.Panel>
      </Tabs.Root>
    </>
  );
}

function StopButton({ id, onControl }: { id: string; onControl: (c: RunControl) => void }) {
  const [sure, setSure] = useState(false);
  return (
    <button
      type="button"
      className="btn"
      title="The agent ends and the slot is released"
      onBlur={() => setSure(false)}
      onClick={() => {
        setSure(!sure);
        if (sure) {
          onControl({ kind: "stop", ticket: id });
        }
      }}
    >
      {sure ? `Stop ${id}? Click again` : "Stop"}
    </button>
  );
}

function SteerInput({ id, onControl }: { id: string; onControl: (c: RunControl) => void }) {
  const [steer, setSteer] = useState("");
  return (
    <input
      className="steer"
      value={steer}
      placeholder="Tell the agent…"
      aria-label="tell the agent"
      onChange={(e) => setSteer(e.target.value)}
      onKeyDown={(e) => {
        if (e.key === "Enter" && steer.trim()) {
          onControl({ kind: "steer", ticket: id, text: steer.trim() });
          setSteer("");
        }
      }}
    />
  );
}

export function TicketMenu({
  card,
  onControl,
  onCompare,
  serverMode,
}: {
  card: RunCard;
  onControl: (c: RunControl) => void;
  onCompare?: (() => void) | undefined;
  serverMode?: boolean | undefined;
}) {
  const local = !serverMode && (card.lane === "run" || card.lane === "gate" || card.lane === "hold");
  const live = card.lane === "run" || card.lane === "gate" || card.lane === "hold";
  return (
    <details className="menu">
      <summary className="btn" aria-label="more actions">
        ⋯
      </summary>
      <div className="menu-pop">
        {local && (
          <button
            type="button"
            className="btn"
            onClick={() => onControl({ kind: "park", ticket: card.id })}
            title="Pause this run and free its slot"
          >
            Park
          </button>
        )}
        {live && <StopButton id={card.id} onControl={onControl} />}
        {local && <SteerInput id={card.id} onControl={onControl} />}
        {onCompare && (
          <button type="button" className="btn" onClick={onCompare} title="Same ticket, two workflows, side by side">
            Compare trials
          </button>
        )}
      </div>
    </details>
  );
}
