import { Button } from "@shelf/ui-kit/Button";
import { Inline, Stack } from "@shelf/ui-kit/Stack";
import { Text } from "@shelf/ui-kit/Text";
import { Receipt, type Reply, useReceipts } from "./Receipt";
import { RETRY_SAID } from "./words";

export interface FailedProps {
  said: string;
  onRetry?: (() => Reply) | undefined;
}

export function Failed({ said, onRetry }: FailedProps) {
  const { receipts, track } = useReceipts();
  const busy = receipts.retry?.state === "sending" || receipts.retry?.state === "sent";
  return (
    <Stack gap={2}>
      <Text strong tone="bad">
        {said}
      </Text>
      {onRetry ? (
        <Inline gap={2}>
          <Button pending={busy} onClick={() => track("retry", onRetry())}>
            Run it again
          </Button>
          <Receipt receipt={receipts.retry} what="run again" />
        </Inline>
      ) : null}
      {onRetry ? (
        <Text tone="muted" size="caption">
          {RETRY_SAID}
        </Text>
      ) : null}
    </Stack>
  );
}
