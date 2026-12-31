import { gateFailed, gateRunning, gateWaiting } from "@shelf/ui-contract/gateSample";
import { Against } from "@shelf/ui-kit/Against";
import { Banner, Empty } from "@shelf/ui-kit/Banner";
import { Button, ShowMore } from "@shelf/ui-kit/Button";
import { Card } from "@shelf/ui-kit/Card";
import { Choice } from "@shelf/ui-kit/Choice";
import { Confirm } from "@shelf/ui-kit/Confirm";
import { Details } from "@shelf/ui-kit/Details";
import { CodeBlock, Diff, diffLines } from "@shelf/ui-kit/Diff";
import { Facts, Fields } from "@shelf/ui-kit/Facts";
import { Gauge } from "@shelf/ui-kit/Gauge";
import { Hint } from "@shelf/ui-kit/Hint";
import { Link } from "@shelf/ui-kit/Link";
import { Menu } from "@shelf/ui-kit/Menu";
import { Notices, useNotify } from "@shelf/ui-kit/Notices";
import { Panel } from "@shelf/ui-kit/Panel";
import { Peek } from "@shelf/ui-kit/Peek";
import { Section } from "@shelf/ui-kit/Section";
import { Grid, Inline, Page, Stack } from "@shelf/ui-kit/Stack";
import { Badge, Status, Unknown } from "@shelf/ui-kit/Status";
import { type Step, Steps } from "@shelf/ui-kit/Steps";
import { type Column, Table } from "@shelf/ui-kit/Table";
import { Tabs } from "@shelf/ui-kit/Tabs";
import { Code, Headline, Text } from "@shelf/ui-kit/Text";
import { TextAnswer } from "@shelf/ui-kit/TextAnswer";
import { Track } from "@shelf/ui-kit/Track";
import type { Tone } from "@shelf/ui-kit/tone";
import { Gate } from "@shelf/ui-work/Gate";
import { useState } from "react";

const TONES: Tone[] = ["neutral", "info", "ok", "warn", "bad"];
const STEPS: Step[] = [
  { id: "a", label: "Reproduce", state: "done" },
  { id: "b", label: "Fix", state: "failed" },
  { id: "c", label: "Fix again", state: "now" },
  { id: "d", label: "Gate", state: "waiting" },
  { id: "e", label: "Review", state: "todo" },
];
const PATCH =
  "--- a/put.py\n+++ b/put.py\n@@ -12,3 +12,3 @@ def put(doc):\n     keys = list(doc)\n-    keys.sort()\n+    keys = ordered(keys)\n     return keys";

interface Sample {
  id: string;
  name: string;
  where: Tone;
  tokens: number | null;
}
const SAMPLES: Sample[] = [
  { id: "1", name: "A short title", where: "neutral", tokens: 52_000 },
  {
    id: "2",
    name: "A title long enough that it has to wrap onto a second line in most widths of the table",
    where: "warn",
    tokens: 412_000,
  },
  { id: "3", name: "A run that reports no tokens", where: "bad", tokens: null },
];
const thousands = (n: number): string => `${Math.round(n / 1000)}k`;
const COLUMNS: Column<Sample>[] = [
  { id: "name", header: "Run", opens: true, cell: (s) => <Text strong>{s.name}</Text> },
  {
    id: "where",
    header: "Where it is",
    about: "A header can explain itself",
    width: "160px",
    cell: (s) => <Status tone={s.where}>{s.where}</Status>,
  },
  {
    id: "tokens",
    header: "Fresh tokens",
    align: "end",
    width: "190px",
    cell: (s) => <Against label="Fresh tokens" value={s.tokens} usual={180_000} high={300_000} format={thousands} />,
  },
];

function Words() {
  return (
    <Section title="Words" note="Five sizes, three weights, three depths of text">
      <Card>
        <Headline>The headline says the state of the day in one sentence.</Headline>
        <Text size="title" strong>
          Title, for a section or a panel
        </Text>
        <Text as="p" size="lead">
          Lead, for the one sentence a card is about.
        </Text>
        <Text>
          Body, with <Code>code</Code>, a <Link href="#words">link</Link> and a{" "}
          <Hint about="A hint explains a word without leaving the page.">hint</Hint>.
        </Text>
        <Text tone="muted">Muted, for what supports the line above.</Text>
        <Text size="caption" tone="faint">
          Caption, faint: the least important text that is still readable.
        </Text>
      </Card>
    </Section>
  );
}

function States() {
  return (
    <Section title="States" note="Colour only for exceptions, and always with a word">
      <Card>
        <Inline gap={3}>
          {TONES.map((t) => (
            <Badge key={t} tone={t}>
              {t}
            </Badge>
          ))}
        </Inline>
        <Inline gap={4}>
          {TONES.map((t) => (
            <Status key={t} tone={t}>
              {t}
            </Status>
          ))}
        </Inline>
        <Inline gap={3}>
          <Steps steps={STEPS} />
          <Text size="caption" tone="muted">
            done, failed, in progress, waiting, not started
          </Text>
        </Inline>
        <Inline gap={3}>
          <Text>A missing value:</Text>
          <Unknown why="Cost not reported" />
        </Inline>
        <Track
          label="A run over time"
          from={0}
          to={100}
          spans={[
            { id: "a", from: 0, to: 30, label: "Implement, 30s" },
            { id: "b", from: 30, to: 55, label: "Waiting for quota, 25s", waiting: true },
            { id: "c", from: 55, to: 90, label: "Gate, 35s, twice the usual", tone: "warn" },
          ]}
        />
      </Card>
    </Section>
  );
}

function Numbers() {
  return (
    <Section title="Numbers" note="Every number has a label, and a comparison where one exists">
      <Grid min="300px" max="440px">
        <Card>
          <Facts
            items={[
              { id: "a", label: "Spent today", value: "$4.87", note: "where reported" },
              { id: "b", label: "Fresh tokens today", value: "3.1M" },
            ]}
          />
          <Fields
            items={[
              { id: "a", label: "Workflow", value: "bugfix, version 4" },
              { id: "b", label: "Started", value: "09:12" },
            ]}
          />
        </Card>
        <Card>
          <Gauge label="5-hour window" percent={42} />
          <Gauge label="This week" percent={81} />
          <Gauge label="Credits" percent={96} />
          <Gauge label="Not reported" percent={null} />
        </Card>
      </Grid>
    </Section>
  );
}

function Actions() {
  const notify = useNotify();
  const [asking, setAsking] = useState(false);
  const [panel, setPanel] = useState(false);
  const [density, setDensity] = useState<"some" | "all">("some");
  const [more, setMore] = useState(false);
  return (
    <Section title="Actions" note="A verb on every button; anything that cannot be undone asks first">
      <Card>
        <Inline gap={2}>
          <Button kind="primary">Primary</Button>
          <Button>Secondary</Button>
          <Button kind="quiet">Quiet</Button>
          <Button kind="danger" onClick={() => setAsking(true)}>
            Stop the run
          </Button>
          <Button pending>Sending</Button>
          <Button small>Small</Button>
          <Menu
            label="More"
            items={[
              {
                id: "park",
                label: "Park the run",
                note: "Frees the slot, keeps the work",
                onPick: () => notify({ title: "Run parked", tone: "ok" }),
              },
              { id: "stop", label: "Stop the run", danger: true, onPick: () => setAsking(true) },
            ]}
          />
        </Inline>
        <Inline gap={3}>
          <TextAnswer
            label="An answer"
            placeholder="Or write another answer"
            send="Send"
            onSend={(text) => notify({ title: "Answer sent", detail: text })}
          />
          <Choice
            label="How much to show"
            value={density}
            onChange={setDensity}
            options={[
              { id: "some", label: "Summary" },
              { id: "all", label: "Everything" },
            ]}
          />
        </Inline>
        <Inline gap={3}>
          <Button onClick={() => setPanel(true)}>Open a side panel</Button>
          <Button onClick={() => notify({ title: "Could not reach the factory", detail: "The answer was not sent.", tone: "bad" })}>
            Show a notice
          </Button>
          <Peek title="A peek" content={<Text>More detail on hover or focus, without leaving the row.</Text>}>
            <Text>Hover for a peek</Text>
          </Peek>
        </Inline>
        <Details summary="Details stay folded until asked">
          <Text tone="muted">Raw data and rare cases live here.</Text>
        </Details>
        <ShowMore hidden={more ? 0 : 4} open={more} onToggle={() => setMore(!more)} what="less serious" />
      </Card>
      <Confirm
        open={asking}
        title="Stop the run?"
        confirm="Stop the run"
        onConfirm={() => notify({ title: "Run stopped" })}
        onClose={() => setAsking(false)}
      >
        The work so far is kept on its branch.
      </Confirm>
      <Panel open={panel} title="put keeps key order" note="OGY-212 · bugfix, version 4" onClose={() => setPanel(false)}>
        <Section title="Steps" level={3}>
          <Steps steps={STEPS} />
        </Section>
        <Section title="Change" level={3}>
          <Diff label="Changes to put.py" lines={diffLines(PATCH)} />
        </Section>
      </Panel>
    </Section>
  );
}

function Lists() {
  const [tab, setTab] = useState("table");
  return (
    <Section title="Lists" note="A table for anything compared across rows">
      <Tabs
        label="Kinds of list"
        value={tab}
        onChange={setTab}
        items={[
          { id: "table", label: "Table", count: SAMPLES.length },
          { id: "groups", label: "Grouped" },
          { id: "none", label: "Empty" },
        ]}
      />
      {tab === "table" ? (
        <Table
          caption="Sample runs"
          columns={COLUMNS}
          rows={SAMPLES}
          rowKey={(s) => s.id}
          rowTone={(s) => (s.where === "neutral" ? undefined : s.where)}
          onOpen={() => undefined}
        />
      ) : null}
      {tab === "groups" ? (
        <Table
          caption="Sample runs by pool"
          columns={COLUMNS}
          groups={[
            { id: "f", label: "features", rows: SAMPLES.slice(0, 2) },
            { id: "t", label: "tickets", rows: SAMPLES.slice(2) },
          ]}
          rowKey={(s) => s.id}
        />
      ) : null}
      {tab === "none" ? (
        <Empty title="No runs yet." action={<Button>Queue a ticket</Button>}>
          A run starts when a ticket is ready and a slot is free.
        </Empty>
      ) : null}
    </Section>
  );
}

function Blocks() {
  return (
    <Section title="Messages and code">
      <Stack gap={3}>
        <Banner title="Sample data.">Nothing here is real.</Banner>
        <Banner tone="warn" title="Pro quota is nearly used." action={<Button small>Hold the queue</Button>}>
          It resets at 10:05.
        </Banner>
        <Banner tone="bad" title="The factory is not answering.">
          Last heard 2 minutes ago.
        </Banner>
        <Diff label="Changes to put.py" lines={diffLines(PATCH)} />
        <CodeBlock label="A command" text="just check" />
      </Stack>
    </Section>
  );
}

function Checks() {
  return (
    <Section title="A full check, step by step">
      <Grid min="320px">
        {[gateWaiting, gateRunning, gateFailed].map((g) => (
          <Card key={`${g.attempt}-${g.steps.length}`}>
            <Gate gate={g} now={g.at} />
          </Card>
        ))}
      </Grid>
    </Section>
  );
}

export function Gallery() {
  return (
    <Notices>
      <Page>
        <Stack gap={2}>
          <Headline>The kit: every part the factory page is built from</Headline>
          <Text tone="muted">
            One place to judge spacing, type, colour and behaviour. Switch your system between light and dark to see both.
          </Text>
        </Stack>
        <Words />
        <States />
        <Numbers />
        <Actions />
        <Lists />
        <Blocks />
        <Checks />
      </Page>
    </Notices>
  );
}
