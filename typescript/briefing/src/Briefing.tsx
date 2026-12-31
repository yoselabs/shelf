import type { HoldQuestion } from "@shelf/ui-contract";
import {
  ACTION_LABEL,
  fmtDur,
  fmtFresh,
  fmtUsd,
  type RunLine,
  rankWarnings,
  type Warning,
  type WarningAction,
} from "@shelf/ui-contract/briefing";
import { Against, Gauge } from "@shelf/ui-kit/Against";
import { Badge, Status, Unknown } from "@shelf/ui-kit/Badge";
import { Button } from "@shelf/ui-kit/Button";
import { Card, Clip, Code, Facts, Headline, Inline, Muted, Page, Section, Stack } from "@shelf/ui-kit/layout";
import { Peek } from "@shelf/ui-kit/Peek";
import { Steps } from "@shelf/ui-kit/Steps";
import { type Column, Table } from "@shelf/ui-kit/Table";
import { TextAnswer } from "@shelf/ui-kit/TextAnswer";
import { type ReactNode, useState } from "react";
import type { Day } from "./fixture";
import {
  currentStep,
  dayCounts,
  dayFacts,
  headline,
  hhmm,
  movingRuns,
  needIsLate,
  openNeeds,
  runStatus,
  runSteps,
  runWarnings,
  type StepRow,
  sharedSlotNames,
  slotText,
  stepRows,
  stepText,
  warningFormat,
  warningLabel,
} from "./model";

export interface BriefingProps {
  day: Day;
  needs: HoldQuestion[];
  sinceLabel?: string | undefined;
  onOpen(runId: string, focus?: { warning?: string | undefined; stage?: string | undefined }): void;
  onWarning(w: Warning, verdict: "expected" | "real", action?: WarningAction): void;
  onAnswer(q: HoldQuestion, answer: string): void;
  onUndo?: ((pr: number) => void) | undefined;
  onFloor?: (() => void) | undefined;
  onTrials?: (() => void) | undefined;
}

const NEEDS_SHOWN = 5;
const OFF_SHOWN = 3;
const RUNS_SHOWN = 8;
const QUEUE_SHOWN = 5;
const STEP_SAID = { done: "Done", now: "In progress", waiting: "Waiting", failed: "Failed", todo: "Not started" } as const;
const NEED_KIND: Record<string, string> = { gate: "Gate", question: "Question" };
const plain = (label: string): string => label.replace(/^[^\p{L}\p{N}]+/u, "");

function Prose({ text }: { text: string }) {
  let at = 0;
  const parts = text.split("`").map((part, i) => {
    const piece = { at, part, code: i % 2 === 1 };
    at += part.length + 1;
    return piece;
  });
  return <>{parts.map((p) => (p.code ? <Code key={p.at}>{p.part}</Code> : p.part))}</>;
}

function More({ hidden, open, toggle, what }: { hidden: number; open: boolean; toggle: () => void; what: string }) {
  if (hidden <= 0) {
    return null;
  }
  return (
    <div>
      <Button kind="quiet" small onClick={toggle}>
        {open ? "Show fewer" : `Show ${hidden} more ${what}`}
      </Button>
    </div>
  );
}

type NeedProps = { q: HoldQuestion; run: RunLine | undefined; now: number } & Pick<BriefingProps, "onAnswer" | "onOpen">;

function needTone(q: HoldQuestion, now: number): "bad" | "info" | undefined {
  if (q.answer !== undefined) {
    return undefined;
  }
  return needIsLate(q, now) ? "bad" : "info";
}

function NeedHead({ q, run, now }: Pick<NeedProps, "q" | "run" | "now">) {
  const open = q.answer === undefined;
  const step = run ? stepText(run) : "";
  const about = [run?.ticket.title, q.run, step ? `in ${step}` : ""].filter(Boolean).join(" · ");
  return (
    <Inline gap={2}>
      <Badge tone={open ? "bad" : "neutral"}>{NEED_KIND[q.kind ?? "question"] ?? "Question"}</Badge>
      <Muted>{about}</Muted>
      {q.since === undefined ? null : (
        <Badge tone={open && needIsLate(q, now) ? "bad" : "neutral"}>waiting {fmtDur(Math.max(0, now - q.since))}</Badge>
      )}
    </Inline>
  );
}

function NeedAnswers({ q, onAnswer, onOpen }: Pick<NeedProps, "q" | "onAnswer" | "onOpen">) {
  if (q.answer !== undefined) {
    return <Muted>You answered: {q.answer}</Muted>;
  }
  return (
    <Inline gap={2}>
      {q.options.map((o) => (
        <Button key={o} onClick={() => onAnswer(q, o)}>
          {o}
        </Button>
      ))}
      <TextAnswer label={`Another answer for ${q.run}`} placeholder="Or write another answer" send="Send" onSend={(a) => onAnswer(q, a)} />
      <Button kind="quiet" onClick={() => onOpen(q.run)}>
        Open the run
      </Button>
    </Inline>
  );
}

function NeedCard(p: NeedProps) {
  return (
    <Card tone={needTone(p.q, p.now)}>
      <NeedHead q={p.q} run={p.run} now={p.now} />
      <p className="yb-prompt">
        <Prose text={p.q.prompt} />
      </p>
      <NeedAnswers q={p.q} onAnswer={p.onAnswer} onOpen={p.onOpen} />
    </Card>
  );
}

type Row = RunLine & { stuck: boolean; warningsShown: Warning[]; sharedSlot: boolean };

const STEP_COLUMNS: Column<StepRow>[] = [
  { id: "step", header: "Step", cell: (s) => s.label },
  { id: "state", header: "State", cell: (s) => STEP_SAID[s.state] },
  { id: "tries", header: "Attempts", align: "end", width: "80px", cell: (s) => (s.used || s.state !== "todo" ? s.attempts : "") },
  {
    id: "time",
    header: "Active time",
    align: "end",
    width: "100px",
    cell: (s) => (s.used ? <Value n={s.activeSec} format={fmtDur} usual={s.usualSec} what="Time" /> : ""),
  },
  {
    id: "tokens",
    header: "Fresh tokens",
    align: "end",
    width: "110px",
    cell: (s) => (s.used ? <Value n={s.freshTokens} format={fmtFresh} usual={s.usualTokens} what="Tokens" /> : ""),
  },
];

function Value({ n, format, usual, what }: { n: number | null; format: (n: number) => string; usual?: number | undefined; what: string }) {
  if (n === null) {
    return <Unknown why={`${what} not reported`} />;
  }
  return (
    <span className="yb-value">
      <span>{format(n)}</span>
      {usual ? <Muted>usually {format(usual)}</Muted> : null}
    </span>
  );
}

function Where({ run }: { run: Row }) {
  const stuck = run.stuck;
  const status = runStatus(run, stuck);
  const steps = runSteps(run, stuck);
  const warnings = run.warningsShown;
  return (
    <Stack gap={1}>
      <Status tone={status.tone}>{status.label}</Status>
      <Peek
        label={`Steps of ${run.ticket.id}`}
        title={`${run.workflow.name}, version ${run.workflow.version}${run.startedAt ? ` · started ${hhmm(run.startedAt)}` : ""}`}
        content={
          <>
            <Table caption={`Steps of ${run.ticket.id}`} columns={STEP_COLUMNS} rows={stepRows(run, stuck)} rowKey={(s) => s.id} dense />
            {warnings.map((w) => (
              <Muted key={w.id}>{w.text}</Muted>
            ))}
          </>
        }
      >
        <Steps steps={steps} />
        <span className="yb-step">{currentStep(run, steps)}</span>
      </Peek>
    </Stack>
  );
}

function runColumns(): Column<Row>[] {
  return [
    {
      id: "run",
      header: "Run",
      cell: (r) => (
        <Stack gap={1}>
          <Clip title={r.ticket.title} lines={2}>
            <strong>{r.ticket.title}</strong>
          </Clip>
          <Clip title={r.ticket.id}>
            <Muted>{r.ticket.id}</Muted>
          </Clip>
        </Stack>
      ),
    },
    {
      id: "where",
      header: "Where it is",
      about: "The state of the run and the step it is on. Hover the steps for each one's time and tokens.",
      width: "270px",
      cell: (r) => <Where run={r} />,
    },
    {
      id: "slot",
      header: "Slot",
      width: "130px",
      cell: (r) => (
        <Stack gap={1}>
          <Clip title={slotText(r) || "No slot yet"}>{slotText(r) || <Unknown why="No slot yet" />}</Clip>
          {r.sharedSlot ? (
            <span title="Another run shows a slot with this name. Feature subtasks and tickets have separate pools, so these may be two different slots.">
              <Badge tone="warn">name used twice</Badge>
            </span>
          ) : null}
          {r.mode === "fresh" ? <Muted>fresh sandbox</Muted> : null}
        </Stack>
      ),
    },
    {
      id: "time",
      header: "Active time",
      about: "Time the agent spent working, without waiting for answers, quota or a slot",
      align: "end",
      width: "110px",
      cell: (r) => <Value n={r.activeSec} format={fmtDur} usual={r.baseline?.run.activeSec?.p50} what="Active time" />,
    },
    {
      id: "tokens",
      header: "Fresh tokens",
      about: "Tokens that were neither read from the model's cache nor written to it, against what this workflow usually takes",
      align: "end",
      width: "160px",
      cell: (r) => (
        <Against
          label="Fresh tokens"
          value={r.freshTokens}
          usual={r.baseline?.run.freshTokens?.p50}
          high={r.baseline?.run.freshTokens?.p90}
          format={fmtFresh}
        />
      ),
    },
    {
      id: "cost",
      header: "Cost",
      about: "What this run has cost so far, where the plan reports a price",
      showWhen: (rows) => rows.some((r) => r.costUsd !== null),
      align: "end",
      width: "80px",
      extra: true,
      cell: (r) => (r.costUsd === null ? <Unknown why="Cost not reported" /> : <span className="yb-num">{fmtUsd(r.costUsd)}</span>),
    },
    {
      id: "workflow",
      header: "Workflow",
      about: "Shown only for runs that do not use the standard version of their workflow",
      showWhen: (rows) => rows.some((r) => !r.workflow.isDefault),
      width: "120px",
      extra: true,
      cell: (r) =>
        r.workflow.isDefault ? (
          ""
        ) : (
          <Stack gap={1}>
            <Clip title={`${r.workflow.name}, version ${r.workflow.version}`}>
              {r.workflow.name} v{r.workflow.version}
            </Clip>
            {r.workflow.experiment ? <Muted>trial {r.workflow.experiment.name}</Muted> : null}
          </Stack>
        ),
    },
  ];
}

interface OffRow {
  w: Warning;
  more: number;
}

function offColumns(now: number, p: Pick<BriefingProps, "onOpen" | "onWarning">): Column<OffRow>[] {
  return [
    {
      id: "what",
      header: "What looks off",
      cell: ({ w, more }) => (
        <Stack gap={1}>
          <span>{w.text}</span>
          <Inline gap={2}>
            <Badge tone={w.severity === "bad" ? "bad" : "warn"}>{warningLabel(w)}</Badge>
            {more ? <Muted>and {more} more on this run</Muted> : null}
          </Inline>
        </Stack>
      ),
    },
    {
      id: "against",
      header: "Against usual",
      about: "The measured value, and how many times the usual value it is. The bar is full at twice the usual.",
      align: "end",
      width: "170px",
      cell: ({ w }) =>
        w.value === undefined ? (
          ""
        ) : (
          <Against label={warningLabel(w)} value={w.value} usual={w.usual} high={w.p90} format={warningFormat(w)} />
        ),
    },
    {
      id: "for",
      header: "For",
      align: "end",
      width: "70px",
      cell: ({ w }) => <span className="yb-num">{fmtDur(Math.max(0, now - w.since))}</span>,
    },
    {
      id: "act",
      header: "Your call",
      align: "end",
      width: "270px",
      cell: ({ w }) => {
        const run = w.run ?? w.runs?.[0];
        const action = w.actions[0];
        return (
          <span className="yb-actions">
            {run ? (
              <Button kind="quiet" small onClick={() => p.onOpen(run, { warning: w.id, stage: w.stage })}>
                Evidence
              </Button>
            ) : null}
            <Button small onClick={() => p.onWarning(w, "expected")}>
              {w.kind === "stuck" ? "Keep waiting" : "Expected"}
            </Button>
            {action ? (
              <Button kind="danger" small onClick={() => p.onWarning(w, "real", action)}>
                {plain(ACTION_LABEL[action])}
              </Button>
            ) : null}
          </span>
        );
      },
    },
  ];
}

type Queued = Day["queue"][number];
const QUEUE_COLUMNS: Column<Queued>[] = [
  { id: "id", header: "Ticket", width: "200px", cell: (c) => <Clip title={c.id}>{c.id}</Clip> },
  { id: "title", header: "Title", cell: (c) => <Clip title={c.title}>{c.title}</Clip> },
  { id: "waits", header: "Waits for", width: "200px", cell: (c) => <Clip title={c.waitsOn}>{c.waitsOn}</Clip> },
];

function Since({ day, sinceLabel, onUndo, onTrials }: Pick<BriefingProps, "day" | "sinceLabel" | "onUndo" | "onTrials">) {
  const rows: { label: string; body: ReactNode }[] = [];
  if (day.landed.length > 0) {
    rows.push({
      label: `Landed · ${day.landed.length}`,
      body: (
        <Inline gap={3}>
          {day.landed.map((l) => (
            <Inline key={l.pr} gap={1}>
              <span>{l.id}</span>
              {onUndo ? (
                <Button kind="quiet" small label={`Undo ${l.id}`} onClick={() => onUndo(l.pr)}>
                  Undo
                </Button>
              ) : null}
            </Inline>
          ))}
        </Inline>
      ),
    });
  }
  if (day.sentBack.length > 0) {
    rows.push({ label: `Sent back · ${day.sentBack.length}`, body: day.sentBack.map((s) => `${s.id}: ${s.reason}`).join("; ") });
  }
  if (day.experiment) {
    rows.push({
      label: "Trial",
      body: (
        <Inline gap={2}>
          <span>
            {day.experiment.name}: {day.experiment.text}
          </span>
          <Button kind="quiet" small onClick={onTrials}>
            Open trials
          </Button>
        </Inline>
      ),
    });
  }
  if (rows.length === 0) {
    return null;
  }
  return (
    <Section title={sinceLabel ? `Since ${sinceLabel}` : "Recently"}>
      <Card>
        <dl className="yb-since">
          {rows.map((r) => (
            <div key={r.label}>
              <dt>{r.label}</dt>
              <dd>{r.body}</dd>
            </div>
          ))}
        </dl>
      </Card>
    </Section>
  );
}

function Plans({ day }: { day: Day }) {
  if (day.plans.length === 0) {
    return null;
  }
  return (
    <Section title="Plans and limits">
      <div className="yb-plans">
        {day.plans.map((p) => (
          <Card key={p.id}>
            <Inline gap={2}>
              <strong>{p.name}</strong>
              {p.resetsAt ? <Muted>5-hour window resets {hhmm(p.resetsAt)}</Muted> : null}
            </Inline>
            <Gauge label="5-hour window" percent={p.pct} />
            <Gauge label="This week" percent={p.weekPct} />
          </Card>
        ))}
      </div>
    </Section>
  );
}

export function Briefing(p: BriefingProps) {
  const { day, needs, sinceLabel } = p;
  const [allNeeds, setAllNeeds] = useState(false);
  const [allOff, setAllOff] = useState(false);
  const [allQueue, setAllQueue] = useState(false);
  const counts = dayCounts(day, needs);
  const head = headline(counts);
  const asks = openNeeds(needs);
  const ranked = rankWarnings(day.warnings);
  const moving = movingRuns(day);
  const shared = sharedSlotNames(moving);
  const rows: Row[] = moving.slice(0, RUNS_SHOWN).map((r) => {
    const ws = runWarnings(day, r);
    return { ...r, stuck: ws.some((w) => w.kind === "stuck"), warningsShown: ws, sharedSlot: shared.has(slotText(r)) };
  });
  const rowTone = (r: Row) => {
    if (r.warningsShown.some((w) => w.severity === "bad")) {
      return "bad" as const;
    }
    return r.warningsShown.length > 0 ? ("warn" as const) : undefined;
  };
  return (
    <Page>
      <Stack gap={4}>
        <Headline tone={head.tone}>{head.text}</Headline>
        <Facts items={dayFacts(counts, sinceLabel).map((f) => ({ ...f, value: f.value ?? <Unknown why={`${f.label} not reported`} /> }))} />
      </Stack>
      {asks.length > 0 ? (
        <Section title="Needs you" count={counts.needs} tone="bad">
          {(allNeeds ? asks : asks.slice(0, NEEDS_SHOWN)).map((q) => (
            <NeedCard key={q.id} q={q} run={day.runs.find((r) => r.id === q.run)} now={day.now} onAnswer={p.onAnswer} onOpen={p.onOpen} />
          ))}
          <More hidden={asks.length - NEEDS_SHOWN} open={allNeeds} toggle={() => setAllNeeds(!allNeeds)} what="questions" />
        </Section>
      ) : null}
      {ranked.length > 0 ? (
        <Section title="Looks off" count={ranked.length} tone="warn" note="Worst first. Say whether each is expected, or act on it.">
          <Table
            caption="Things that look off"
            columns={offColumns(day.now, p)}
            rows={allOff ? ranked : ranked.slice(0, OFF_SHOWN)}
            rowKey={(r) => r.w.id}
            rowTone={(r) => (r.w.severity === "bad" ? "bad" : "warn")}
          />
          <More hidden={ranked.length - OFF_SHOWN} open={allOff} toggle={() => setAllOff(!allOff)} what="quieter" />
        </Section>
      ) : null}
      <Section
        title="Runs"
        count={moving.length}
        action={
          moving.length > RUNS_SHOWN ? (
            <Button kind="quiet" small onClick={p.onFloor}>
              All {moving.length} on the floor
            </Button>
          ) : undefined
        }
      >
        <Table
          caption="Runs in progress"
          columns={runColumns()}
          rows={rows}
          rowKey={(r) => r.id}
          rowTone={rowTone}
          onOpen={(r) => p.onOpen(r.id)}
          empty="No runs in progress."
        />
      </Section>
      {day.queue.length > 0 ? (
        <Section title="Next up" count={day.queue.length}>
          <Table
            caption="Queued tickets"
            columns={QUEUE_COLUMNS}
            rows={allQueue ? day.queue : day.queue.slice(0, QUEUE_SHOWN)}
            rowKey={(c) => c.id}
          />
          <More hidden={day.queue.length - QUEUE_SHOWN} open={allQueue} toggle={() => setAllQueue(!allQueue)} what="queued" />
        </Section>
      ) : null}
      <Since day={day} sinceLabel={sinceLabel} onUndo={p.onUndo} onTrials={p.onTrials} />
      <Plans day={day} />
    </Page>
  );
}
