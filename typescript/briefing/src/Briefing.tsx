import type { HoldQuestion } from "@shelf/ui-contract";
import { fmtDur, fmtFresh, fmtUsd, type RunLine, rankWarnings, type Warning, type WarningAction } from "@shelf/ui-contract/briefing";
import { Against } from "@shelf/ui-kit/Against";
import { Button, ShowMore } from "@shelf/ui-kit/Button";
import { Card } from "@shelf/ui-kit/Card";
import { Confirm } from "@shelf/ui-kit/Confirm";
import { Facts, Fields } from "@shelf/ui-kit/Facts";
import { Gauge } from "@shelf/ui-kit/Gauge";
import { Hint } from "@shelf/ui-kit/Hint";
import { Peek } from "@shelf/ui-kit/Peek";
import { Section } from "@shelf/ui-kit/Section";
import { Grid, Inline, Page, Stack } from "@shelf/ui-kit/Stack";
import { Badge, Status, Unknown } from "@shelf/ui-kit/Status";
import { STEP_SAID, Steps } from "@shelf/ui-kit/Steps";
import { type Column, Table } from "@shelf/ui-kit/Table";
import { Code, Headline, Text } from "@shelf/ui-kit/Text";
import { TextAnswer } from "@shelf/ui-kit/TextAnswer";
import { type ReactNode, useEffect, useState } from "react";
import type { Day } from "./fixture";
import {
  actionLabel,
  actionNeedsConfirm,
  currentStep,
  dayCounts,
  dayFacts,
  headline,
  mostlyKnown,
  movingRuns,
  needIsLate,
  openNeeds,
  reviewRuns,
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
  when,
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

interface Asking {
  title: string;
  body: string;
  confirm: string;
  run: () => void;
}

const NEEDS_SHOWN = 5;
const OFF_SHOWN = 3;
const RUNS_SHOWN = 8;
const QUEUE_SHOWN = 5;
const PENDING_MS = 4000;
const NEED_KIND: Record<string, string> = { gate: "Gate", question: "Question" };

function Prose({ text }: { text: string }) {
  const pieces = text.split("`");
  const balanced = pieces.length % 2 === 1;
  let at = 0;
  const parts = pieces.map((part, i) => {
    const piece = { at, part, code: balanced && i % 2 === 1 };
    at += part.length + 1;
    return piece;
  });
  if (!balanced) {
    return text;
  }
  return parts.map((p) => (p.code ? <Code key={p.at}>{p.part}</Code> : p.part));
}

type NeedProps = { q: HoldQuestion; run: RunLine | undefined; now: number; pending: boolean } & Pick<BriefingProps, "onAnswer" | "onOpen">;

function NeedHead({ q, run, now }: Pick<NeedProps, "q" | "run" | "now">) {
  const open = q.answer === undefined;
  const step = run ? stepText(run) : "";
  const about = [run?.ticket.title, run?.ticket.id ?? q.run, step ? `in ${step}` : ""].filter(Boolean).join(" · ");
  return (
    <Inline gap={2} nowrap>
      <Badge>{NEED_KIND[q.kind ?? "question"] ?? "Question"}</Badge>
      <Text tone="muted" lines={1} title={about}>
        {about}
      </Text>
      {q.since === undefined ? null : (
        <Badge tone={open && needIsLate(q, now) ? "bad" : "neutral"}>waiting {fmtDur(Math.max(0, now - q.since))}</Badge>
      )}
    </Inline>
  );
}

function NeedAnswers({ q, pending, onAnswer, onOpen }: Pick<NeedProps, "q" | "pending" | "onAnswer" | "onOpen">) {
  if (q.answer !== undefined) {
    return (
      <Text tone="muted" dir="auto">
        You answered: {q.answer}
      </Text>
    );
  }
  return (
    <Inline gap={2}>
      {[...new Set(q.options)].map((o) => (
        <Button key={o} pending={pending} dir="auto" onClick={() => onAnswer(q, o)}>
          {o}
        </Button>
      ))}
      <TextAnswer
        label={`Another answer for ${q.run}`}
        placeholder="Or write another answer"
        send="Send"
        pending={pending}
        onSend={(a) => onAnswer(q, a)}
      />
      <Button kind="quiet" onClick={() => onOpen(q.run)}>
        Open the run
      </Button>
    </Inline>
  );
}

function needTone(q: HoldQuestion, now: number): "bad" | "info" | undefined {
  if (q.answer !== undefined) {
    return undefined;
  }
  return needIsLate(q, now) ? "bad" : "info";
}

function NeedCard(p: NeedProps) {
  return (
    <Card tone={needTone(p.q, p.now)}>
      <NeedHead q={p.q} run={p.run} now={p.now} />
      <Text as="p" size="lead" strong dir="auto">
        <Prose text={p.q.prompt} />
      </Text>
      <NeedAnswers q={p.q} pending={p.pending} onAnswer={p.onAnswer} onOpen={p.onOpen} />
    </Card>
  );
}

function ReviewCard({ run, onOpen }: { run: RunLine; onOpen: BriefingProps["onOpen"] }) {
  return (
    <Card tone="info">
      <Inline gap={2} nowrap>
        <Badge>Review</Badge>
        <Text tone="muted" lines={1} title={run.ticket.id}>
          {run.ticket.id}
        </Text>
      </Inline>
      <Text as="p" size="lead" strong>
        {run.ticket.title} is ready for your review.
      </Text>
      <Inline gap={2}>
        <Button onClick={() => onOpen(run.id)}>Open the review</Button>
      </Inline>
    </Card>
  );
}

type Row = RunLine & { now: number; stuck: boolean; warningsShown: Warning[]; sharedSlot: boolean };

function Value({ n, format, usual, what }: { n: number | null; format: (n: number) => string; usual?: number | undefined; what: string }) {
  if (n === null) {
    return <Unknown why={`${what} not reported`} />;
  }
  return (
    <Stack gap={0}>
      <Text num>{format(n)}</Text>
      {usual ? (
        <Text num size="caption" tone="muted">
          usually {format(usual)}
        </Text>
      ) : null}
    </Stack>
  );
}

const STEP_COLUMNS: Column<StepRow>[] = [
  { id: "step", header: "Step", cell: (s) => s.label },
  { id: "state", header: "State", cell: (s) => STEP_SAID[s.state] },
  { id: "tries", header: "Attempts", align: "end", cell: (s) => (s.used ? s.attempts : "") },
  {
    id: "time",
    header: "Active time",
    align: "end",
    cell: (s) => (s.used ? <Value n={s.activeSec} format={fmtDur} usual={s.usualSec} what="Time" /> : ""),
  },
  {
    id: "tokens",
    header: "Fresh tokens",
    align: "end",
    cell: (s) => (s.used ? <Value n={s.freshTokens} format={fmtFresh} usual={s.usualTokens} what="Tokens" /> : ""),
  },
];

const toneOf = (w: Warning) => (w.severity === "bad" ? "bad" : "warn");

function Where({ run }: { run: Row }) {
  const status = runStatus(run, run.stuck);
  const steps = runSteps(run, run.stuck);
  const step = currentStep(run, steps);
  const flags = run.warningsShown.filter((w) => warningLabel(w) !== status.label);
  const started = run.startedAt ? ` · started ${when(run.startedAt, run.now)}` : "";
  return (
    <Stack gap={1}>
      <Inline gap={2}>
        <Status tone={status.tone}>{status.label}</Status>
        {flags.map((w) => (
          <Badge key={w.id} tone={toneOf(w)}>
            {warningLabel(w)}
          </Badge>
        ))}
      </Inline>
      <Peek
        title={`${run.workflow.name}, version ${run.workflow.version}${started}`}
        content={
          <>
            <Table
              caption={`Steps of ${run.ticket.id}`}
              columns={STEP_COLUMNS}
              rows={stepRows(run, run.stuck)}
              rowKey={(s) => s.id}
              dense
            />
            {run.warningsShown.map((w) => (
              <Text key={w.id} size="caption" tone="muted">
                {w.text}
              </Text>
            ))}
          </>
        }
      >
        <Steps steps={steps} />
        {step ? (
          <Text size="caption" tone="muted">
            {step}
          </Text>
        ) : null}
      </Peek>
    </Stack>
  );
}

function RunName({ run }: { run: Row }) {
  const w = run.workflow;
  const how = w.isDefault ? "" : ` · ${w.name} v${w.version}${w.experiment ? `, trial ${w.experiment.name}` : ""}`;
  return (
    <Stack gap={1}>
      <Text strong lines={2} title={run.ticket.title}>
        {run.ticket.title}
      </Text>
      <Text tone="muted" size="caption" lines={1} title={`${run.ticket.id}${how}`}>
        {run.ticket.id}
        {how}
      </Text>
    </Stack>
  );
}

function Slot({ run }: { run: Row }) {
  return (
    <Stack gap={1}>
      {slotText(run) ? (
        <Text lines={1} title={slotText(run)}>
          {slotText(run)}
        </Text>
      ) : (
        <Unknown why="No slot yet" />
      )}
      {run.sharedSlot ? (
        <Hint about="Another run shows a slot with this name. Feature subtasks and tickets have separate pools, so these may be two different slots.">
          <Badge tone="warn">name used twice</Badge>
        </Hint>
      ) : null}
      {run.mode === "fresh" ? (
        <Text size="caption" tone="muted">
          fresh sandbox
        </Text>
      ) : null}
    </Stack>
  );
}

const RUN_COLUMNS: Column<Row>[] = [
  { id: "run", header: "Run", opens: true, cell: (r) => <RunName run={r} /> },
  {
    id: "where",
    header: "Where it is",
    about: "The state of the run and the step it is on. Hover the steps for each one's time and tokens.",
    width: "280px",
    cell: (r) => <Where run={r} />,
  },
  {
    id: "slot",
    header: "Slot",
    about: "The prepared working folder the run uses, as pool / slot. A fresh sandbox is built for one run and thrown away.",
    width: "140px",
    cell: (r) => <Slot run={r} />,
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
    about:
      "Tokens that were neither read from the model's cache nor written to it. The bar is full at twice what this workflow usually takes, and the mark is the usual amount.",
    align: "end",
    width: "190px",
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
    showWhen: (rows) => mostlyKnown(rows.map((r) => r.costUsd)),
    align: "end",
    width: "80px",
    extra: true,
    cell: (r) => (r.costUsd === null ? <Unknown why="Cost not reported" /> : <Text num>{fmtUsd(r.costUsd)}</Text>),
  },
];

interface OffRow {
  w: Warning;
  more: number;
}

interface OffContext extends Pick<BriefingProps, "onOpen" | "onWarning"> {
  now: number;
  ask: (a: Asking) => void;
}

function OffActions({ w, c }: { w: Warning; c: OffContext }) {
  const run = w.run ?? w.runs?.[0];
  const action = w.actions[0];
  const act = (a: WarningAction) => {
    if (!actionNeedsConfirm(a)) {
      c.onWarning(w, "real", a);
      return;
    }
    c.ask({ title: `${actionLabel(a)}?`, body: w.text, confirm: actionLabel(a), run: () => c.onWarning(w, "real", a) });
  };
  return (
    <Inline gap={2} justify="end">
      {run ? (
        <Button kind="quiet" small onClick={() => c.onOpen(run, { warning: w.id, stage: w.stage })}>
          Open evidence
        </Button>
      ) : null}
      <Button small onClick={() => c.onWarning(w, "expected")}>
        {w.kind === "stuck" ? "Keep waiting" : "Mark as expected"}
      </Button>
      {action ? (
        <Button small onClick={() => act(action)}>
          {actionLabel(action)}
        </Button>
      ) : null}
    </Inline>
  );
}

function offColumns(c: OffContext): Column<OffRow>[] {
  return [
    {
      id: "what",
      header: "What looks off",
      cell: ({ w, more }) => (
        <Stack gap={1}>
          <Text>{w.text}</Text>
          <Inline gap={2}>
            <Badge tone={toneOf(w)}>{warningLabel(w)}</Badge>
            {more ? (
              <Text size="caption" tone="muted">
                and {more} more on this run
              </Text>
            ) : null}
          </Inline>
        </Stack>
      ),
    },
    {
      id: "against",
      header: "Against usual",
      about: "The measured value, and how many times the usual value it is. The bar is full at twice the usual.",
      align: "end",
      width: "190px",
      cell: ({ w }) =>
        w.value === undefined ? (
          ""
        ) : (
          <Against label={warningLabel(w)} value={w.value} usual={w.usual} high={w.p90} format={warningFormat(w)} />
        ),
    },
    {
      id: "for",
      header: "Looking off for",
      about: "How long ago this was first noticed",
      align: "end",
      width: "120px",
      cell: ({ w }) => <Text num>{fmtDur(Math.max(0, c.now - w.since))}</Text>,
    },
    {
      id: "act",
      header: "Your call",
      about: "Mark it as expected to stop the warning, or act on the run. Stopping and holding ask you to confirm first.",
      align: "end",
      width: "370px",
      cell: ({ w }) => <OffActions w={w} c={c} />,
    },
  ];
}

type Queued = Day["queue"][number];
const QUEUE_COLUMNS: Column<Queued>[] = [
  {
    id: "id",
    header: "Ticket",
    width: "200px",
    cell: (q) => (
      <Text lines={1} title={q.id}>
        {q.id}
      </Text>
    ),
  },
  {
    id: "title",
    header: "Title",
    cell: (q) => (
      <Text lines={1} title={q.title}>
        {q.title}
      </Text>
    ),
  },
  {
    id: "waits",
    header: "Waits for",
    about: "What has to happen before this ticket can start",
    width: "200px",
    cell: (q) => (
      <Text lines={1} title={q.waitsOn}>
        {q.waitsOn}
      </Text>
    ),
  },
];

type SinceProps = Pick<BriefingProps, "day" | "sinceLabel" | "onUndo" | "onTrials"> & { ask: (a: Asking) => void };

function Landed({ day, onUndo, ask }: Pick<SinceProps, "day" | "onUndo" | "ask">) {
  return (
    <Inline gap={3}>
      {day.landed.map((l) => (
        <Inline key={l.pr} gap={1}>
          <span>{l.id}</span>
          {onUndo ? (
            <Button
              kind="quiet"
              small
              aria-label={`Revert ${l.id}`}
              onClick={() =>
                ask({
                  title: `Revert ${l.id}?`,
                  body: `This opens a change that takes pull request ${l.pr} back out of the main branch.`,
                  confirm: "Revert",
                  run: () => onUndo(l.pr),
                })
              }
            >
              Revert
            </Button>
          ) : null}
        </Inline>
      ))}
    </Inline>
  );
}

function Since({ day, sinceLabel, onUndo, onTrials, ask }: SinceProps) {
  const rows: { id: string; label: string; value: ReactNode }[] = [];
  if (day.landed.length > 0) {
    rows.push({ id: "landed", label: `Landed · ${day.landed.length}`, value: <Landed day={day} onUndo={onUndo} ask={ask} /> });
  }
  if (day.sentBack.length > 0) {
    rows.push({
      id: "back",
      label: `Sent back · ${day.sentBack.length}`,
      value: day.sentBack.map((s) => `${s.id}: ${s.reason}`).join("; "),
    });
  }
  if (day.experiment) {
    rows.push({
      id: "trial",
      label: "Trial",
      value: (
        <Inline gap={2}>
          <span>
            {day.experiment.name}: {day.experiment.text}
          </span>
          {onTrials ? (
            <Button kind="quiet" small onClick={onTrials}>
              Open trials
            </Button>
          ) : null}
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
        <Fields items={rows} />
      </Card>
    </Section>
  );
}

function Plans({ day }: { day: Day }) {
  if (day.plans.length === 0) {
    return null;
  }
  return (
    <Section title="Plans and limits" note="How much of each plan's allowance is used">
      <Grid min="300px" max="440px">
        {day.plans.map((p) => (
          <Card key={p.id}>
            <Inline gap={2} align="baseline">
              <Text strong>{p.name}</Text>
              {p.resetsAt ? (
                <Text size="caption" tone="muted">
                  5-hour window resets {when(p.resetsAt, day.now)}
                </Text>
              ) : null}
            </Inline>
            <Gauge label="5-hour window" percent={p.pct} />
            <Gauge label="This week" percent={p.weekPct} />
          </Card>
        ))}
      </Grid>
    </Section>
  );
}

function usePending(needs: HoldQuestion[], onAnswer: BriefingProps["onAnswer"]) {
  const [sent, setSent] = useState<Record<string, number>>({});
  useEffect(() => {
    const ids = Object.keys(sent);
    if (ids.length === 0) {
      return;
    }
    const timer = setTimeout(() => setSent({}), PENDING_MS);
    return () => clearTimeout(timer);
  }, [sent]);
  const answer = (q: HoldQuestion, text: string) => {
    setSent((s) => ({ ...s, [q.id]: 1 }));
    onAnswer(q, text);
  };
  const pending = (q: HoldQuestion) => sent[q.id] !== undefined && needs.some((n) => n.id === q.id && n.answer === undefined);
  return { answer, pending };
}

function rowsOf(day: Day): { moving: RunLine[]; rows: Row[] } {
  const moving = movingRuns(day);
  const shared = sharedSlotNames(moving);
  const rows = moving.map((r) => {
    const ws = runWarnings(day, r);
    return { ...r, now: day.now, stuck: ws.some((w) => w.kind === "stuck"), warningsShown: ws, sharedSlot: shared.has(slotText(r)) };
  });
  return { moving, rows };
}

function rowTone(r: Row) {
  if (r.warningsShown.some((w) => w.severity === "bad") || r.position.stop === "failed") {
    return "bad" as const;
  }
  return r.warningsShown.length > 0 ? ("warn" as const) : undefined;
}

type NeedsProps = Pick<BriefingProps, "day" | "onOpen"> & { asks: HoldQuestion[]; reviews: RunLine[]; count: number } & ReturnType<
    typeof usePending
  >;

function Needs({ day, asks, reviews, count, answer, pending, onOpen }: NeedsProps) {
  const [all, setAll] = useState(false);
  if (asks.length + reviews.length === 0) {
    return null;
  }
  return (
    <Section title="Needs you" count={count} tone="bad">
      {(all ? asks : asks.slice(0, NEEDS_SHOWN)).map((q) => (
        <NeedCard
          key={q.id}
          q={q}
          run={day.runs.find((r) => r.id === q.run)}
          now={day.now}
          pending={pending(q)}
          onAnswer={answer}
          onOpen={onOpen}
        />
      ))}
      <ShowMore hidden={asks.length - NEEDS_SHOWN} open={all} onToggle={() => setAll(!all)} what="questions" />
      {reviews.map((r) => (
        <ReviewCard key={r.id} run={r} onOpen={onOpen} />
      ))}
    </Section>
  );
}

function LooksOff({ c, warnings }: { c: OffContext; warnings: OffRow[] }) {
  const [all, setAll] = useState(false);
  if (warnings.length === 0) {
    return null;
  }
  return (
    <Section title="Looks off" count={warnings.length} tone="warn" note="Worst first. Red needs a look now, amber can wait.">
      <Table
        caption="Things that look off"
        columns={offColumns(c)}
        rows={warnings}
        limit={all ? undefined : OFF_SHOWN}
        rowKey={(r) => r.w.id}
        rowTone={(r) => toneOf(r.w)}
      />
      <ShowMore hidden={warnings.length - OFF_SHOWN} open={all} onToggle={() => setAll(!all)} what="less serious" />
    </Section>
  );
}

function Queue({ day }: { day: Day }) {
  const [all, setAll] = useState(false);
  if (day.queue.length === 0) {
    return null;
  }
  return (
    <Section title="Queued" count={day.queue.length}>
      <Table caption="Queued tickets" columns={QUEUE_COLUMNS} rows={day.queue} limit={all ? undefined : QUEUE_SHOWN} rowKey={(q) => q.id} />
      <ShowMore hidden={day.queue.length - QUEUE_SHOWN} open={all} onToggle={() => setAll(!all)} what="queued" />
    </Section>
  );
}

export function Briefing(p: BriefingProps) {
  const { day, needs } = p;
  const [asking, setAsking] = useState<Asking | null>(null);
  const answers = usePending(needs, p.onAnswer);
  const counts = dayCounts(day, needs);
  const reviews = reviewRuns(day);
  const { moving, rows } = rowsOf(day);
  const floor = p.onFloor;
  return (
    <Page>
      <Stack gap={4}>
        <Headline>{headline(counts, reviews.length)}</Headline>
        <Facts items={dayFacts(counts).map((f) => ({ ...f, value: f.value ?? <Unknown why={`${f.label} not reported`} /> }))} />
      </Stack>
      <Needs day={day} asks={openNeeds(needs)} reviews={reviews} count={counts.needs + reviews.length} onOpen={p.onOpen} {...answers} />
      <LooksOff c={{ now: day.now, ask: setAsking, onOpen: p.onOpen, onWarning: p.onWarning }} warnings={rankWarnings(day.warnings)} />
      <Section
        title="Runs"
        count={moving.length}
        action={
          floor && moving.length > RUNS_SHOWN ? (
            <Button kind="quiet" small onClick={floor}>
              All {moving.length} on the floor
            </Button>
          ) : undefined
        }
      >
        <Table
          caption="Runs in progress"
          columns={RUN_COLUMNS}
          rows={rows}
          limit={RUNS_SHOWN}
          rowKey={(r) => r.id}
          rowTone={rowTone}
          onOpen={(r) => p.onOpen(r.id)}
          openLabel={(r) => `Open the run ${r.ticket.title}`}
          empty="No runs in progress."
        />
      </Section>
      <Queue day={day} />
      <Since day={day} sinceLabel={p.sinceLabel} onUndo={p.onUndo} onTrials={p.onTrials} ask={setAsking} />
      <Plans day={day} />
      <Confirm
        open={asking !== null}
        title={asking?.title ?? ""}
        confirm={asking?.confirm ?? ""}
        onConfirm={() => asking?.run()}
        onClose={() => setAsking(null)}
      >
        {asking?.body}
      </Confirm>
    </Page>
  );
}
