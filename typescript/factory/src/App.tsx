import { Tabs } from "@base-ui/react/tabs";
import { Briefing } from "@shelf/ui-briefing";
import { type Day, fullDay } from "@shelf/ui-briefing/fixture";
import { runLine } from "@shelf/ui-briefing/runline";
import { capacity } from "@shelf/ui-capacity";
import { type Compare, compare, makeDiffs, type Trial } from "@shelf/ui-compare";
import { compareFixture } from "@shelf/ui-compare/src/fixture";
import type { HoldQuestion, Lane, RunControl } from "@shelf/ui-contract";
import { floorCounts, needsYou, type RunCard } from "@shelf/ui-contract";
import { ACTION_LABEL, type RunLine, rankWarnings, type Warning, type WarningAction, warningIcon } from "@shelf/ui-contract/briefing";
import { must } from "@shelf/ui-contract/must";
import { seenStore } from "@shelf/ui-contract/summary";
import { Boundary } from "@shelf/ui-kit/Boundary";
import { type LandingState, landing } from "@shelf/ui-landing";
import { landingFixture, landingNow } from "@shelf/ui-landing/src/fixture";
import { timeline } from "@shelf/ui-timeline";
import type { Sent } from "@shelf/ui-work/Receipt";
import { useCallback, useEffect, useRef, useState } from "react";
import { type Data, SampleBanner, Unreachable, useSnapshot } from "./connection";
import { dayFromSnapshot } from "./dayLive";
import { type Features, FeaturesTab, useFeatures } from "./features";
import { waitingRuns } from "./fixture";
import { sendIntent } from "./live";
import { dataMode, showApp } from "./source";
import { TicketMenu, TicketView } from "./TicketView";

const laneForStop = (stop: string): Lane => {
  if (stop === "look") {
    return "hold";
  }
  return ["stage", "answer", "quota", "setup"].includes(stop) ? "run" : "ready";
};
const winnerOf = (id: string, a: string): "a" | "b" | undefined => {
  if (id === "") {
    return undefined;
  }
  return id === a ? "a" : "b";
};
const intentKind = (action: string): "stop" | "retry" | "confirm_warning" => {
  if (action === "stop" || action === "retry") {
    return action;
  }
  return "confirm_warning";
};

const seen = seenStore();
if (!seen.get("T-101")) {
  seen.mark("T-101", Date.now() / 1000 + 8);
}

type Notify = (text: string) => void;

const _LANES = [
  { id: "ready", title: "Ready", color: "#7f8799" },
  { id: "run", title: "Running", color: "#7aa2f7" },
  { id: "gate", title: "Gate", color: "#e0af68" },
  { id: "hold", title: "Owner hold", color: "#f7768e" },
  { id: "done", title: "Landed", color: "#9ece6a" },
] as const;

const _SWIM: Record<string, { id: string; title: string; note?: string | undefined }[]> = {
  slots: [
    { id: "slot-1", title: "slot-1", note: "warm checkout" },
    { id: "slot-2", title: "slot-2", note: "warm checkout" },
    { id: "slot-3", title: "slot-3", note: "free" },
  ],
  sandboxes: [{ id: "sandboxes", title: "New sandbox per task", note: "cold start each" }],
};

function Alive({ data, day }: { data: Data; day?: Day | undefined }) {
  const c = day
    ? {
        running: day.runs.filter((r) => ["stage", "answer", "setup"].includes(r.position.stop)).length,
        stuck: day.warnings.filter((w) => w.kind === "stuck" && !w.dismissed).length,
        waiting: day.runs.filter((r) => r.position.stop === "quota").length,
      }
    : floorCounts(data.slots);
  const [last, setLast] = useState(Date.now() / 1000);
  const [now, setNow] = useState(Date.now() / 1000);
  useEffect(() => {
    const beat = setInterval(() => {
      if (!data.live) {
        setLast(Date.now() / 1000);
      }
    }, 3500);
    const tick = setInterval(() => setNow(Date.now() / 1000), 1000);
    return () => {
      clearInterval(beat);
      clearInterval(tick);
    };
  }, [data.live]);
  const newest = Math.max(0, ...Object.values(data.statuses).map((x) => x.lastEventAt));
  const age = Math.max(0, Math.round(now - (data.live && newest > 0 ? newest : last)));
  let tone = "ok";
  if (c.stuck > 0) {
    tone = "bad";
  } else if (age > 20) {
    tone = "warn";
  }
  const quiet = age > 20 ? `No activity for ${Math.round(age / 10) * 10}s` : "Live";
  tone = age > 20 ? "warn" : "ok";
  return (
    <span className="alive" data-tone={tone} title="Whether the factory is still sending activity">
      <i />
      {quiet}
    </span>
  );
}

const cardFromRun = (r: RunLine): RunCard => ({
  id: r.ticket.id,
  title: r.ticket.title,
  lane: laneForStop(r.position.stop),
  slot: r.slot,
  cost: r.costUsd,
  elapsedSec: r.activeSec ?? undefined,
});
interface Focus {
  warning?: string | undefined;
  stage?: string | undefined;
}
interface WarnApi {
  onWarning: (w: Warning, verdict: "expected" | "real", action?: WarningAction) => Promise<Sent>;
}

function RunHeader({
  run,
  warnings,
  now,
  onWarning,
  focus,
}: { run: RunLine; warnings: Warning[]; now: number; focus?: string | undefined } & WarnApi) {
  const el = useRef<HTMLDivElement>(null);
  useEffect(() => {
    el.current?.replaceChildren(runLine(run, { now, showSlot: true }));
  }, [run, now]);
  const mine = warnings.filter((w) => w.run === run.id || w.runs?.includes(run.id));
  return (
    <div className="run-head">
      <div ref={el} />
      {mine.map((w) => (
        <div
          key={w.id}
          className="run-warn"
          data-bad={w.severity === "bad"}
          data-dismissed={Boolean(w.dismissed)}
          data-focus={focus === w.id}
        >
          <span title={w.evidence[0]?.label}>
            {warningIcon(w.kind)} {w.text}
          </span>
          {w.dismissed ? (
            <em>dismissed as {w.dismissed.verdict}</em>
          ) : (
            <>
              <button type="button" className="btn" onClick={() => onWarning(w, "expected")}>
                ✓ Expected
              </button>
              {w.actions[0] && (
                <button type="button" className="btn" onClick={() => onWarning(w, "real", w.actions[0])}>
                  {ACTION_LABEL[w.actions[0]]}
                </button>
              )}
            </>
          )}
        </div>
      ))}
      <div className="run-quiet">
        {run.workflow.experiment ? `🧪 ${run.workflow.experiment.name} · ` : ""}
        {run.workflow.name}@v{run.workflow.version}
        {run.baseline ? ` · usual from ${run.baseline.n} runs` : " · no baseline yet"}
      </div>
    </div>
  );
}

const SAMPLE_SENT: Sent = { ok: true, note: "Sample data: nothing was sent." };
const asSent = (note: string): Sent =>
  note.startsWith("Sent") ? { ok: true, note: "Waiting for the runner to take it." } : { ok: false, note };
const sampleAnswer = (apply: () => void): Promise<Sent> => {
  apply();
  return Promise.resolve(SAMPLE_SENT);
};
function answerLive(q: HoldQuestion, answer: string): Promise<Sent> {
  if (q.kind !== "gate") {
    return sendIntent({ run: q.run, kind: "answer", question: q.id, value: answer }).then(asSent);
  }
  if (!/^(approve|accept|yes|ok)/i.test(answer)) {
    return Promise.resolve({ ok: false, note: "The factory can only take an approval for a gate yet. Open the run to stop or retry it." });
  }
  return sendIntent({ run: q.run, kind: "approve", question: q.id }).then(asSent);
}

function BriefingView({
  day,
  needs,
  onOpen,
  onWarning,
  onAnswer,
  goto,
  notify,
  live,
}: {
  day: Day;
  needs: HoldQuestion[];
  onOpen: (id: string, f?: Focus) => void;
  onAnswer: (q: HoldQuestion, a: string) => void;
  goto: (v: string) => void;
  notify: Notify;
  live: boolean;
} & WarnApi) {
  return (
    <Briefing
      day={day}
      needs={needs}
      sinceLabel={new Date(day.lastSeen * 1000).toTimeString().slice(0, 5)}
      onOpen={onOpen}
      onWarning={(w, verdict, action) => onWarning(w, verdict, action)}
      onAnswer={(q, a) => (live ? answerLive(q, a) : sampleAnswer(() => onAnswer(q, a)))}
      onRetry={live ? (run) => sendIntent({ run, kind: "retry" }).then(asSent) : undefined}
      onUndo={live ? undefined : (pr) => notify(`Undo requested for #${pr}.`)}
      onTrials={() => goto("trials")}
    />
  );
}

function TimelineView({ day, onOpen, data }: { day: Day; onOpen: (id: string, f?: Focus) => void; data: Data }) {
  const el = useRef<HTMLDivElement>(null);
  const cube = useRef<ReturnType<typeof timeline> | null>(null);
  const cb = useRef(onOpen);
  cb.current = onOpen;
  useEffect(() => {
    cube.current = timeline(must(el.current), { onOpen: (id, f) => cb.current(id, f) });
    const t = setInterval(() => cube.current?.tick(), 1000);
    return () => clearInterval(t);
  }, []);
  useEffect(() => {
    cube.current?.update(day);
  }, [day]);
  return (
    <>
      <section className="box single">
        <h2>Floor</h2>
        <div ref={el} />
      </section>
      <details className="more">
        <summary>Plans and limits</summary>
        <Capacity onOpen={(id) => onOpen(id)} data={data} />
      </details>
      <details className="more">
        <summary>Landing queue</summary>
        <Landing notify={() => undefined} data={data} />
      </details>
    </>
  );
}

function Trials({ day, notify, data }: { day: Day; notify: Notify; data: Data }) {
  const [comparing, setComparing] = useState(true);
  if (data.live) {
    const c = data.cases?.find((x) => x.trials.length >= 2);
    return (
      <section className="box single">
        <h2>Trials</h2>
        {c ? (
          <TrialPair title={c.title} caseId={c.caseId} a={c.trials[0] as Trial} b={c.trials[1] as Trial} notify={notify} />
        ) : (
          <p className="run-quiet">No trials yet. When a case has run under two workflow versions, the two runs are compared here.</p>
        )}
      </section>
    );
  }
  return (
    <section className="box single">
      <h2>Trials</h2>
      {day.experiment ? (
        <p className="run-quiet">
          🧪 {day.experiment.name}: {day.experiment.text}. Pick two runs of the same case to compare them.
        </p>
      ) : (
        <p className="run-quiet">No experiments yet. A workflow version that runs as an experiment shows here, arm against arm.</p>
      )}
      {comparing && <CompareView onClose={() => setComparing(false)} notify={notify} />}
      {!comparing && (
        <button type="button" className="btn" onClick={() => setComparing(true)}>
          Show the comparison
        </button>
      )}
    </section>
  );
}

function TrialPair({ title, caseId, a, b, notify }: { title: string; caseId: string; a: Trial; b: Trial; notify: Notify }) {
  const el = useRef<HTMLDivElement>(null);
  useEffect(() => {
    let data: Compare = { caseId, title, a, b, diffs: makeDiffs(a, b) };
    const c = compare(must(el.current), data, {
      onPick: (id) => {
        data = { ...data, winner: winnerOf(id, a.id) };
        c.update(data);
      },
      onOpen: (id) => notify(`Run ${id}`),
    });
  }, [caseId, a.id, b.id, title, b, notify, a]);
  return <div ref={el} />;
}

function LandNeeds({ landNeeds }: { landNeeds: (HoldQuestion & { url?: string | undefined })[] }) {
  return (
    <section className="box single land-needs">
      <h2>Waiting for you on GitHub</h2>
      {landNeeds.map((q) => (
        <div key={q.id} className="land-need">
          👀 {q.prompt}{" "}
          {q.url && (
            <a href={q.url} target="_blank" rel="noopener noreferrer">
              Open the pull request →
            </a>
          )}
        </div>
      ))}
    </section>
  );
}

const isLive = (card: RunCard): boolean => card.lane === "run" || card.lane === "gate" || card.lane === "hold";

function useDrawerWidth() {
  const [width, setWidth] = useState(() => Number(localStorage.getItem("yose-drawer")) || 0);
  const drag = (e: React.PointerEvent) => {
    e.preventDefault();
    const move = (m: PointerEvent) => {
      const w = Math.min(720, Math.max(420, window.innerWidth - m.clientX - 12));
      setWidth(w);
      localStorage.setItem("yose-drawer", String(w));
    };
    const up = () => {
      window.removeEventListener("pointermove", move);
      window.removeEventListener("pointerup", up);
    };
    window.addEventListener("pointermove", move);
    window.addEventListener("pointerup", up);
  };
  const reset = () => {
    setWidth(0);
    localStorage.removeItem("yose-drawer");
  };
  return { width, drag, reset };
}

function useEscapeAndClock(close: () => void): number {
  const [now, setNow] = useState(Date.now() / 1000);
  useEffect(() => {
    const esc = (e: KeyboardEvent) => {
      if (e.key === "Escape") {
        close();
      }
    };
    window.addEventListener("keydown", esc);
    const t = setInterval(() => setNow(Date.now() / 1000), 1000);
    return () => {
      window.removeEventListener("keydown", esc);
      clearInterval(t);
    };
  }, [close]);
  return now;
}

interface Opened {
  selected: RunCard | undefined;
  run: RunLine | undefined;
  focus: string | undefined;
  tab: string;
  open: boolean;
  lastSeen: number;
}

function useOpenRun(day: Day, data: Data, pick: string | undefined) {
  const [st, setSt] = useState<Opened>({ selected: undefined, run: undefined, focus: undefined, tab: "work", open: false, lastSeen: 0 });
  const openRun = useCallback(
    (id: string, f?: Focus) => {
      const r = day.runs.find((x) => x.id === id || x.ticket.id === id);
      const fromLive = data.live ? data.cards.find((x) => x.id === id || x.id === r?.id) : undefined;
      const c = fromLive ?? (r && cardFromRun(r));
      if (!c) {
        return;
      }
      const lastSeen = seen.get(c.id);
      seen.mark(c.id, Date.now() / 1000);
      setSt({ selected: c, run: r, focus: f?.warning, tab: f?.stage ? "exec" : "work", open: true, lastSeen });
    },
    [day.runs, data.live, data.cards],
  );
  useEffect(() => {
    if (pick) {
      openRun(pick);
    }
  }, [pick, openRun]);
  const setOpen = useCallback((open: boolean) => setSt((p) => ({ ...p, open })), []);
  const setTab = useCallback((tab: string) => setSt((p) => ({ ...p, tab })), []);
  return { st, openRun, setOpen, setTab };
}

function controlHandler(data: Data, notify: Notify): (c: RunControl) => void {
  return (c) => {
    if (data.live && (c.kind === "stop" || c.kind === "retry")) {
      void sendIntent({ run: c.ticket, kind: c.kind }).then(notify);
      return;
    }
    notify(`Sent: ${c.kind} ${c.ticket}${"text" in c ? ` "${c.text}"` : ""}. The runner does not take it yet.`);
  };
}

function Drawer({
  o,
  data,
  day,
  now,
  notify,
  goto,
  onWarning,
  setOpen,
  setTab,
  resize,
}: {
  o: Opened;
  data: Data;
  day: Day;
  now: number;
  notify: Notify;
  goto: (v: string) => void;
  setOpen: (open: boolean) => void;
  setTab: (tab: string) => void;
  resize: ReturnType<typeof useDrawerWidth>;
} & WarnApi) {
  const { selected, run } = o;
  if (!(o.open && selected)) {
    return null;
  }
  const toTrials = data.live
    ? undefined
    : () => {
        setOpen(false);
        goto("trials");
      };
  return (
    <section className="box drawer">
      <hr
        className="grip"
        aria-orientation="vertical"
        onPointerDown={resize.drag}
        onDoubleClick={resize.reset}
        title="drag to resize, double-click to reset"
      />
      <h2>
        {selected.id} <span className="ttl">{selected.title}</span>
        <span className="grow" />
        {isLive(selected) && (
          <TicketMenu card={selected} onControl={controlHandler(data, notify)} onCompare={toTrials} serverMode={data.live} />
        )}
        <button type="button" className="btn" onClick={() => setOpen(false)} aria-label="close">
          ✕
        </button>
      </h2>
      {run && <RunHeader run={run} warnings={day.warnings} now={now} focus={o.focus} onWarning={onWarning} />}
      <div className={run && !data.live ? "lean" : undefined}>
        <TicketView
          key={selected.id}
          card={selected}
          tab={o.tab}
          onTab={setTab}
          newSince={o.lastSeen}
          live={data.live}
          ticketData={data.tickets[selected.id]}
          stageData={data.stages?.[selected.id]}
          blocked={data.runs?.[selected.id]?.health === "blocked"}
        />
      </div>
    </section>
  );
}

function Workspace({
  view,
  pick,
  notify,
  data,
  day,
  needs,
  landNeeds,
  onWarning,
  onAnswer,
  goto,
  features,
}: {
  features: Features;
  view: string;
  pick?: string | undefined;
  notify: Notify;
  data: Data;
  day: Day;
  needs: HoldQuestion[];
  landNeeds: (HoldQuestion & { url?: string | undefined })[];
  onAnswer: (q: HoldQuestion, a: string) => void;
  goto: (v: string) => void;
} & WarnApi) {
  const { st, openRun, setOpen, setTab } = useOpenRun(day, data, pick);
  const resize = useDrawerWidth();
  const close = useCallback(() => setOpen(false), [setOpen]);
  const now = useEscapeAndClock(close);
  const style = resize.width ? ({ "--drawer": `${resize.width}px` } as React.CSSProperties) : undefined;
  return (
    <div className="split" data-open={st.open} style={style}>
      <div className="main">
        {view === "briefing" && landNeeds.length > 0 && <LandNeeds landNeeds={landNeeds} />}
        {view === "briefing" && (
          <Boundary what="The briefing">
            <BriefingView
              day={day}
              needs={needs}
              onOpen={openRun}
              onAnswer={onAnswer}
              goto={goto}
              notify={notify}
              live={data.live}
              onWarning={onWarning}
            />
          </Boundary>
        )}
        {view === "floor" && <TimelineView day={day} onOpen={openRun} data={data} />}
        {(view === "features" || view === "review") && <FeaturesTab view={view} features={features} goto={goto} notify={notify} />}
        {view === "trials" && <Trials day={day} notify={notify} data={data} />}
      </div>
      {st.open && <button type="button" className="scrim" aria-label="close the drawer" tabIndex={-1} onClick={close} />}
      <Drawer
        o={st}
        data={data}
        day={day}
        now={now}
        notify={notify}
        goto={goto}
        onWarning={onWarning}
        setOpen={setOpen}
        setTab={setTab}
        resize={resize}
      />
    </div>
  );
}

function CompareView({ onClose, notify }: { onClose: () => void; notify: Notify }) {
  const el = useRef<HTMLDivElement>(null);
  useEffect(() => {
    let data: Compare = compareFixture;
    const c = compare(must(el.current), data, {
      onPick: (id) => {
        data = { ...data, winner: winnerOf(id, data.a.id) };
        c.update(data);
        notify(id ? `Picked ${id}.` : "Pick undone.");
      },
      onOpen: (id) => notify(`Open run ${id}: not wired in the demo.`),
    });
  }, [notify]);
  return (
    <>
      <div className="bar">
        <button type="button" className="btn" onClick={onClose}>
          ← back to the board
        </button>
      </div>
      <div ref={el} />
    </>
  );
}

function Landing({ notify, data }: { notify: Notify; data: Data }) {
  const el = useRef<HTMLDivElement>(null);
  useEffect(() => {
    const shift = Date.now() / 1000 - landingNow();
    const real = data.live ? data.landing : undefined;
    let state: LandingState = real ?? { ...landingFixture, items: landingFixture.items.map((i) => ({ ...i, since: i.since + shift })) };
    const l = landing(must(el.current), {
      ...state,
      onApprove: (i) => {
        state = {
          ...state,
          items: state.items.map((x) => (x.pr === i.pr ? { ...x, state: "queued", position: 1, since: Date.now() / 1000 } : x)),
        };
        l.update(state);
        notify(`Approved #${i.pr} at ${i.head.slice(0, 7)}.`);
      },
      onHold: (i) => notify(`Kept #${i.pr} held.`),
      onUndo: (i) => {
        state = { ...state, items: state.items.map((x) => (x.pr === i.pr ? { ...x, state: "undone" } : x)) };
        l.update(state);
        notify(`Undo requested for #${i.pr}.`);
      },
      onOpen: (i) => {
        const u = (i as { url?: string | undefined }).url;
        if (u) {
          window.open(u, "_blank", "noopener");
        } else {
          notify(`Open #${i.pr}: not wired in the demo.`);
        }
      },
    });
    const t = setInterval(() => l.tick(), 1000);
    return () => clearInterval(t);
  }, [data.live, notify, data.landing]);
  return (
    <section className="box single">
      <h2>Landing</h2>
      <div ref={el} />
    </section>
  );
}

function Capacity({ onOpen, data }: { onOpen: (id: string) => void; data: Data }) {
  const el = useRef<HTMLDivElement>(null);
  const c = useRef<ReturnType<typeof capacity> | null>(null);
  useEffect(() => {
    el.current?.replaceChildren();
    c.current = capacity(must(el.current), data.lanes, {
      onTicket: onOpen,
      waitingRuns: data.live ? (data.waitingRuns ?? []) : waitingRuns,
    });
  }, [data.waitingRuns?.length, data.live, onOpen, data.waitingRuns, data.lanes]);
  useEffect(() => {
    c.current?.update(data.lanes);
  }, [data]);
  return (
    <section className="box single">
      <h2>Plans</h2>
      <div ref={el} />
    </section>
  );
}

function useToast(): [string, Notify] {
  const [toast, setToast] = useState("");
  const notify: Notify = (t) => {
    setToast(t);
    window.setTimeout(() => setToast(""), 4000);
  };
  return [toast, notify];
}

const demoQuestion = (demo: Day): HoldQuestion => ({
  id: "q-641",
  run: "shf-641",
  prompt: "Filter by status only, or by status and label?",
  options: ["Status only", "Both"],
  since: demo.now - 42 * 60,
});

const demoBaseQuestion = (demo: Day): HoldQuestion => ({
  id: "q-c21c",
  run: "F-20261231-c21c-T1-1",
  prompt: "This run's base `e7a82b8` already contains the finished work, so the scope check can't pass; how should it proceed?",
  options: ["Restart the run from base 2c5b921 with both commits on top", "Skip the run and open the pull request from the branch by hand"],
  since: demo.now - 11 * 60,
});

const fmtFresh = (n: number): string => (n >= 1e6 ? `${(n / 1e6).toFixed(1)}M` : `${Math.round(n / 1e3)}k`);

function spendLabel(day: Day): string {
  const cost = day.today.costUsd === null ? "" : `$${day.today.costUsd.toFixed(2)}`;
  return day.today.freshTokens ? `${cost} · ${fmtFresh(day.today.freshTokens)}` : cost;
}

function Header({
  data,
  day,
  needs,
  off,
  home,
  goHome,
}: {
  data: Data;
  day: Day;
  needs: number;
  off: number;
  home: boolean;
  goHome: () => void;
}) {
  return (
    <header>
      Yose factory
      <Alive data={data} day={day} />
      <span className="hdr-counts" hidden={home}>
        <button type="button" className="btn need" onClick={goHome} title="Things waiting for you">
          {needs} need you
        </button>
        <button type="button" className="btn off" onClick={goHome} title="Runs that may be wasting time or tokens">
          {off} look off
        </button>
        <span className="hdr-spend" title="Spent today · fresh tokens">
          {spendLabel(day)}
        </span>
      </span>
    </header>
  );
}

function confirmWarning(data: Data, notify: Notify, w: Warning, action: WarningAction | undefined): void {
  if (data.live && action) {
    void sendIntent({ run: w.run ?? "", kind: intentKind(action), id: w.id, action }).then(notify);
  } else {
    notify(`Sent: ${action ?? "confirm"}${w.run ? ` ${w.run}` : ""}. Sample data: nothing happened.`);
  }
}

async function liveWarning(w: Warning, verdict: "expected" | "real", action: WarningAction | undefined): Promise<Sent> {
  const run = w.run ?? "";
  if (verdict === "expected") {
    return asSent(await sendIntent({ run, kind: "dismiss_warning", id: w.id }));
  }
  return asSent(await sendIntent({ run, kind: action ? intentKind(action) : "confirm_warning", id: w.id, action }));
}

function warningHandler(
  data: Data,
  notify: Notify,
  mark: (id: string, m: Warning["dismissed"]) => void,
): (w: Warning, verdict: "expected" | "real", action?: WarningAction) => Promise<Sent> {
  return async (w, verdict, action) => {
    const done = () => mark(w.id, { at: Date.now() / 1000, value: w.value, verdict });
    if (!data.live) {
      done();
      if (verdict === "real") {
        confirmWarning(data, notify, w, action);
      }
      return SAMPLE_SENT;
    }
    const sent = await liveWarning(w, verdict, action);
    if (sent.ok) {
      done();
    }
    return sent;
  };
}

export function App() {
  const [top, setTop] = useState("briefing");
  const mode = dataMode();
  const features = useFeatures(mode);
  const [data, conn] = useSnapshot();
  const [toast, notify] = useToast();
  const [demo] = useState<Day>(() => fullDay(Date.now() / 1000));
  const [answers, setAnswers] = useState<Record<string, string>>({});
  const [dismissed, setDismissed] = useState<Record<string, Warning["dismissed"]>>({});
  const base = data.live ? dayFromSnapshot(data, Date.now() / 1000) : demo;
  const day: Day = { ...base, warnings: base.warnings.map((w) => (dismissed[w.id] ? { ...w, dismissed: dismissed[w.id] } : w)) };
  const sampleQuestions = data.live ? data.questions : [demoQuestion(demo), demoBaseQuestion(demo), ...data.questions.slice(1)];
  const needs = needsYou(
    sampleQuestions.map((q) => (answers[q.id] ? { ...q, answer: answers[q.id] } : q)),
    data.live ? data.needRuns : [],
    Date.now() / 1000,
  ).filter((q) => q.kind !== "stuck" && !q.id.startsWith("land-"));
  const landNeeds = data.questions.filter((q) => q.id.startsWith("land-")) as (HoldQuestion & { url?: string | undefined })[];

  function onAnswer(q: HoldQuestion, answer: string) {
    if (data.live) {
      void sendIntent({ run: q.run, kind: q.kind === "gate" ? "approve" : "answer", question: q.id, value: answer }).then(notify);
      return;
    }
    setAnswers((a) => ({ ...a, [q.id]: answer }));
    notify(`Answered "${answer}". Sample data: nothing was sent.`);
  }
  const onWarning = warningHandler(data, notify, (id, m) => setDismissed((d) => ({ ...d, [id]: m })));
  if (!showApp(mode, conn)) {
    return <Unreachable conn={conn} />;
  }
  return (
    <>
      {mode === "demo" && <SampleBanner />}
      <Header
        data={data}
        day={day}
        needs={needs.length}
        off={rankWarnings(day.warnings).length}
        home={top === "briefing"}
        goHome={() => setTop("briefing")}
      />
      <Tabs.Root className="tabs" value={top} onValueChange={(v) => setTop(String(v))}>
        <Tabs.List className="tablist">
          <Tabs.Tab className="tab" value="briefing">
            Briefing
          </Tabs.Tab>
          <Tabs.Tab className="tab" value="floor">
            Floor
          </Tabs.Tab>
          <Tabs.Tab className="tab" value="features">
            Features
          </Tabs.Tab>
          <Tabs.Tab className="tab" value="review">
            Review
          </Tabs.Tab>
          <Tabs.Tab className="tab" value="trials">
            Trials
          </Tabs.Tab>
        </Tabs.List>
        <Workspace
          view={top}
          notify={notify}
          data={data}
          day={day}
          needs={needs}
          landNeeds={landNeeds}
          onWarning={onWarning}
          onAnswer={onAnswer}
          goto={setTop}
          features={features}
        />
      </Tabs.Root>
      {toast && (
        <div className="toast" role="status">
          {toast}
        </div>
      )}
    </>
  );
}
