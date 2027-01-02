import { Banner } from "@shelf/ui-kit/Banner";
import { Button } from "@shelf/ui-kit/Button";
import { Confirm } from "@shelf/ui-kit/Confirm";
import { Details } from "@shelf/ui-kit/Details";
import { Link } from "@shelf/ui-kit/Link";
import { Inline, Stack } from "@shelf/ui-kit/Stack";
import { Steps } from "@shelf/ui-kit/Steps";
import { Text } from "@shelf/ui-kit/Text";
import { Receipt, type ReceiptState } from "@shelf/ui-work/Receipt";
import { useState } from "react";
import type { LandingSaid } from "./landing";

export interface LandingProps {
  said: LandingSaid;
  receipts: Record<string, ReceiptState>;
  holdMs: number;
  onMerge: (tip: string) => void;
  onRetry: () => void;
}

function Files({ label, files }: { label: string; files: string[] }) {
  if (files.length === 0) {
    return null;
  }
  return (
    <Details summary={label}>
      <Stack gap={1}>
        {files.map((f) => (
          <Text key={f} size="caption">
            {f}
          </Text>
        ))}
      </Stack>
    </Details>
  );
}

function Merge({ p }: { p: LandingProps }) {
  const [asking, setAsking] = useState(false);
  const merge = p.said.merge;
  if (!merge) {
    return <Receipt receipt={p.receipts.merge} what="your merge" />;
  }
  return (
    <Inline gap={2}>
      <Button kind="primary" onClick={() => setAsking(true)}>
        Merge into main…
      </Button>
      <Receipt receipt={p.receipts.merge} what="your merge" />
      <Confirm
        open={asking}
        title={merge.title}
        confirm="Merge into main"
        danger={false}
        holdMs={p.holdMs}
        onConfirm={() => p.onMerge(merge.tip)}
        onClose={() => setAsking(false)}
      >
        {merge.body}
      </Confirm>
    </Inline>
  );
}

function Retry({ p }: { p: LandingProps }) {
  if (!p.said.retry) {
    return <Receipt receipt={p.receipts.retry_landing} what="your request" />;
  }
  return (
    <Inline gap={2}>
      <Button kind="primary" onClick={p.onRetry}>
        Try again
      </Button>
      <Receipt receipt={p.receipts.retry_landing} what="your request" />
    </Inline>
  );
}

export function LandingView(p: LandingProps) {
  const said = p.said;
  return (
    <Stack gap={2}>
      {said.steps.length > 0 ? <Steps steps={said.steps} named /> : null}
      {said.note ? <Text>{said.note}</Text> : null}
      <Files label="Files in conflict" files={said.files} />
      {said.changed ? (
        <Stack gap={1}>
          <Banner tone="warn" title={said.changed.said} />
          <Files label="Files that changed" files={said.changed.files} />
        </Stack>
      ) : null}
      {said.held ? (
        <Stack gap={1}>
          <Banner tone="warn" title={said.held.said} />
          <Files label="Safety code files" files={said.held.files} />
        </Stack>
      ) : null}
      <Merge p={p} />
      <Retry p={p} />
      {said.url ? <Link href={said.url}>See the pull request on GitHub</Link> : null}
    </Stack>
  );
}
