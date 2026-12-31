import type { HoldQuestion } from "@shelf/ui-contract";
import type { RunLine, Warning, WarningAction } from "@shelf/ui-contract/briefing";
import { Button } from "@shelf/ui-kit/Button";
import { Card } from "@shelf/ui-kit/Card";
import { Confirm } from "@shelf/ui-kit/Confirm";
import { Details } from "@shelf/ui-kit/Details";
import { Fields } from "@shelf/ui-kit/Facts";
import { Gauge } from "@shelf/ui-kit/Gauge";
import { Item, Items } from "@shelf/ui-kit/Item";
import { Section } from "@shelf/ui-kit/Section";
import { Inline, Page, Split, Stack } from "@shelf/ui-kit/Stack";
import { Badge } from "@shelf/ui-kit/Status";
import { Headline, Text } from "@shelf/ui-kit/Text";
import { Concern, ConcernLine } from "@shelf/ui-work/Concern";
import { Prose, Question } from "@shelf/ui-work/Question";
import { Receipt, type ReceiptState, type Reply, useReceipts } from "@shelf/ui-work/Receipt";
import { RunDetail } from "@shelf/ui-work/RunDetail";
import { Term } from "@shelf/ui-work/Term";
import { timeSaid, when } from "@shelf/ui-work/words";
import { useState } from "react";
import type { Day } from "./fixture";
import { type Home, home, isStuck, type LookItem, needIsLate, type TurnItem, type WorkingItem, waited } from "./model";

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
          body: "The agent ends and its slot is freed. This page cannot tell yet whether unfinished edits are kept, so open the run first if that matters.",
          confirm: "Stop the run",
          run: () => s.track(key, s.p.onWarning(stopper, "real", "stop")),
        })
    : undefined;
  return { receipt: s.receipts[key], onLeave, onStop };
}

function AboutRun({ s, run }: { s: Shared; run: RunLine }) {
  return (
    <Details summary="About this run">
      <RunDetail run={run} stuck={isStuck(s.day, run)} now={s.day.now} onOpen={s.p.onOpen} />
    </Details>
  );
}

function QuestionItem({ s, t, open }: { s: Shared; t: Extract<TurnItem, { kind: "question" }>; open: boolean }) {
  const { q, run } = t;
  const key = `answer:${q.id}`;
  const line = [run?.ticket.title ?? q.run, waited(q, s.day.now)].filter(Boolean).join(" · ");
  const late = q.answer === undefined && needIsLate(q, s.day.now);
  return (
    <Item title={<Prose text={q.prompt} />} line={line} aside={<Badge>Question</Badge>} tone={late ? "bad" : "info"} open={open}>
      {t.concern ? <ConcernLine concern={t.concern} /> : null}
      <Question q={q} receipt={s.receipts[key]} freeText={s.p.freeText} onSend={(a) => s.track(key, s.p.onAnswer(q, a))} />
      {run ? <AboutRun s={s} run={run} /> : null}
    </Item>
  );
}

function ReviewItem({ s, t, open }: { s: Shared; t: Extract<TurnItem, { kind: "review" }>; open: boolean }) {
  return (
    <Item title={t.run.ticket.title} line="Finished and waiting for your review" aside={<Badge>Review</Badge>} tone="info" open={open}>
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
  const key = `retry:${t.run.id}`;
  return (
    <Item
      title={t.run.ticket.title}
      line="Failed and will not continue by itself"
      aside={<Badge tone="bad">Failed</Badge>}
      tone="bad"
      open={open}
    >
      {t.concern ? <ConcernLine concern={t.concern} /> : null}
      <Inline gap={2}>
        {retry ? <Button onClick={() => s.track(key, retry(t.run.id))}>Run it again</Button> : null}
        <Receipt receipt={s.receipts[key]} what="run again" />
      </Inline>
      <AboutRun s={s} run={t.run} />
    </Item>
  );
}

function Turn({ s, items }: { s: Shared; items: TurnItem[] }) {
  if (items.length === 0) {
    return null;
  }
  return (
    <Section title={<Term word="your turn">Your turn</Term>} count={items.length} tone="bad">
      <Items label="Waiting for you">
        {items.map((t, i) => {
          if (t.kind === "question") {
            return <QuestionItem key={t.id} s={s} t={t} open={i === 0} />;
          }
          return t.kind === "review" ? (
            <ReviewItem key={t.id} s={s} t={t} open={i === 0} />
          ) : (
            <FailedItem key={t.id} s={s} t={t} open={i === 0} />
          );
        })}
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
            <RunDetail run={l.run} stuck={l.stuck} now={s.day.now} onOpen={s.p.onOpen} />
          </Item>
        ))}
      </Items>
    </Section>
  );
}

function Queue({ day }: { day: Day }) {
  if (day.queue.length === 0) {
    return null;
  }
  const n = day.queue.length;
  return (
    <Item title={`${n} ${n === 1 ? "task is" : "tasks are"} next`} line={day.queue.map((q) => q.title).join(", ")}>
      <Fields items={day.queue.map((q) => ({ id: q.id, label: q.id, value: `${q.title} · waits for ${q.waitsOn}` }))} />
    </Item>
  );
}

function Working({ s, items }: { s: Shared; items: WorkingItem[] }) {
  if (items.length + s.day.queue.length === 0) {
    return null;
  }
  return (
    <Section title="Working" count={items.length} note="Nothing to do here unless you are curious">
      <Items label="Runs working normally">
        {items.map((w) => (
          <Item
            key={w.run.id}
            title={w.run.ticket.title}
            line={w.left ? `${w.line} · you left it running despite a warning` : w.line}
            aside={timeSaid(w.run)}
          >
            <RunDetail run={w.run} stuck={false} now={s.day.now} onOpen={s.p.onOpen} />
          </Item>
        ))}
        <Queue day={s.day} />
      </Items>
    </Section>
  );
}

function Limits({ day }: { day: Day }) {
  if (day.plans.length === 0) {
    return null;
  }
  return (
    <Section title="Limits" level={3} note="How much of each plan is used">
      {day.plans.map((p) => (
        <Card key={p.id}>
          <Inline gap={2} align="baseline" justify="between">
            <Text strong>{p.name}</Text>
            {p.resetsAt ? (
              <Text size="caption" tone="muted">
                resets {when(p.resetsAt, day.now)}
              </Text>
            ) : null}
          </Inline>
          <Gauge label="5-hour window" percent={p.pct} />
          <Gauge label="This week" percent={p.weekPct} />
        </Card>
      ))}
    </Section>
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
          <Inline gap={2}>
            <Button small onClick={() => s.track(`wide:${w.id}`, s.p.onWarning(w, "expected"))}>
              Hide this warning
            </Button>
            <Receipt receipt={s.receipts[`wide:${w.id}`]} what="hidden" />
          </Inline>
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
  const h = home(day, p.needs, p.sinceLabel);
  const s: Shared = { day, p, receipts, track, ask: setAsking };
  return (
    <Page>
      <Top h={h} />
      <Split
        aside={
          <>
            <Wide s={s} warnings={h.wide} />
            <Limits day={day} />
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
