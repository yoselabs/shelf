import type { Day } from "@shelf/ui-briefing/fixture";
import type { HoldQuestion } from "@shelf/ui-contract";
import type { RunLine, Warning } from "@shelf/ui-contract/briefing";
import type { GateRun } from "@shelf/ui-contract/gate";
import { Banner, Empty } from "@shelf/ui-kit/Banner";
import { Details } from "@shelf/ui-kit/Details";
import { Item, Items } from "@shelf/ui-kit/Item";
import { Section } from "@shelf/ui-kit/Section";
import { Page, Split, Stack } from "@shelf/ui-kit/Stack";
import { Steps } from "@shelf/ui-kit/Steps";
import { Headline, Text } from "@shelf/ui-kit/Text";
import { Failed } from "@shelf/ui-work/Failed";
import { Gate } from "@shelf/ui-work/Gate";
import { Prose, Question } from "@shelf/ui-work/Question";
import { type Reply, useReceipts } from "@shelf/ui-work/Receipt";
import { RunBody } from "@shelf/ui-work/RunBody";
import type { Known } from "@shelf/ui-work/RunDetail";
import { failedSaid, isGateFail, runSteps, timeSaid, when } from "@shelf/ui-work/words";
import { floorOf, type Place } from "./model";

export interface FloorProps {
  day: Day;
  needs: HoldQuestion[];
  gates?: Record<string, GateRun> | undefined;
  freeText?: boolean | undefined;
  onOpen(runId: string): void;
  onWarning(w: Warning, verdict: "expected" | "real", action?: "stop"): Reply;
  onAnswer(q: HoldQuestion, answer: string): Reply;
  onRetry?: ((runId: string) => Reply) | undefined;
}

const KNOWN: Known[] = ["path", "concern", "slot"];

function Need({ need, run, f }: { need: HoldQuestion | undefined; run: RunLine; f: FloorProps }) {
  const { receipts, track } = useReceipts();
  if (!need) {
    return null;
  }
  if (isGateFail(need)) {
    const retry = f.onRetry;
    return <Failed said={failedSaid(need, run)} onRetry={retry ? () => retry(run.id) : undefined} />;
  }
  return (
    <>
      <Text strong dir="auto">
        <Prose text={need.prompt} />
      </Text>
      <Question q={need} receipt={receipts.answer} freeText={f.freeText} onSend={(a) => track("answer", f.onAnswer(need, a))} />
    </>
  );
}

function PlaceRow({ p, f }: { p: Place; f: FloorProps }) {
  const run = p.run;
  if (!run) {
    return <Item title={p.look ? "Needs a look" : "Idle"} line={p.line} lead={p.name} tone={p.look ? "warn" : undefined} />;
  }
  const stuck = f.day.warnings.some((w) => w.run === run.id && w.kind === "stuck");
  const need = p.need;
  const check = f.gates?.[run.id];
  return (
    <Item
      title={run.ticket.title}
      line={p.line}
      tone={p.tone === "neutral" ? undefined : p.tone}
      lead={p.name}
      aside={timeSaid(run)}
      strip={<Steps named steps={runSteps(run, stuck)} />}
    >
      <Need need={need} run={run} f={f} />
      {check ? <Gate gate={check} now={f.day.now} /> : null}
      <RunBody
        run={run}
        warnings={f.day.warnings}
        now={f.day.now}
        plans={f.day.plans}
        known={KNOWN}
        onWarning={f.onWarning}
        onOpen={f.onOpen}
      />
    </Item>
  );
}

function Places({ title, note, count, places, f }: { title: string; note?: string; count?: string; places: Place[]; f: FloorProps }) {
  if (places.length === 0) {
    return null;
  }
  return (
    <Section title={title} note={[count, note].filter(Boolean).join(" · ") || undefined}>
      <Items label={title}>
        {places.map((p) => (
          <PlaceRow key={p.key} p={p} f={f} />
        ))}
      </Items>
    </Section>
  );
}

function Merging({ day }: { day: Day }) {
  if (day.landed.length + day.sentBack.length === 0) {
    return null;
  }
  return (
    <Section title="Merging into main" level={3}>
      {day.sentBack.length > 0 ? (
        <Items label="Sent back">
          {day.sentBack.map((x) => (
            <Item key={x.pr} title={x.id} line={`Sent back: ${x.reason}`} tone="warn" />
          ))}
        </Items>
      ) : null}
      {day.landed.length > 0 ? (
        <Details summary={`${day.landed.length} merged since ${when(day.lastSeen, day.now)}`}>
          <Stack gap={1}>
            {day.landed.map((x) => (
              <Text key={x.pr}>
                {x.id}, merged {when(x.at, day.now)}
              </Text>
            ))}
          </Stack>
        </Details>
      ) : null}
    </Section>
  );
}

export function Floor(f: FloorProps) {
  const floor = floorOf(f.day, f.needs);
  const empty = floor.slots.length + floor.sandboxes.length + floor.loose.length === 0;
  return (
    <Page>
      <Stack gap={1}>
        <Headline>{floor.headline}</Headline>
        <Text tone="muted">{floor.note}</Text>
      </Stack>
      {floor.whole ? <Banner tone="bad" title={floor.whole} /> : null}
      {floor.planNotes.map((n) => (
        <Banner key={n} tone="warn" title={n} />
      ))}
      <Split
        aside={
          <>
            {floor.next.length > 0 ? (
              <Section title="Next" level={3} count={floor.next.length} note="Taken by the factory, waiting to start">
                <Items label="Next">
                  {floor.next.map((n) => (
                    <Item key={n.id} title={n.title} line={n.line} />
                  ))}
                </Items>
              </Section>
            ) : null}
            <Merging day={f.day} />
          </>
        }
      >
        {empty ? <Empty title="No slots and no runs yet.">A run appears here as soon as the factory starts one.</Empty> : null}
        <Places title="Slots" count={floor.inUse} places={floor.slots} f={f} />
        <Places title="Fresh sandboxes" note="Each is built for one run, about 3m before work starts" places={floor.sandboxes} f={f} />
        <Places title="Not in a slot yet" places={floor.loose} f={f} />
      </Split>
    </Page>
  );
}
