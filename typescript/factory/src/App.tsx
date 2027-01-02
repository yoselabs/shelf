import { Tabs } from "@base-ui/react/tabs";
import { Briefing } from "@shelf/ui-briefing";
import { type Day, fullDay } from "@shelf/ui-briefing/fixture";
import { compareFixture } from "@shelf/ui-compare/src/fixture";
import { Trials } from "@shelf/ui-compare/Trials";
import type { HoldQuestion, Lane, RunControl } from "@shelf/ui-contract";
import { floorCounts, needsYou, type RunCard } from "@shelf/ui-contract";
import { fmtDur, type RunLine, type Warning, type WarningAction } from "@shelf/ui-contract/briefing";
import { type FeatureNeed, featureNeeds } from "@shelf/ui-contract/feature";
import type { GateRun } from "@shelf/ui-contract/gate";
import { seenStore } from "@shelf/ui-contract/summary";
import { Floor } from "@shelf/ui-floor/Floor";
import { Bar } from "@shelf/ui-kit/Bar";
import { Boundary } from "@shelf/ui-kit/Boundary";
import { Button } from "@shelf/ui-kit/Button";
import { Card } from "@shelf/ui-kit/Card";
import { Choice } from "@shelf/ui-kit/Choice";
import { Notices, useNotify } from "@shelf/ui-kit/Notices";
import { Gate } from "@shelf/ui-work/Gate";
import { NewTask } from "@shelf/ui-work/NewTask";
import type { Sent } from "@shelf/ui-work/Receipt";
import { RunHead } from "@shelf/ui-work/RunHead";
import { useCallback, useEffect, useRef, useState } from "react";
import { useFeatureAddress } from "./address";
import { type Data, SampleBanner, Unreachable, useSnapshot } from "./connection";
import { dayFromSnapshot } from "./dayLive";
import { type Features, FeaturesTab, useFeatures } from "./features";
import { sendIntent, sendNewTask } from "./live";
import { dataMode, showApp } from "./source";
import { TicketMenu, TicketView } from "./TicketView";

const laneForStop = (stop: string): Lane => {
  if (stop === "look") {
    return "hold";
  }
  return ["stage", "answer", "quota", "setup"].includes(stop) ? "run" : "ready";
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
  const quiet = age > 20 ? `No activity for ${fmtDur(Math.round(age / 10) * 10)}` : "Live";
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

const retryLive = (run: string): Promise<Sent> => sendIntent({ run, kind: "retry" }).then(asSent);

function BriefingView({
  day,
  needs,
  onOpen,
  onWarning,
  onAnswer,
  goto,
  notify,
  live,
  features,
  onFeature,
}: {
  features: FeatureNeed[];
  onFeature: (id: string) => void;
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
      onRetry={live ? retryLive : undefined}
      onUndo={live ? undefined : (pr) => notify(`Undo requested for #${pr}.`)}
      onTrials={() => goto("trials")}
      features={features}
      onFeature={onFeature}
    />
  );
}

function RunCheck({ gate, now }: { gate: GateRun | undefined; now: number }) {
  return gate ? (
    <Card>
      <Gate gate={gate} now={now} />
    </Card>
  ) : null;
}

function TrialsView({ day, data, onOpen }: { day: Day; data: Data; onOpen: (runId: string) => void }) {
  const cases = data.live
    ? (data.cases ?? [])
    : [{ caseId: compareFixture.caseId, title: compareFixture.title, trials: [compareFixture.a, compareFixture.b] }];
  const note = !data.live && day.experiment ? `Trial ${day.experiment.name}: ${day.experiment.text}` : undefined;
  return <Trials cases={cases} note={note} canOpen={(id) => data.cards.some((c) => c.id === id)} onOpen={onOpen} />;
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
  const [st, setSt] = useState<Opened>({ selected: undefined, run: undefined, focus: undefined, tab: "exec", open: false, lastSeen: 0 });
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
      setSt({ selected: c, run: r, focus: f?.warning, tab: "exec", open: true, lastSeen });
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
  needs,
  onAnswer,
}: {
  o: Opened;
  data: Data;
  day: Day;
  now: number;
  needs: HoldQuestion[];
  onAnswer: (q: HoldQuestion, answer: string) => Promise<Sent>;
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
        {selected.id} {run ? null : <span className="ttl">{selected.title}</span>}
        <span className="grow" />
        {isLive(selected) && (
          <TicketMenu card={selected} onControl={controlHandler(data, notify)} onCompare={toTrials} serverMode={data.live} />
        )}
        <button type="button" className="btn" onClick={() => setOpen(false)} aria-label="close">
          ✕
        </button>
      </h2>
      {run && (
        <RunHead
          plans={day.plans}
          run={run}
          warnings={day.warnings}
          now={now}
          need={needs.find((q) => q.run === run.id && q.answer === undefined && q.kind !== "stuck")}
          onWarning={onWarning}
          onAnswer={onAnswer}
          onRetry={data.live ? retryLive : undefined}
        />
      )}
      <RunCheck gate={run ? data.gates?.[run.id] : undefined} now={now} />
      <div className={run ? "lean" : undefined}>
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
  feature,
}: {
  feature: { id: string | undefined; open: (id: string | undefined) => void };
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
              features={featureNeeds(features.cards)}
              onFeature={feature.open}
            />
          </Boundary>
        )}
        {view === "floor" && (
          <Boundary what="the Work screen">
            <Floor
              onRetry={data.live ? retryLive : undefined}
              day={day}
              gates={data.gates}
              needs={needs}
              onOpen={openRun}
              onWarning={(w, verdict, action) => onWarning(w, verdict, action)}
              onAnswer={(q, a) => (data.live ? answerLive(q, a) : sampleAnswer(() => onAnswer(q, a)))}
            />
          </Boundary>
        )}
        {(view === "features" || view === "review") && (
          <FeaturesTab view={view} features={features} id={feature.id} onOpen={feature.open} onBack={() => feature.open(undefined)} />
        )}
        {view === "trials" && (
          <Boundary what="the Trials screen">
            <TrialsView day={day} data={data} onOpen={openRun} />
          </Boundary>
        )}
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
        needs={needs}
        onAnswer={(q, a) => (data.live ? answerLive(q, a) : sampleAnswer(() => onAnswer(q, a)))}
        setOpen={setOpen}
        setTab={setTab}
        resize={resize}
      />
    </div>
  );
}

const TOP = [
  { id: "home", label: "Home" },
  { id: "work", label: "Work" },
  { id: "trials", label: "Trials" },
];
const WORK_VIEWS = [
  { id: "floor" as const, label: "Slots" },
  { id: "features" as const, label: "Features" },
];
type WorkView = "floor" | "features" | "review";

function useViews() {
  const [featureId, setFeatureId] = useFeatureAddress();
  const [top, setTop] = useState(featureId === undefined ? "home" : "work");
  const [work, setWork] = useState<WorkView>(featureId === undefined ? "floor" : "review");
  const from = useRef("work");
  useEffect(() => {
    if (featureId === undefined) {
      setWork((was) => (was === "review" ? "features" : was));
      setTop((was) => (was === "work" ? from.current : was));
    } else {
      setWork("review");
      setTop("work");
    }
  }, [featureId]);
  const open = (id: string | undefined) => {
    from.current = id === undefined ? "work" : top;
    setFeatureId(id);
  };
  const goto = (to: string) => {
    if (to === "floor" || to === "features" || to === "review") {
      setWork(to);
      setTop("work");
      return;
    }
    setTop(to === "trials" ? "trials" : "home");
  };
  let view: string = work;
  if (top === "home") {
    view = "briefing";
  } else if (top === "trials") {
    view = "trials";
  }
  return { top, setTop, work, setWork, goto, view, feature: { id: featureId, open } };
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
  return (
    <Notices>
      <Shell />
    </Notices>
  );
}

function Shell() {
  const views = useViews();
  const [asking, setAsking] = useState(false);
  const say = useNotify();
  const notify: Notify = (text) => say({ title: text });
  const mode = dataMode();
  const features = useFeatures(mode);
  const [data, conn] = useSnapshot();
  const [demo] = useState<Day>(() => fullDay(Date.now() / 1000));
  const [answers, setAnswers] = useState<Record<string, string>>({});
  const [dismissed, setDismissed] = useState<Record<string, Warning["dismissed"]>>({});
  const base = data.live ? dayFromSnapshot(data, Date.now() / 1000) : demo;
  const day: Day = { ...base, warnings: base.warnings.map((w) => (dismissed[w.id] ? { ...w, dismissed: dismissed[w.id] } : w)) };
  const sampleQuestions = data.live ? data.questions : [demoQuestion(demo), demoBaseQuestion(demo), ...data.questions.slice(1)];
  const replaced = new Set((data.runLines ?? []).filter((r) => r.position.stop === "replaced").map((r) => r.id));
  const needs = needsYou(
    sampleQuestions.map((q) => (answers[q.id] ? { ...q, answer: answers[q.id] } : q)),
    data.live ? data.needRuns : [],
    Date.now() / 1000,
  ).filter((q) => q.kind !== "stuck" && !q.id.startsWith("land-") && !replaced.has(q.run));
  const landNeeds = data.questions.filter((q) => q.id.startsWith("land-")) as (HoldQuestion & { url?: string | undefined })[];

  function onAnswer(q: HoldQuestion, answer: string) {
    if (data.live) {
      void sendIntent({ run: q.run, kind: q.kind === "gate" ? "approve" : "answer", question: q.id, value: answer }).then(notify);
      return;
    }
    setAnswers((a) => ({ ...a, [q.id]: answer }));
    notify(`Answered "${answer}". Sample data: nothing was sent.`);
  }
  const waiting = needs.length + featureNeeds(features.cards).length;
  const onWarning = warningHandler(data, notify, (id, m) => setDismissed((d) => ({ ...d, [id]: m })));
  if (!showApp(mode, conn)) {
    return <Unreachable conn={conn} />;
  }
  return (
    <>
      {mode === "demo" && <SampleBanner />}
      <Bar title="Yose factory" state={<Alive data={data} day={day} />}>
        <Button kind="primary" onClick={() => setAsking(true)}>
          New task
        </Button>
      </Bar>
      <Tabs.Root className="tabs" value={views.top} onValueChange={(v) => views.setTop(String(v))}>
        <Tabs.List className="k-root k-tab-list" aria-label="Screens">
          {TOP.map((t) => (
            <Tabs.Tab key={t.id} className="k-tab" value={t.id}>
              {t.label}
              {t.id === "home" && waiting > 0 ? <span className="k-tab-count">{waiting}</span> : null}
            </Tabs.Tab>
          ))}
        </Tabs.List>
        {views.top === "work" && views.work !== "review" ? (
          <Bar title="Work">
            <Choice label="What to show" value={views.work} onChange={views.setWork} options={WORK_VIEWS} />
          </Bar>
        ) : null}
        <Workspace
          view={views.view}
          notify={notify}
          data={data}
          day={day}
          needs={needs}
          landNeeds={landNeeds}
          onWarning={onWarning}
          onAnswer={onAnswer}
          goto={views.goto}
          features={features}
          feature={views.feature}
        />
      </Tabs.Root>
      <NewTask
        open={asking}
        onClose={() => setAsking(false)}
        onSave={(text) => (data.live ? sendNewTask(text) : Promise.resolve({ ok: true, note: "Sample data: nothing was saved." }))}
      />
    </>
  );
}
