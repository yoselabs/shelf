import type { FeatureCard } from "@shelf/ui-contract/feature";
import type { FeatureTask } from "@shelf/ui-contract/review";
import { Banner, Empty } from "@shelf/ui-kit/Banner";
import { Button } from "@shelf/ui-kit/Button";
import { Details } from "@shelf/ui-kit/Details";
import { Fields } from "@shelf/ui-kit/Facts";
import { Item, Items } from "@shelf/ui-kit/Item";
import { Section } from "@shelf/ui-kit/Section";
import { Page, Stack } from "@shelf/ui-kit/Stack";
import { Steps } from "@shelf/ui-kit/Steps";
import { type Column, Table } from "@shelf/ui-kit/Table";
import { Headline, Text } from "@shelf/ui-kit/Text";
import { type FeatureRow, featuresOf } from "./model";

export interface FeaturesProps {
  cards: FeatureCard[];
  tasks?: Record<string, FeatureTask[]> | undefined;
  state: "ready" | "loading" | "failed";
  refreshing?: boolean | undefined;
  onReview(id: string): void;
}

type Task = FeatureRow["tasks"][number];

const TASK_COLUMNS: Column<Task>[] = [
  {
    id: "key",
    header: "Subtask",
    cell: (t) => (
      <Text num tone="muted">
        {t.key}
      </Text>
    ),
  },
  { id: "title", header: "What it does", cell: (t) => t.title },
  { id: "state", header: "State", cell: (t) => <Text tone={t.tone}>{t.said}</Text> },
];

function Row({ r, onReview }: { r: FeatureRow; onReview: (id: string) => void }) {
  return (
    <Item
      title={r.title}
      line={r.line}
      tone={r.tone}
      aside={r.aside}
      strip={r.path.length > 0 ? <Steps named steps={r.path} /> : undefined}
    >
      {r.broken ? (
        <Details summary="Why">
          <Text>{r.broken}</Text>
        </Details>
      ) : null}
      {r.review ? (
        <div>
          <Button kind="primary" onClick={() => onReview(r.id)}>
            Review the feature
          </Button>
        </div>
      ) : null}
      {r.tasks.length > 0 ? (
        <Table caption="Subtasks of this feature" columns={TASK_COLUMNS} rows={r.tasks} rowKey={(t) => t.key} dense fit />
      ) : null}
      <Fields items={r.facts} />
    </Item>
  );
}

function Group({ title, rows, note, onReview }: { title: string; rows: FeatureRow[]; note?: string; onReview: (id: string) => void }) {
  if (rows.length === 0) {
    return null;
  }
  return (
    <Section title={title} count={rows.length} note={note}>
      <Items label={title}>
        {rows.map((r) => (
          <Row key={r.id} r={r} onReview={onReview} />
        ))}
      </Items>
    </Section>
  );
}

export function Features({ cards, tasks, state, refreshing, onReview }: FeaturesProps) {
  if (state === "loading") {
    return (
      <Page>
        <Empty title="Loading features." />
      </Page>
    );
  }
  if (state === "failed") {
    return (
      <Page>
        <Banner tone="bad" title="The factory did not send its features.">
          Nothing real can be shown here until it answers. Runs are still on the Slots view.
        </Banner>
      </Page>
    );
  }
  const said = featuresOf(cards, tasks);
  return (
    <Page>
      <Stack gap={1}>
        <Headline>{said.headline}</Headline>
        <Text tone="muted">
          A feature is a whole change made of subtasks. Subtasks merge into the feature on their own; you review the feature and merge it to
          main.
        </Text>
        {refreshing ? <Text tone="muted">Refreshing. This is the last list the factory had.</Text> : null}
      </Stack>
      <Group title="Waiting for you" rows={said.waiting} onReview={onReview} />
      <Group title="In progress" rows={said.going} onReview={onReview} />
      <Group title="Merged" rows={said.merged} onReview={onReview} />
    </Page>
  );
}
