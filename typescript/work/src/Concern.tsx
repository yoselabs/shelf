import { Button } from "@shelf/ui-kit/Button";
import { Details } from "@shelf/ui-kit/Details";
import { Inline, Stack } from "@shelf/ui-kit/Stack";
import { Text } from "@shelf/ui-kit/Text";
import { Receipt, type ReceiptState } from "./Receipt";
import type { ConcernSaid } from "./words";

export function ConcernLine({ concern }: { concern: ConcernSaid }) {
  return (
    <Text tone={concern.tone}>
      {concern.sentence}
      {concern.more.length > 0 ? ` (and ${concern.more.length} more)` : ""}
    </Text>
  );
}

export interface ConcernProps {
  concern: ConcernSaid;
  receipt?: ReceiptState | undefined;
  onLeave?: (() => void) | undefined;
  onStop?: (() => void) | undefined;
}

export function Concern({ concern, receipt, onLeave, onStop }: ConcernProps) {
  return (
    <Stack gap={2}>
      {concern.more.length > 0 ? <Text tone="muted">Also on this run:</Text> : null}
      {concern.more.map((m) => (
        <Text key={m}>{m}</Text>
      ))}
      {concern.evidence.length > 0 ? (
        <Details summary="What it is based on">
          <Stack gap={1}>
            {concern.evidence.map((e) => (
              <Text key={e} tone="muted">
                {e}
              </Text>
            ))}
          </Stack>
        </Details>
      ) : null}
      <Inline gap={2}>
        {onLeave ? <Button onClick={onLeave}>Leave it running</Button> : null}
        {onStop && concern.canStop ? <Button onClick={onStop}>Stop the run…</Button> : null}
        <Receipt receipt={receipt} what="your decision" />
      </Inline>
      {onLeave ? (
        <Text size="caption" tone="faint">
          Leaving it running hides these warnings for this run. It stays marked below as left running.
        </Text>
      ) : null}
    </Stack>
  );
}
