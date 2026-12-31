import { Empty } from "@shelf/ui-kit/Banner";
import { Button } from "@shelf/ui-kit/Button";
import { Section } from "@shelf/ui-kit/Section";
import { Inline, Page, Stack } from "@shelf/ui-kit/Stack";
import { type Column, Table } from "@shelf/ui-kit/Table";
import { Headline, Text } from "@shelf/ui-kit/Text";
import { type CaseSaid, type Measure, type TrialCase, trialsSaid } from "./model";

export interface TrialsProps {
  cases: TrialCase[];
  note?: string | undefined;
  canOpen?: ((runId: string) => boolean) | undefined;
  onOpen?: ((runId: string) => void) | undefined;
}

function value(m: Measure, side: "a" | "b") {
  return m.better === side ? <Text strong>{m[side]}</Text> : m[side];
}

function columns(c: CaseSaid): Column<Measure>[] {
  return [
    { id: "what", header: "Measure", cell: (m) => m.label },
    { id: "a", header: c.names.a, cell: (m) => value(m, "a") },
    { id: "b", header: c.names.b, cell: (m) => value(m, "b") },
    { id: "note", header: "Difference", cell: (m) => m.note },
  ];
}

function Case({ c, p }: { c: CaseSaid; p: TrialsProps }) {
  const open = (["a", "b"] as const).filter((side) => p.onOpen && p.canOpen?.(c.runs[side]));
  return (
    <Section title={c.title}>
      <Stack gap={3}>
        <Text>{c.verdict}</Text>
        {c.more ? <Text tone="muted">{c.more}</Text> : null}
        <Table caption={`${c.names.a} against ${c.names.b}`} columns={columns(c)} rows={c.measures} rowKey={(m) => m.id} />
        {open.length > 0 ? (
          <Inline gap={2}>
            {open.map((side) => (
              <Button key={side} small onClick={() => p.onOpen?.(c.runs[side])}>
                Open the run of {c.names[side]}
              </Button>
            ))}
          </Inline>
        ) : null}
      </Stack>
    </Section>
  );
}

export function Trials(p: TrialsProps) {
  const said = trialsSaid(p.cases);
  return (
    <Page>
      <Stack gap={1}>
        <Headline>{said.headline}</Headline>
        {p.note ? <Text tone="muted">{p.note}</Text> : null}
      </Stack>
      {said.cases.length === 0 ? (
        <Empty title="No trials yet.">When one task has run under two workflow versions, the two runs are compared here.</Empty>
      ) : null}
      {said.cases.map((c) => (
        <Case key={c.id} c={c} p={p} />
      ))}
    </Page>
  );
}
