import { Button } from "@shelf/ui-kit/Button";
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
  left?: boolean | undefined;
  receipt?: ReceiptState | undefined;
  onLeave?: (() => void) | undefined;
  onStop?: (() => void) | undefined;
}

export function Concern({ concern, left = false, receipt, onLeave, onStop }: ConcernProps) {
  const busy = receipt?.state === "sending" || receipt?.state === "sent";
  return (
    <Stack gap={2}>
      {left ? <Text tone={concern.tone}>{concern.sentence}</Text> : null}
      {concern.more.map((m) => (
        <Text key={m}>Also: {m}</Text>
      ))}
      {concern.evidence.map((e) => (
        <Text key={e} size="caption" tone="muted">
          Seen in: {e}
        </Text>
      ))}
      <Inline gap={2}>
        {onLeave && !left ? (
          <Button pending={busy} onClick={onLeave}>
            Leave it running
          </Button>
        ) : null}
        {onStop && concern.canStop ? (
          <Button pending={busy} onClick={onStop}>
            Stop the run…
          </Button>
        ) : null}
        <Receipt receipt={receipt} what="your decision" />
      </Inline>
    </Stack>
  );
}
