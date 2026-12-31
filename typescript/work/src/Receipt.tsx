import { Status } from "@shelf/ui-kit/Status";
import { Text } from "@shelf/ui-kit/Text";
import { useState } from "react";

export interface Sent {
  ok: boolean;
  note: string;
}
export type Reply = Promise<Sent> | undefined;

export interface ReceiptState {
  state: "sending" | "sent" | "refused";
  note: string;
}

export function useReceipts() {
  const [all, setAll] = useState<Record<string, ReceiptState>>({});
  const put = (key: string, r: ReceiptState) => setAll((now) => ({ ...now, [key]: r }));
  const track = (key: string, reply: Reply) => {
    if (!reply) {
      put(key, { state: "sent", note: "" });
      return;
    }
    put(key, { state: "sending", note: "" });
    reply.then(
      (r) => put(key, { state: r.ok ? "sent" : "refused", note: r.note }),
      () => put(key, { state: "refused", note: "The factory is not answering." }),
    );
  };
  return { receipts: all, track };
}

const SAID: Record<ReceiptState["state"], string> = { sending: "Sending", sent: "Sent to the factory", refused: "Not sent" };

export function Receipt({ receipt, what }: { receipt: ReceiptState | undefined; what: string }) {
  if (!receipt) {
    return null;
  }
  return (
    <span role="status">
      <Status tone={receipt.state === "refused" ? "bad" : "neutral"}>
        {SAID[receipt.state]}: {what}
      </Status>
      {receipt.note ? (
        <Text size="caption" tone="muted">
          {" "}
          {receipt.note}
        </Text>
      ) : null}
    </span>
  );
}
