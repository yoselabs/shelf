import type { HoldQuestion } from "@shelf/ui-contract";
import type { RunLine, Warning, WarningAction } from "@shelf/ui-contract/briefing";
import type { FeatureNeed } from "@shelf/ui-contract/feature";
import { Button } from "@shelf/ui-kit/Button";
import { Card } from "@shelf/ui-kit/Card";
import { Confirm } from "@shelf/ui-kit/Confirm";
import { Details } from "@shelf/ui-kit/Details";
import { Fields } from "@shelf/ui-kit/Facts";
import { Item, Items } from "@shelf/ui-kit/Item";
import { Section } from "@shelf/ui-kit/Section";
import { Inline, Page, Split, Stack } from "@shelf/ui-kit/Stack";
import { Badge } from "@shelf/ui-kit/Status";
import { Headline, Text } from "@shelf/ui-kit/Text";
import { Concern, ConcernLine } from "@shelf/ui-work/Concern";
import { Limits, planWarnings, WholeLimit } from "@shelf/ui-work/Limits";
import { limitsSaid } from "@shelf/ui-work/limits";
import { Prose, Question } from "@shelf/ui-work/Question";
import { Receipt, type ReceiptState, type Reply, useReceipts } from "@shelf/ui-work/Receipt";
import { RunDetail } from "@shelf/ui-work/RunDetail";
import { Term } from "@shelf/ui-work/Term";
import { RETRY_SAID, stopSaid, timeSaid, when } from "@shelf/ui-work/words";
import { useState } from "react";
import type { Day } from "./fixture";
import {
  askedSaid,
  type Home,
  home,
  isStuck,
  type Kept,
  type LookItem,
  needIsLate,
  nextUp,
  type TurnItem,
  type WorkingItem,
  waited,
} from "./model";

export interface BriefingProps {
  day: Day;
  needs: HoldQuestion[];
  sinceLabel?: string | undefined;
  freeText?: boolean | undefined;
  onOpen(runId: string, focus?: { warning?: string | undefined; stage?: string | undefined }): void;
  onWarning(w: Warning, verdict: "expected" | "real", action?: WarningAction): Reply;
  onAnswer(q: HoldQuestion, answer: string): Reply;
  onRetry?: ((runId: string) => Reply) | undefined;
  onUndo?: ((pr: number) => void) | undefined;
  onTrials?: (() => void) | undefined;
  features?: FeatureNeed[] | undefined;
  onFeature?: ((id: string) => void) | undefined;
}

interface Asking {
  title: string;
  body: string;
  confirm: string;
  run: () => void;
}

interface Shared {
  day: Day;
  p: BriefingProps;
  receipts: Record<string, ReceiptState>;
  track: (key: string, reply: Reply) => void;
  ask: (a: Asking) => void;
  keep: (q: HoldQuestion, answer: string) => void;
}

function warningsOf(day: Day, ids: string[]): Warning[] {
  return day.warnings.filter((w) => ids.includes(w.id));
}

function concernActions(s: Shared, run: RunLine, ids: string[]) {
  const key = `concern:${run.id}`;
  const ws = warningsOf(s.day, ids);
  const stopper = ws.find((w) => w.actions.includes("stop"));
  const onLeave = () => {
    for (const w of ws) {
      s.track(key, s.p.onWarning(w, "expected"));
    }
  };
  const onStop = stopper
    ? () =>
        s.ask({
          title: `Stop "${run.ticket.title}"?`,
          body: stopSaid(run),
          confirm: "Stop the run",
          run: () => s.track(key, s.p.onWarning(stopper, "real", "stop")),
        })
    : undefined;
  return { receipt: s.receipts[key], onLeave, onStop };
}

function AboutRun({ s, run }: { s: Shared; run: RunLine }) {
  return (
    <Details summary="About this run">
      <RunDetail run={run} stuck={isStuck(s.day, run)} now={s.day.now} plans={s.day.plans} onOpen={s.p.onOpen} />
    </Details>
  );
}

function QuestionItem({ s, t, open }: { s: Shared; t: Extract<TurnItem, { kind: "question" }>; open: boolean }) {
  const { q, run } = t;
  const key = `answer:${q.id}`;
  const line = [run?.ticket.title ?? q.run, waited(q, s.day.now)].filter(Boolean).join(" · ");
  const late = q.answer === undefined && needIsLate(q, s.day.now);
  const send = (a: string) => {
    s.keep(q, a);
    s.track(key, s.p.onAnswer(q, a));
  };
  return (
    <Item title={<Prose text={q.prompt} />} line={line} tone={late ? "bad" : "info"} open={open}>
      {t.concern ? <ConcernLine concern={t.concern} /> : null}
      <Question q={q} receipt={s.receipts[key]} freeText={s.p.freeText} asked={run ? askedSaid(run) : undefined} onSend={send} />
      {run ? <AboutRun s={s} run={run} /> : null}
    </Item>
  );
}

function AnsweredItem({ s, t }: { s: Shared; t: Extract<TurnItem, { kind: "answered" }> }) {
  return (
    <Item
      title={<Prose text={t.q.prompt} />}
      line={`You answered: ${t.answer}`}
      aside={<Receipt receipt={s.receipts[`answer:${t.q.id}`]} what="your answer" />}
    >
      <Text tone="muted">The run continues when the factory takes the answer.</Text>
      <AboutRun s={s} run={t.run} />
    </Item>
  );
}

function ReviewItem({ s, t, open }: { s: Shared; t: Extract<TurnItem, { kind: "review" }>; open: boolean }) {
  return (
    <Item title={t.run.ticket.title} line="Finished and waiting for your review" tone="info" open={open}>
      {t.concern ? <ConcernLine concern={t.concern} /> : null}
      <Inline gap={2}>
        <Button kind="primary" onClick={() => s.p.onOpen(t.run.id)}>
          Review the change
        </Button>
      </Inline>
      <AboutRun s={s} run={t.run} />
    </Item>
  );
}

function FailedItem({ s, t, open }: { s: Shared; t: Extract<TurnItem, { kind: "failed" }>; open: boolean }) {
  const retry = s.p.onRetry;
  const key = `retry:${t.runId}`;
  const busy = s.receipts[key]?.state === "sending" || s.receipts[key]?.state === "sent";
  return (
    <Item title={t.title} line={t.reason} aside={<Badge tone="bad">Failed</Badge>} tone="bad" open={open}>
      {t.concern ? <ConcernLine concern={t.concern} /> : null}
      <Inline gap={2}>
        {retry ? (
          <Button pending={busy} onClick={() => s.track(key, retry(t.runId))}>
            Run it again
          </Button>
        ) : null}
        <Button kind="quiet" onClick={() => s.p.onOpen(t.runId)}>
          Open the run
        </Button>
        <Receipt receipt={s.receipts[key]} what="run again" />
      </Inline>
      {retry ? (
        <Text tone="muted" size="caption">
          {RETRY_SAID}
        </Text>
      ) : null}
      {t.run ? <AboutRun s={s} run={t.run} /> : null}
    </Item>
  );
}

function TurnOne({ s, t, open }: { s: Shared; t: TurnItem; open: boolean }) {
  if (t.kind === "question") {
    return <QuestionItem s={s} t={t} open={open} />;
  }
  if (t.kind === "answered") {
    return <AnsweredItem s={s} t={t} />;
  }
  return t.kind === "review" ? <ReviewItem s={s} t={t} open={open} /> : <FailedItem s={s} t={t} open={open} />;
}

function FeatureItem({ s, f }: { s: Shared; f: FeatureNeed }) {
  return (
    <Item
      title={`Feature: ${f.title}`}
      line={f.line}
      tone="info"
      aside={
        <Button kind="primary" small onClick={() => s.p.onFeature?.(f.id)}>
          {f.press}
        </Button>
      }
    />
  );
}

function Turn({ s, items }: { s: Shared; items: TurnItem[] }) {
  const features = s.p.features ?? [];
  if (items.length + features.length === 0) {
    return null;
  }
  const count = features.length + items.filter((t) => t.kind !== "answered").length;
  return (
    <Section title={<Term word="your turn">Your turn</Term>} count={count} tone="bad">
      <Items label="Waiting for you">
        {features.map((f) => (
          <FeatureItem key={`feature:${f.id}`} s={s} f={f} />
        ))}
        {items.map((t) => (
          <TurnOne key={`${t.kind}:${t.id}`} s={s} t={t} open={items.length === 1} />
        ))}
      </Items>
    </Section>
  );
}

function Look({ s, items }: { s: Shared; items: LookItem[] }) {
  if (items.length === 0) {
    return null;
  }
  return (
    <Section title={<Term word="worth a look">Worth a look</Term>} count={items.length} tone="warn">
      <Items label="Runs worth a look">
        {items.map((l) => (
          <Item
            key={l.run.id}
            title={l.run.ticket.title}
            line={<ConcernLine concern={l.concern} />}
            aside={timeSaid(l.run)}
            tone={l.concern.tone}
          >
            <Concern concern={l.concern} {...concernActions(s, l.run, l.concern.ids)} />
            <RunDetail run={l.run} stuck={l.stuck} now={s.day.now} plans={s.day.plans} onOpen={s.p.onOpen} />
          </Item>
        ))}
      </Items>
    </Section>
  );
}

function Queue({ day }: { day: Day }) {
  const queue = nextUp(day);
  const n = queue.length;
  if (n === 0) {
    return null;
  }
  return (
    <Item title={`${n} ${n === 1 ? "task is" : "tasks are"} next`} line={queue.map((q) => q.title).join(", ")}>
      <Fields items={queue.map((q) => ({ id: q.id, label: q.id, value: `${q.title} · waits for ${q.waitsOn}` }))} />
    </Item>
  );
}

function Working({ s, items }: { s: Shared; items: WorkingItem[] }) {
  if (items.length + s.day.queue.length === 0) {
    return null;
  }
  return (
    <Section title="Working" count={items.length}>
      <Items label="Runs working normally">
        {items.map((w) => (
          <Item
            key={w.run.id}
            title={w.run.ticket.title}
            line={w.left ? `${w.line} · you left it running despite a warning` : w.line}
            aside={timeSaid(w.run)}
          >
            {w.left ? <Concern concern={w.left} left {...concernActions(s, w.run, w.left.ids)} onLeave={undefined} /> : null}
            <RunDetail run={w.run} stuck={false} now={s.day.now} plans={s.day.plans} onOpen={s.p.onOpen} />
          </Item>
        ))}
        <Queue day={s.day} />
      </Items>
    </Section>
  );
}

function HideWarning({ s, w }: { s: Shared; w: Warning }) {
  return (
    <Inline gap={2}>
      <Button small onClick={() => s.track(`wide:${w.id}`, s.p.onWarning(w, "expected"))}>
        Hide this warning
      </Button>
      <Receipt receipt={s.receipts[`wide:${w.id}`]} what="hidden" />
    </Inline>
  );
}

function Wide({ s, warnings }: { s: Shared; warnings: Warning[] }) {
  if (warnings.length === 0) {
    return null;
  }
  return (
    <Section title="Across the factory" level={3}>
      {warnings.map((w) => (
        <Card key={w.id} tone={w.severity === "bad" ? "bad" : "warn"}>
          <Text>{w.text}</Text>
          <HideWarning s={s} w={w} />
        </Card>
      ))}
    </Section>
  );
}

function Finished({ s }: { s: Shared }) {
  const { day, p } = s;
  const undo = p.onUndo;
  if (day.landed.length + day.sentBack.length === 0 && !day.experiment) {
    return null;
  }
  return (
    <Section title="Finished" level={3} note={p.sinceLabel ? `since ${p.sinceLabel}` : undefined}>
      <Items label="Finished work">
        {day.landed.map((l) => (
          <Item key={l.pr} title={l.id} line={`Merged ${when(l.at, day.now)}`}>
            <Text tone="muted">Pull request {l.pr}.</Text>
            {undo ? (
              <div>
                <Button
                  small
                  onClick={() =>
                    s.ask({
                      title: `Undo ${l.id}?`,
                      body: `This opens a new change that takes pull request ${l.pr} back out of the main branch. Nothing is removed until that change is merged.`,
                      confirm: "Undo this change",
                      run: () => undo(l.pr),
                    })
                  }
                >
                  Undo this change…
                </Button>
              </div>
            ) : null}
          </Item>
        ))}
        {day.sentBack.map((b) => (
          <Item key={b.pr} title={b.id} line={`Sent back: ${b.reason}`}>
            <Text tone="muted">Pull request {b.pr} was not merged. The factory works on it again.</Text>
          </Item>
        ))}
      </Items>
      {day.experiment ? (
        <Card>
          <Text>
            Trial {day.experiment.name}: {day.experiment.text}
          </Text>
          {p.onTrials ? (
            <div>
              <Button small onClick={p.onTrials}>
                Compare the trial runs
              </Button>
            </div>
          ) : null}
        </Card>
      ) : null}
    </Section>
  );
}

function Top({ h }: { h: Home }) {
  return (
    <Stack gap={2}>
      <Headline>{h.headline}</Headline>
      {h.since ? <Text tone="muted">{h.since}</Text> : null}
    </Stack>
  );
}

export function Briefing(p: BriefingProps) {
  const { day } = p;
  const [asking, setAsking] = useState<Asking | null>(null);
  const { receipts, track } = useReceipts();
  const [kept, setKept] = useState<Kept>({});
  const h = home(day, p.needs, p.sinceLabel, kept, p.features?.length ?? 0);
  const s: Shared = { day, p, receipts, track, ask: setAsking, keep: (q, answer) => setKept((k) => ({ ...k, [q.id]: { q, answer } })) };
  const planNotes = planWarnings(h.wide, day.plans);
  return (
    <Page>
      <Top h={h} />
      <WholeLimit said={limitsSaid(day.plans, day.runs, day.now)} />
      <Split
        aside={
          <>
            <Wide s={s} warnings={h.wide.filter((w) => !planNotes.includes(w))} />
            <Limits plans={day.plans} runs={day.runs} now={day.now} warnings={planNotes} action={(w) => <HideWarning s={s} w={w} />} />
            <Finished s={s} />
          </>
        }
      >
        <Turn s={s} items={h.turn} />
        <Look s={s} items={h.look} />
        <Working s={s} items={h.working} />
      </Split>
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
